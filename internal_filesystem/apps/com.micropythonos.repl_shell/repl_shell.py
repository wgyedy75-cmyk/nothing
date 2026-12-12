from collections import deque

import lvgl as lv
from mpos import Activity, MposKeyboard

# Debounce (ms) giua lan go cuoi va luc luu snapshot vao undo stack. Khong luu moi ky tu
# -- neu khong, go 1 cau dai se tao hang tram entry vo nghia (undo 1 lan chi lui 1 ky tu,
# vua khong ai dung noi vua ton RAM giu hang tram ban sao gan giong nhau tren MCU).
_UNDO_SNAPSHOT_DEBOUNCE_MS = 700
# So snapshot toi da giu trong 1 stack. Moi snapshot la 1 ban copy string toan bo noi dung
# textarea (khong phai diff) -- don gian, dung, nhung ton RAM ty le voi do dai code x so
# luong snapshot. Gioi han thap vi day la MCU, khong phai desktop editor.
_UNDO_MAX_DEPTH = 20


class ReplShell(Activity):
    def onCreate(self):
        self.namespace = {}
        self.buffer = deque((), 200)

        # Undo/redo: snapshot toan bo text (khong phai diff tung ky tu) -- LVGL lv_textarea
        # khong co undo noi bo (da xac nhan: chi co set_text/add_char/delete_char/cursor API,
        # khong co undo stack), nen phai tu lam hoan toan o tang Python nay.
        self._undo_stack = []
        self._redo_stack = []
        self._undo_timer = None
        self._last_snapshot_text = ""
        self._suppress_snapshot = False  # True khi dang tu set_text() tu undo/redo, tranh tu ghi lai chinh no

        main = lv.obj()
        main.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        main.set_style_pad_gap(10, 0)

        self.input_area = lv.textarea(main)
        self.input_area.set_text_selection(True)
        self.input_area.set_placeholder_text("Python code...")
        # Multi-line: MposKeyboard chi an phim NEW_LINE khi textarea la one-line (xem
        # mpos/ui/keyboard.py _single_line_mode_info) -- bat multi-line o day la du de
        # phim Enter-xuong-dong tu hien ra, khong can sua keyboard.py.
        self.input_area.set_one_line(False)
        self.input_area.set_width(lv.pct(100))
        self.input_area.set_height(lv.pct(35))
        self.input_area.add_event_cb(self._show_keyboard, lv.EVENT.CLICKED, None)
        # VALUE_CHANGED bao gom moi lan go/xoa/paste -- dung de kich hoat debounce snapshot.
        self.input_area.add_event_cb(self._on_text_changed, lv.EVENT.VALUE_CHANGED, None)

        self.keyboard = MposKeyboard(main)
        self.keyboard.set_textarea(self.input_area)
        # Voi multi-line, phim NEW_LINE chi chen "\n" (xem keyboard.py: chi gui EVENT.READY
        # khi textarea la one-line) -- nen READY se khong con tu dong kich hoat boi Enter nua.
        # Can nut Run rieng de chay code, va khong con mat sinh hoat REPL "go xong Enter la chay".
        self.keyboard.add_event_cb(self._on_keyboard_ready, lv.EVENT.READY, None)
        self.keyboard.add_flag(lv.obj.FLAG.HIDDEN)

        toolbar = lv.obj(main)
        toolbar.set_flex_flow(lv.FLEX_FLOW.ROW)
        toolbar.set_width(lv.pct(100))
        toolbar.set_height(lv.SIZE_CONTENT)
        toolbar.set_style_pad_gap(6, 0)

        self.undo_btn = lv.button(toolbar)
        lv.label(self.undo_btn).set_text(lv.SYMBOL.LEFT + " Undo")
        self.undo_btn.add_event_cb(self._on_undo, lv.EVENT.CLICKED, None)

        self.redo_btn = lv.button(toolbar)
        lv.label(self.redo_btn).set_text("Redo " + lv.SYMBOL.RIGHT)
        self.redo_btn.add_event_cb(self._on_redo, lv.EVENT.CLICKED, None)

        self.run_btn = lv.button(toolbar)
        lv.label(self.run_btn).set_text(lv.SYMBOL.PLAY + " Run")
        self.run_btn.add_event_cb(self._on_submit, lv.EVENT.CLICKED, None)

        self._update_undo_redo_buttons()

        self.output_container = lv.obj(main)
        self.output_container.set_width(lv.pct(100))
        self.output_container.set_flex_grow(1)

        self.output = lv.label(self.output_container)
        self.output.set_text("")
        self.output.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.output.set_width(lv.pct(100))

        self.setContentView(main)

    def _show_keyboard(self, event):
        self.keyboard.remove_flag(lv.obj.FLAG.HIDDEN)

    def _on_keyboard_ready(self, event):
        # Chi con kich hoat khi textarea dang o che do one-line (truong hop hiem gap hien tai
        # vi input_area luon multi-line) -- giu lai de tuong thich neu sau nay co che do khac.
        self.keyboard.add_flag(lv.obj.FLAG.HIDDEN)
        self._on_submit(event)

    # ------------------------------------------------------------------ #
    # Undo / Redo
    # ------------------------------------------------------------------ #
    def _on_text_changed(self, event):
        if self._suppress_snapshot:
            return
        # Debounce: huy timer cu (neu con dang cho), dat lai timer moi. Chi khi nguoi dung
        # ngung go trong _UNDO_SNAPSHOT_DEBOUNCE_MS thi snapshot moi thuc su duoc luu --
        # tranh tao 1 snapshot cho MOI ky tu go vao.
        if self._undo_timer is not None:
            try:
                self._undo_timer.delete()
            except Exception:
                pass
        self._undo_timer = lv.timer_create(self._commit_undo_snapshot, _UNDO_SNAPSHOT_DEBOUNCE_MS, None)
        self._undo_timer.set_repeat_count(1)

    def _commit_undo_snapshot(self, timer=None):
        self._undo_timer = None
        current = self.input_area.get_text()
        if current == self._last_snapshot_text:
            return  # khong co gi thay doi thuc su (vd mo/dong ban phim khong go gi)
        self._undo_stack.append(self._last_snapshot_text)
        if len(self._undo_stack) > _UNDO_MAX_DEPTH:
            self._undo_stack.pop(0)
        self._redo_stack.clear()  # go moi sau khi undo se xoa nhanh redo, dung quy uoc chuan editor
        self._last_snapshot_text = current
        self._update_undo_redo_buttons()

    def _on_undo(self, event):
        # Luon chot snapshot dang cho (neu co go dang debounce) truoc khi undo, de khong mat
        # thay doi gan nhat ma nguoi dung chua "an dinh" xong.
        if self._undo_timer is not None:
            try:
                self._undo_timer.delete()
            except Exception:
                pass
            self._undo_timer = None
            self._commit_undo_snapshot()
        if not self._undo_stack:
            return
        current = self.input_area.get_text()
        self._redo_stack.append(current)
        previous = self._undo_stack.pop()
        self._set_text_no_snapshot(previous)
        self._update_undo_redo_buttons()

    def _on_redo(self, event):
        if not self._redo_stack:
            return
        current = self.input_area.get_text()
        self._undo_stack.append(current)
        nxt = self._redo_stack.pop()
        self._set_text_no_snapshot(nxt)
        self._update_undo_redo_buttons()

    def _set_text_no_snapshot(self, text):
        # Dat _suppress_snapshot de set_text() nay khong tu kich hoat VALUE_CHANGED -> khong
        # tu ghi de chinh no vao undo stack (se lam undo/redo lap vo han).
        self._suppress_snapshot = True
        try:
            self.input_area.set_text(text)
        finally:
            self._suppress_snapshot = False
        self._last_snapshot_text = text

    def _update_undo_redo_buttons(self):
        if self._undo_stack:
            self.undo_btn.remove_state(lv.STATE.DISABLED)
        else:
            self.undo_btn.add_state(lv.STATE.DISABLED)
        if self._redo_stack:
            self.redo_btn.remove_state(lv.STATE.DISABLED)
        else:
            self.redo_btn.add_state(lv.STATE.DISABLED)

    # ------------------------------------------------------------------ #
    # Run code
    # ------------------------------------------------------------------ #
    def _on_submit(self, event):
        self.keyboard.add_flag(lv.obj.FLAG.HIDDEN)
        code = self.input_area.get_text()
        if not code:
            return
        # Chay xong thi xoa sach input (giong hanh vi cu), nhung KHONG xoa undo stack:
        # chot snapshot code vua go (neu con dang debounce), roi tu tay day no vao undo stack
        # truoc khi xoa trang -- nho vay bam Undo sau khi Run se lay lai dung code vua chay
        # (vi du go nham, muon lay lai de sua), thay vi mat trang.
        if self._undo_timer is not None:
            try:
                self._undo_timer.delete()
            except Exception:
                pass
            self._undo_timer = None
            self._commit_undo_snapshot()
        self._undo_stack.append(code)
        if len(self._undo_stack) > _UNDO_MAX_DEPTH:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._set_text_no_snapshot("")
        self._update_undo_redo_buttons()

        for line in code.split("\n"):
            self._append(">>> %s" % line)
        captured = []

        def _print(*args, sep=" ", end="\n"):
            captured.append(sep.join(str(a) for a in args) + end)

        self.namespace["print"] = _print
        error = None
        try:
            exec(code, self.namespace)
        except Exception as e:
            error = "!!! %s: %s" % (type(e).__name__, e)
        for line in "".join(captured).rstrip("\n").split("\n"):
            if line:
                self._append(line)
        if error:
            self._append(error)

    def _append(self, line):
        self.buffer.append(line)
        self.output.set_text("\n".join(self.buffer))
        self.output_container.scroll_to_y(0x7FFFFFFF, True)
