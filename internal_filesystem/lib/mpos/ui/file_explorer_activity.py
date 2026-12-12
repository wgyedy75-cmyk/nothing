import logging

logger = logging.getLogger(__name__)

import os
import shutil
import hashlib
import lvgl as lv

from ..sdcard import SDCardManager
from ..sentinelfs import SentinelFS
from ..content.app_manager import AppManager
from ..content.intent import Intent
from ..app.activity import Activity
from .display_metrics import DisplayMetrics
from .input_activity import InputActivity


class FileExplorerActivity(Activity):
    MODE_BROWSE = "browse"
    MODE_PICK = "pick"

    # Widgets
    _screen = None
    _path_label = None
    _list = None
    _action_bar = None
    _bottom_bar = None
    _cancel_btn = None
    _confirm_btn = None
    _new_file_btn = None
    _new_folder_btn = None
    _pending_create_kind = None
    _pending_rename_path = None

    # State
    _current_path = None
    _selected_paths = None
    _path_to_btn = None
    _selected_style = None
    _mode = None
    _path_pattern = None
    _start_dir = None

    _selected_path = None
    _suppress_btn = None
    _highlighted_btn = None
    _highlighted_text = None

    # Clipboard cho Copy/Cut/Paste. CO Y de o MUC CLASS-LEVEL (khong phai
    # instance) giong cac field khac o tren trong class nay — nghia la
    # clipboard TON TAI qua viec dong/mo lai man hinh File Explorer (vd
    # nguoi dung copy 1 file, roi dieu huong ra ngoai roi mo lai File
    # Explorer de dan vao thu muc khac), dung nhu ky vong thong thuong cua
    # nguoi dung voi file manager. Format: {"path": str, "mode": "copy"|"cut"}
    # hoac None neu rong.
    _clipboard = None
    _paste_btn = None

    # Multi-select trong MODE_BROWSE (khac voi multi-select cua MODE_PICK,
    # von da dung san _selected_paths/_toggle_selection tu truoc). Bat che
    # do nay bang nut "Select" o header; khi bat, click vao 1 item se TOGGLE
    # chon no (dung lai dung _toggle_selection/_selected_paths da co, chi la
    # giờ cũng áp dụng cho MODE_BROWSE) thay vì mở file/vao thư mục ngay.
    _select_mode = False
    _select_btn = None
    _select_all_btn = None

    def onCreate(self):
        SDCardManager.mount()
        explicit_mode = self.getIntent().extras.get("mode")
        if explicit_mode is None and self.getIntent().action == "pick_file":
            self._mode = self.MODE_PICK
        else:
            self._mode = explicit_mode or self.MODE_BROWSE
        self._start_dir = self.getIntent().extras.get("start_dir", ".")
        self._path_pattern = self.getIntent().extras.get("path_pattern", [])
        if isinstance(self._path_pattern, str):
            self._path_pattern = [self._path_pattern]
        self._selected_paths = []
        self._path_to_btn = {}

        screen = lv.obj()
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)

        header = lv.obj(screen)
        header.set_width(lv.pct(100))
        header.set_height(lv.SIZE_CONTENT)
        header.set_flex_flow(lv.FLEX_FLOW.ROW)
        header.set_flex_align(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        header.set_style_pad_all(4, lv.PART.MAIN)

        self._path_label = lv.label(header)
        self._path_label.set_flex_grow(1)
        self._path_label.set_style_pad_all(6, lv.PART.MAIN)
        self._path_label.set_long_mode(lv.label.LONG_MODE.SCROLL_CIRCULAR)

        btn_size = DisplayMetrics.pct_of_width(10)

        self._new_file_btn = lv.button(header)
        self._new_file_btn.set_size(btn_size, btn_size)
        file_lbl = lv.label(self._new_file_btn)
        file_lbl.set_text(lv.SYMBOL.FILE)
        file_lbl.center()
        self._new_file_btn.add_event_cb(lambda e: self._prompt_create_name("file"), lv.EVENT.CLICKED, None)

        self._new_folder_btn = lv.button(header)
        self._new_folder_btn.set_size(btn_size, btn_size)
        folder_lbl = lv.label(self._new_folder_btn)
        folder_lbl.set_text(lv.SYMBOL.DIRECTORY)
        folder_lbl.center()
        self._new_folder_btn.add_event_cb(lambda e: self._prompt_create_name("folder"), lv.EVENT.CLICKED, None)

        self._paste_btn = lv.button(header)
        self._paste_btn.set_size(btn_size, btn_size)
        paste_lbl = lv.label(self._paste_btn)
        paste_lbl.set_text(lv.SYMBOL.PASTE)
        paste_lbl.center()
        self._paste_btn.add_event_cb(lambda e: self._do_paste(), lv.EVENT.CLICKED, None)
        # Chi hien nut Paste khi clipboard co noi dung (class-level, xem
        # dinh nghia _clipboard o tren) — nguoi dung khong thay nut thua khi
        # chua copy/cut gi ca.
        if FileExplorerActivity._clipboard is None:
            self._paste_btn.add_flag(lv.obj.FLAG.HIDDEN)

        self._select_btn = lv.button(header)
        self._select_btn.set_size(btn_size, btn_size)
        select_lbl = lv.label(self._select_btn)
        select_lbl.set_text(lv.SYMBOL.OK)
        select_lbl.center()
        self._select_btn.add_event_cb(lambda e: self._toggle_select_mode(), lv.EVENT.CLICKED, None)

        self._select_all_btn = lv.button(header)
        self._select_all_btn.set_size(btn_size, btn_size)
        select_all_lbl = lv.label(self._select_all_btn)
        select_all_lbl.set_text("All")
        select_all_lbl.center()
        self._select_all_btn.add_event_cb(lambda e: self._select_all(), lv.EVENT.CLICKED, None)
        # "Select All" chi co y nghia khi da bat che do Select — an di luc dau.
        self._select_all_btn.add_flag(lv.obj.FLAG.HIDDEN)

        if self._mode == self.MODE_PICK:
            self._new_file_btn.add_flag(lv.obj.FLAG.HIDDEN)
            self._new_folder_btn.add_flag(lv.obj.FLAG.HIDDEN)
            self._paste_btn.add_flag(lv.obj.FLAG.HIDDEN)
            # MODE_PICK da co co che multi-select rieng cua no (toggle
            # truc tiep khi click, khong can nut Select) — an 2 nut nay vi
            # chung chi danh cho MODE_BROWSE.
            self._select_btn.add_flag(lv.obj.FLAG.HIDDEN)
            self._select_all_btn.add_flag(lv.obj.FLAG.HIDDEN)

        self._list = lv.list(screen)
        self._list.set_width(lv.pct(100))
        self._list.set_flex_grow(1)

        if self._mode == self.MODE_PICK:
            self._create_bottom_bar(screen)

        self._populate_dir(self._resolve_start_dir(self._start_dir))
        self.setContentView(screen)

    def onResume(self, screen):
        SDCardManager.mount()

    def _resolve_start_dir(self, start_dir):
        path = start_dir.rstrip("/")
        if path == "":
            path = "/"
        while path:
            try:
                st = os.stat(path)
                if st[0] & 0x4000:
                    if __debug__: logger.debug("FileExplorer: resolved start_dir %s", path)
                    return path
            except OSError:
                pass
            if path == "/":
                break
            path = "/".join(path.rstrip("/").split("/")[:-1])
            if path == "":
                path = "/"
        return "/"

    def _create_bottom_bar(self, parent):
        bar = lv.obj(parent)
        bar.set_size(lv.pct(100), lv.SIZE_CONTENT)
        bar.set_style_pad_all(8, lv.PART.MAIN)
        bar.set_flex_flow(lv.FLEX_FLOW.ROW)
        bar.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)
        bar.set_style_bg_color(lv.color_hex(0x444444), lv.PART.MAIN)

        cancel_btn = lv.button(bar)
        lv.label(cancel_btn).set_text("Cancel")
        cancel_btn.add_event_cb(lambda e: self._cancel_pick(), lv.EVENT.CLICKED, None)

        confirm_btn = lv.button(bar)
        lv.label(confirm_btn).set_text("Confirm")
        confirm_btn.add_event_cb(lambda e: self._confirm_pick(), lv.EVENT.CLICKED, None)

        self._cancel_btn = cancel_btn
        self._confirm_btn = confirm_btn
        self._bottom_bar = bar

        group = lv.group_get_default()
        if group:
            group.add_obj(cancel_btn)
            group.add_obj(confirm_btn)

    def _cancel_pick(self):
        self.setResult(False, {})
        self.finish()

    def _confirm_pick(self):
        if self._selected_paths:
            self.setResult(True, {"paths": self._selected_paths[:]})
        else:
            self.setResult(True, {"paths": [self._current_path]})
        self.finish()

    def _populate_dir(self, path):
        self._dismiss_action_bar()
        self._clear_highlight()
        self._list.clean()
        self._path_to_btn = {}
        path = path.rstrip("/") + "/"
        self._current_path = path
        self._path_label.set_text("  " + path)

        if path != "/":
            parent = "/".join(path.rstrip("/").split("/")[:-1]) + "/"
            if parent == "":
                parent = "/"
            btn = self._list.add_button(None, "< Back")
            btn.add_event_cb(lambda e, p=parent: self._populate_dir(p), lv.EVENT.CLICKED, None)

        # FAT32 (SD card) rejects paths ending with '/' for os.listdir(),
        # returning EINVAL (Errno 22), while the internal LittleFS filesystem
        # accepts them. Strip the trailing slash only for the listing call;
        # keep it on the main path string so child paths concatenate correctly.
        try:
            items = os.listdir(path.rstrip("/") or "/")
        except OSError:
            return

        dirs = []
        files = []
        for item in items:
            full = path + item
            try:
                if os.stat(full)[0] & 0x4000:
                    dirs.append(item)
                else:
                    files.append(item)
            except OSError:
                files.append(item)

        dirs.sort()
        files.sort()

        for d in dirs:
            fullpath = path + d + "/"
            btn = self._list.add_button(None, lv.SYMBOL.DIRECTORY + "  " + d)
            btn.add_event_cb(lambda e, p=fullpath: self._on_item_clicked(e, p, True), lv.EVENT.CLICKED, None)
            btn.add_event_cb(lambda e, p=fullpath: self._on_any_long_press(e, p), lv.EVENT.LONG_PRESSED, None)
            self._path_to_btn[fullpath] = btn

        for f in files:
            if not self._should_list_file(f):
                continue
            fullpath = path + f
            btn = self._list.add_button(None, lv.SYMBOL.FILE + "  " + f)
            btn.add_event_cb(lambda e, p=fullpath: self._on_item_clicked(e, p, False), lv.EVENT.CLICKED, None)
            btn.add_event_cb(lambda e, p=fullpath: self._on_any_long_press(e, p), lv.EVENT.LONG_PRESSED, None)
            self._path_to_btn[fullpath] = btn

    def _should_list_file(self, filename):
        """In pick mode with a path_pattern, list only matching files.

        Non-matching files could never be selected anyway (taps on them
        were silently ignored), so listing them was pure clutter.
        Directories are always listed: they stay navigable in browse mode
        and selectable as a whole in pick mode.
        """
        if self._mode != self.MODE_PICK or not self._path_pattern:
            return True
        return self._path_matches(filename)

    def _on_item_clicked(self, e, path, is_dir):
        target = e.get_target_obj()
        if self._mode == self.MODE_PICK:
            if target == self._suppress_btn:
                # The long press that selected this entry also produces a
                # CLICKED on release; it must not navigate into the folder.
                self._suppress_btn = None
                return
            if is_dir:
                # Short press enters a folder, exactly like browse mode; long
                # press is what picks the folder itself.
                if __debug__: logger.debug("FileExplorer: CLICK navigate into %s", path)
                self._populate_dir(path)
                return
            self._toggle_selection(path, target)
            return
        if target == self._suppress_btn:
            self._suppress_btn = None
            if __debug__: logger.debug("FileExplorer: CLICK (suppressed) on %s", path)
            self._focus_action_bar()
            return
        if self._select_mode:
            # Trong che do Select cua MODE_BROWSE, click toggle chon thay vi
            # mo file/vao thu muc — dung lai dung ham _toggle_selection da
            # co san tu truoc cho MODE_PICK.
            self._toggle_selection(path, target)
            self._sync_action_bar_for_multiselect()
            return
        if is_dir:
            if __debug__: logger.debug("FileExplorer: CLICK navigate into %s", path)
            self._populate_dir(path)
        else:
            if __debug__: logger.debug("FileExplorer: CLICK view intent for %s", path)
            self.startActivity(Intent(action="view", data=path))

    def _path_matches(self, filename):
        if not self._path_pattern:
            return True
        lower_name = filename.lower()
        for pat in self._path_pattern:
            pat = pat.strip().lower()
            if pat.startswith("*"):
                pat = pat[1:]
            if lower_name.endswith(pat):
                return True
        return False

    def _toggle_selection(self, path, btn):
        if path in self._selected_paths:
            self._selected_paths.remove(path)
            self._set_unselected_style(btn)
            if __debug__: logger.debug("FileExplorer: deselected %s", path)
            return

        if not path.endswith("/") and not self._path_matches(path.rstrip("/").split("/")[-1]):
            if __debug__: logger.debug("FileExplorer: ignoring %s due to path_pattern", path)
            return

        self._selected_paths.append(path)
        self._set_selected_style(btn)
        if __debug__: logger.debug("FileExplorer: selected %s", path)

    def _set_selected_style(self, btn):
        if self._selected_style is None:
            self._selected_style = lv.style_t()
            self._selected_style.init()
            self._selected_style.set_bg_color(lv.theme_get_color_primary(None))
            self._selected_style.set_bg_opa(lv.OPA.COVER)
        btn.add_style(self._selected_style, lv.PART.MAIN)

    def _set_unselected_style(self, btn):
        if self._selected_style is not None:
            btn.remove_style(self._selected_style, lv.PART.MAIN)

    def _on_any_long_press(self, e, path):
        btn = e.get_target_obj()
        if self._mode == self.MODE_PICK:
            # A folder is picked as a whole by long-pressing it; the CLICKED
            # that follows on release is swallowed in _on_item_clicked.
            self._suppress_btn = btn
            self._toggle_selection(path, btn)
            if __debug__: logger.debug("FileExplorer: LONG_PRESSED pick %s", path)
            return
        self._suppress_btn = btn
        self._selected_path = path
        self._highlight_btn(btn)
        self._show_action_bar()
        if __debug__: logger.debug("FileExplorer: LONG_PRESSED on %s", path)

    def _highlight_btn(self, btn):
        self._clear_highlight()
        self._highlighted_btn = btn
        self._highlighted_text = self._list.get_button_text(btn)
        self._list.set_button_text(btn, "> " + self._highlighted_text)

    def _clear_highlight(self):
        if self._highlighted_btn:
            self._list.set_button_text(self._highlighted_btn, self._highlighted_text)
            self._highlighted_btn = None
            self._highlighted_text = None

    def _focus_action_bar(self):
        if not self._cancel_btn:
            return
        lv.group_focus_obj(self._cancel_btn)

    def _selection_list(self):
        """Danh sach path dang duoc chon, du la tu long-press (1 file,
        _selected_path) hay tu che do Select (nhieu file, _selected_paths).
        Uu tien _selected_paths khi no co noi dung, vi _select_mode la trang
        thai "ro rang hon" (nguoi dung chu dong bat che do chon nhieu)."""
        if self._selected_paths:
            return list(self._selected_paths)
        if self._selected_path:
            return [self._selected_path]
        return []

    def _show_action_bar(self):
        """Action bar cho long-press 1 file (giu nguyen hanh vi cu)."""
        self._show_action_bar_impl(multi=False)

    def _show_action_bar_multi(self):
        """Action bar cho che do Select nhieu file — an Rename (doi ten
        nhieu file cung luc khong co y nghia ro rang) va doi nhan Delete/
        Copy/Cut/SHA256 thanh dang so nhieu de nguoi dung biet dang thao tac
        tren bao nhieu item."""
        self._show_action_bar_impl(multi=True)

    def _show_action_bar_impl(self, multi):
        self._dismiss_action_bar()
        screen = lv.screen_active()
        bar = lv.obj(screen)
        bar.add_flag(lv.obj.FLAG.FLOATING)
        bar.set_size(lv.pct(100), 60)
        bar.align(lv.ALIGN.BOTTOM_MID, 0, 0)
        bar.set_style_bg_color(lv.color_hex(0x444444), lv.PART.MAIN)
        bar.set_style_pad_all(8, lv.PART.MAIN)
        bar.set_flex_flow(lv.FLEX_FLOW.ROW)
        bar.set_flex_align(lv.FLEX_ALIGN.SPACE_EVENLY, lv.FLEX_ALIGN.CENTER, lv.FLEX_ALIGN.CENTER)

        count_suffix = " (%d)" % len(self._selection_list()) if multi else ""

        delete_btn = lv.button(bar)
        lv.label(delete_btn).set_text("Delete" + count_suffix)
        delete_btn.add_event_cb(lambda e: self._delete_selected(), lv.EVENT.CLICKED, None)

        group = lv.group_get_default()
        rename_btn = None
        if not multi:
            # Doi ten nhieu file cung luc thanh 1 ten la khong hop ly — chi
            # hien Rename khi dung long-press tren dung 1 file.
            rename_btn = lv.button(bar)
            lv.label(rename_btn).set_text("Rename")
            rename_btn.add_event_cb(lambda e: self._prompt_rename(), lv.EVENT.CLICKED, None)

        copy_btn = lv.button(bar)
        lv.label(copy_btn).set_text("Copy" + count_suffix)
        copy_btn.add_event_cb(lambda e: self._set_clipboard("copy"), lv.EVENT.CLICKED, None)

        cut_btn = lv.button(bar)
        lv.label(cut_btn).set_text("Cut" + count_suffix)
        cut_btn.add_event_cb(lambda e: self._set_clipboard("cut"), lv.EVENT.CLICKED, None)

        sha_btn = lv.button(bar)
        lv.label(sha_btn).set_text("SHA256")
        sha_btn.add_event_cb(lambda e: self._show_sha256(), lv.EVENT.CLICKED, None)
        if multi and len(self._selection_list()) != 1:
            # SHA256 chi tinh duoc cho 1 file tai 1 thoi diem (xem
            # _show_sha256) — an nut nay khi dang chon != 1 item de tranh
            # nham lan, thay vi am tham chi tinh file dau tien.
            sha_btn.add_flag(lv.obj.FLAG.HIDDEN)

        cancel_btn = lv.button(bar)
        lv.label(cancel_btn).set_text("Cancel")
        cancel_btn.add_event_cb(lambda e: self._dismiss_action_bar(), lv.EVENT.CLICKED, None)

        self._cancel_btn = cancel_btn
        if group:
            group.add_obj(delete_btn)
            if rename_btn:
                group.add_obj(rename_btn)
            group.add_obj(copy_btn)
            group.add_obj(cut_btn)
            if not sha_btn.has_flag(lv.obj.FLAG.HIDDEN):
                group.add_obj(sha_btn)
            group.add_obj(cancel_btn)

        self._action_bar = bar

    def _dismiss_action_bar(self):
        self._clear_highlight()
        if self._action_bar:
            self._action_bar.delete()
            self._action_bar = None
            self._cancel_btn = None

    def _delete_selected(self):
        self._dismiss_action_bar()
        paths = self._selection_list()
        if not paths:
            return
        if len(paths) == 1:
            name = paths[0].rstrip("/").split("/")[-1]
            text = "Delete {}?".format(name)
        else:
            text = "Delete {} items?".format(len(paths))
        mbox = lv.msgbox(lv.layer_top())
        mbox.add_title("Delete")
        mbox.add_text(text)
        cancel = mbox.add_footer_button("Cancel")
        cancel.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
        delete = mbox.add_footer_button("Delete")
        delete.add_event_cb(lambda e: self._do_delete(mbox, paths), lv.EVENT.CLICKED, None)
        close = mbox.add_close_button()
        close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
        mbox.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CANCEL, None)

    def _do_delete(self, mbox, paths):
        mbox.delete()
        for path in paths:
            try:
                if path.rstrip("/") and os.stat(path.rstrip("/"))[0] & 0x4000:
                    shutil.rmtree(path.rstrip("/"))
                else:
                    os.remove(path)
            except OSError as e:
                logger.error("FileExplorer: delete error %s: %s", path, e)
            else:
                if __debug__: logger.debug("FileExplorer: deleted %s", path)
                SentinelFS.record_change(path)
        # Xoa xong thi danh sach chon khong con hop le nua (cac path da bi
        # xoa) — don dep de tranh thao tac tiep theo (vd Paste) nham vao
        # path khong con ton tai.
        self._selected_paths = []
        self._selected_path = None
        self._populate_dir(self._current_path)

    def _prompt_rename(self):
        self._dismiss_action_bar()
        self._pending_rename_path = self._selected_path
        old_name = self._selected_path.rstrip("/").split("/")[-1]
        setting = {
            "key": "name",
            "title": "Rename",
            "ui": "textarea",
            "placeholder": old_name,
        }
        intent = Intent(activity_class=InputActivity, extras={"setting": setting, "value": old_name})
        self.startActivityForResult(intent, self._on_rename_result)

    def _on_rename_result(self, result):
        old_path = self._pending_rename_path
        self._pending_rename_path = None
        if not result or not result.get("result_code"):
            if __debug__: logger.debug("FileExplorer: rename cancelled")
            return
        new_name = result.get("data", {}).get("value", "").strip()
        if not new_name:
            return
        # FAT32 rejects directory paths ending with '/' for os.rename().
        old_path = old_path.rstrip("/") or "/"
        parts = old_path.rstrip("/").split("/")
        if len(parts) > 1:
            new_path = "/".join(parts[:-1]) + "/" + new_name
        else:
            new_path = new_name
        try:
            os.rename(old_path, new_path)
            if __debug__: logger.debug("FileExplorer: renamed %s -> %s", old_path, new_path)
        except OSError as e:
            logger.error("FileExplorer: rename error %s -> %s: %s", old_path, new_path, e)
            return
        SentinelFS.record_change(new_path)
        self._populate_dir(self._current_path)

    def _prompt_create_name(self, kind):
        self._dismiss_action_bar()
        self._pending_create_kind = kind
        title = "Create File" if kind == "file" else "Create Folder"
        placeholder = "filename.txt" if kind == "file" else "foldername"
        setting = {
            "key": "name",
            "title": title,
            "ui": "textarea",
            "placeholder": placeholder,
        }
        intent = Intent(activity_class=InputActivity, extras={"setting": setting})
        self.startActivityForResult(intent, self._on_create_name_result)

    def _on_create_name_result(self, result):
        kind = self._pending_create_kind
        self._pending_create_kind = None
        if not result or not result.get("result_code"):
            if __debug__: logger.debug("FileExplorer: create cancelled")
            return
        name = result.get("data", {}).get("value", "").strip()
        if not name:
            return
        full = self._current_path + name
        try:
            if kind == "folder":
                os.mkdir(full)
            else:
                open(full, "w").close()
            if __debug__: logger.debug("FileExplorer: created %s %s", kind, full)
        except OSError as e:
            logger.error("FileExplorer: create %s error %s: %s", kind, full, e)
            return
        SentinelFS.record_change(full)
        self._populate_dir(self._current_path)

    def onBackPressed(self, screen):
        if self._action_bar:
            self._dismiss_action_bar()
            return True
        if self._mode == self.MODE_PICK:
            # Deliver a cancellation result when the user backs out of the picker.
            self.setResult(False, {})
            self.finish()
            return True
        return False

    # ------------------------------------------------------------------ #
    # Copy / Cut / Paste
    # ------------------------------------------------------------------ #
    def _toggle_select_mode(self):
        """Bat/tat che do Select trong MODE_BROWSE. Tat se bo chon het va an
        action bar, giong hanh vi file manager chuan (thoat che do chon =
        huy moi lua chon dang do)."""
        self._select_mode = not self._select_mode
        if self._select_mode:
            self._select_all_btn.remove_flag(lv.obj.FLAG.HIDDEN)
            self._select_btn.add_state(lv.STATE.CHECKED)
        else:
            self._select_all_btn.add_flag(lv.obj.FLAG.HIDDEN)
            self._select_btn.remove_state(lv.STATE.CHECKED)
            for path in list(self._selected_paths):
                btn = self._path_to_btn.get(path)
                if btn:
                    self._set_unselected_style(btn)
            self._selected_paths = []
            self._dismiss_action_bar()

    def _select_all(self):
        """Chon het moi item o thu muc dang mo (cung cap), dung _path_to_btn
        da duoc _populate_dir ghi lai cho tung item."""
        if not self._select_mode:
            return
        for path, btn in self._path_to_btn.items():
            if path not in self._selected_paths:
                self._selected_paths.append(path)
                self._set_selected_style(btn)
        self._sync_action_bar_for_multiselect()

    def _sync_action_bar_for_multiselect(self):
        """Hien/an action bar dua tren so luong item dang chon trong che do
        Select — khac voi long-press (von chi lam viec voi 1 _selected_path)."""
        if self._selected_paths:
            self._show_action_bar_multi()
        else:
            self._dismiss_action_bar()

    def _set_clipboard(self, mode):
        """mode: 'copy' hoac 'cut'. Dismiss action bar, ghi clipboard class-level
        (danh sach path — ho tro ca 1 file tu long-press lan nhieu file tu
        che do Select), va hien lai man hinh hien tai de nut Paste xuat hien."""
        paths = self._selection_list()
        self._dismiss_action_bar()
        if not paths:
            return
        FileExplorerActivity._clipboard = {"paths": paths, "mode": mode}
        if __debug__: logger.debug("FileExplorer: clipboard set to %s %s", mode, paths)
        if self._paste_btn:
            self._paste_btn.remove_flag(lv.obj.FLAG.HIDDEN)

    def _do_paste(self):
        clip = FileExplorerActivity._clipboard
        if clip is None:
            return
        errors = []
        succeeded_srcs = []
        for src_raw in clip["paths"]:
            src = src_raw.rstrip("/")
            name = src.split("/")[-1]
            dest = self._current_path.rstrip("/") + "/" + name
            if dest.rstrip("/") == src:
                # Dan vao dung thu muc chua file nguon — bo qua file nay,
                # tranh os.rename/copy ghi de len chinh no, nhung van xu ly
                # cac file khac trong danh sach.
                if __debug__: logger.debug("FileExplorer: paste dest == src cho %s, bo qua", src)
                continue
            try:
                is_dir = bool(os.stat(src)[0] & 0x4000)
            except OSError as e:
                logger.error("FileExplorer: paste nguon khong con ton tai %s: %s", src, e)
                errors.append("%s: khong con ton tai" % name)
                continue

            try:
                if clip["mode"] == "cut":
                    # os.rename nhanh (khong copy byte) khi cung filesystem/
                    # partition; shutil.move (vendor trong lib/shutil.py) tu
                    # fallback sang copy+delete khi khac partition (vd flash -> SD).
                    shutil.move(src, dest)
                    if __debug__: logger.debug("FileExplorer: moved %s -> %s", src, dest)
                else:
                    if is_dir:
                        shutil.copytree(src, dest)
                    else:
                        shutil.copyfile(src, dest)
                    if __debug__: logger.debug("FileExplorer: copied %s -> %s", src, dest)
            except OSError as e:
                logger.error("FileExplorer: paste error %s -> %s: %s", src, dest, e)
                errors.append("%s: %s" % (name, e))
                continue
            SentinelFS.record_change(dest)

            if clip["mode"] == "cut":
                succeeded_srcs.append(src_raw)

        if clip["mode"] == "cut":
            # Cut la thao tac mot-lan nhung chi xoa khoi clipboard nhung file
            # DA dan thanh cong (succeeded_srcs) — file loi (vd trung ten o
            # dich) van con lai trong clipboard de nguoi dung thu dan lai o
            # noi khac, thay vi bi mat khoi clipboard ma chua dan duoc.
            pending = [p for p in clip["paths"] if p not in succeeded_srcs]
            if pending:
                FileExplorerActivity._clipboard = {"paths": pending, "mode": "cut"}
            else:
                FileExplorerActivity._clipboard = None
                if self._paste_btn:
                    self._paste_btn.add_flag(lv.obj.FLAG.HIDDEN)

        if errors:
            mbox = lv.msgbox(lv.layer_top())
            mbox.add_title("Paste completed with errors")
            mbox.add_text("\n".join(errors))
            close = mbox.add_close_button()
            close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)

        self._populate_dir(self._current_path)

    # ------------------------------------------------------------------ #
    # SHA256 checksum
    # ------------------------------------------------------------------ #
    def _show_sha256(self):
        paths = self._selection_list()
        self._dismiss_action_bar()
        if len(paths) != 1:
            # Nut nay da duoc an khi count != 1 (xem _show_action_bar_impl),
            # day chi la lop phong thu them o tang logic.
            return
        path = paths[0]
        try:
            if os.stat(path)[0] & 0x4000:
                mbox = lv.msgbox(lv.layer_top())
                mbox.add_title("SHA256")
                mbox.add_text("Khong the tinh SHA256 cho thu muc.")
                close = mbox.add_close_button()
                close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
                return
        except OSError as e:
            logger.error("FileExplorer: sha256 stat error %s: %s", path, e)
            return

        h = hashlib.sha256()
        try:
            # Doc theo khoi 1KB thay vi load ca file vao RAM — quan trong tren
            # ESP32-S3 vi file lon (anh, firmware .bin tren SD) co the vuot RAM
            # kha dung neu doc 1 lan.
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(1024)
                    if not chunk:
                        break
                    h.update(chunk)
        except OSError as e:
            logger.error("FileExplorer: sha256 read error %s: %s", path, e)
            mbox = lv.msgbox(lv.layer_top())
            mbox.add_title("SHA256 failed")
            mbox.add_text(str(e))
            close = mbox.add_close_button()
            close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
            return

        digest_hex = "".join("{:02x}".format(b) for b in h.digest())
        name = path.rstrip("/").split("/")[-1]
        mbox = lv.msgbox(lv.layer_top())
        mbox.add_title("SHA256: " + name)
        text_label = mbox.add_text(digest_hex)
        if text_label:
            text_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        close = mbox.add_close_button()
        close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)


AppManager.register_activity("pick_file", FileExplorerActivity)
