"""SentinelFS Scan Activity — man hinh Settings de quet thu cong, xem canh
bao gan day, va bat/tat quet nen dinh ky. Xem lib/mpos/sentinelfs.py cho
logic that va gioi han that cua module nay (KHONG phai antivirus truyen
thong, xem docstring o do)."""

import lvgl as lv
from mpos import Activity, DisplayMetrics, SentinelFS

# Thu muc mac dinh de quet thu cong tu Settings — "/sd/" neu co the SD (noi
# nguoi dung thuong luu file tai ve), fallback "/" neu khong co SD. Ca hai
# deu tu dong bo qua lib/ va builtin/ (xem skip_prefixes trong
# SentinelFS.scan_tree).
_SCAN_ROOT = "/sd/"


class SentinelFSScanActivity(Activity):
    status_label = None
    alerts_label = None
    bg_toggle = None

    def onCreate(self):
        screen = lv.obj()
        screen.set_style_pad_all(DisplayMetrics.pct_of_width(1), lv.PART.MAIN)
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        lv.group_get_default().add_obj(screen)
        self.setContentView(screen)

    def onResume(self, screen):
        super().onResume(screen)
        screen.clean()

        title = lv.label(screen)
        title.set_text("SentinelFS")
        title.set_style_text_font(lv.font_montserrat_14, lv.PART.MAIN)

        subtitle = lv.label(screen)
        subtitle.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        subtitle.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        subtitle.set_long_mode(lv.label.LONG_MODE.WRAP)
        subtitle.set_width(lv.pct(95))
        subtitle.set_text(
            "Phat hien bat thuong file dua tren thong ke (entropy, magic "
            "number, toc do thay doi, vi tri). Khong phai antivirus truyen "
            "thong — xem ghi chu trong code de biet gioi han that."
        )

        sep = lv.obj(screen)
        sep.set_size(lv.pct(100), 2)
        sep.set_style_bg_color(lv.color_hex(0x666666), lv.PART.MAIN)

        self.status_label = lv.label(screen)
        self.status_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)
        self.status_label.set_text("Chua quet lan nao.")

        bg_cont = lv.obj(screen)
        bg_cont.set_width(lv.pct(100))
        bg_cont.set_height(lv.SIZE_CONTENT)
        bg_cont.set_style_border_width(0, lv.PART.MAIN)
        bg_cont.set_style_pad_all(0, lv.PART.MAIN)
        bg_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        bg_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)
        bg_label = lv.label(bg_cont)
        bg_label.set_text("Quet nen tu dong")
        self.bg_toggle = lv.switch(bg_cont)
        if SentinelFS.is_background_scan_active():
            self.bg_toggle.add_state(lv.STATE.CHECKED)
        self.bg_toggle.add_event_cb(self._on_bg_toggle, lv.EVENT.VALUE_CHANGED, None)

        self.alerts_label = lv.label(screen)
        self.alerts_label.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        self.alerts_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.alerts_label.set_width(lv.pct(95))
        self._refresh_alerts_text()

        btn_cont = lv.obj(screen)
        btn_cont.set_width(lv.pct(100))
        btn_cont.set_height(lv.SIZE_CONTENT)
        btn_cont.set_style_border_width(0, lv.PART.MAIN)
        btn_cont.set_style_pad_all(5, lv.PART.MAIN)
        btn_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        btn_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)

        back_btn = lv.button(btn_cont)
        back_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        back_lbl = lv.label(back_btn)
        back_lbl.set_text("Back")
        back_lbl.center()
        back_btn.add_event_cb(lambda e: self.finish(), lv.EVENT.CLICKED, None)

        clear_btn = lv.button(btn_cont)
        clear_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        clear_lbl = lv.label(clear_btn)
        clear_lbl.set_text("Clear")
        clear_lbl.center()
        clear_btn.add_event_cb(lambda e: self._on_clear(), lv.EVENT.CLICKED, None)

        scan_btn = lv.button(btn_cont)
        scan_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        scan_lbl = lv.label(scan_btn)
        scan_lbl.set_text("Scan now")
        scan_lbl.center()
        scan_btn.add_event_cb(lambda e: self._on_scan(), lv.EVENT.CLICKED, None)

    def _on_bg_toggle(self, event):
        if self.bg_toggle.has_state(lv.STATE.CHECKED):
            SentinelFS.start_background_scan(_SCAN_ROOT)
        else:
            SentinelFS.stop_background_scan()

    def _on_clear(self):
        SentinelFS.clear_alerts()
        self._refresh_alerts_text()

    def _on_scan(self):
        # Quet dong bo (khong dung timer/async rieng) — co the lam UI "dung"
        # vai giay neu nhieu file. CHUA DO DAC THOI GIAN THAT tren the SD.
        # Neu qua lau tren thuc te, can chuyen sang quet tung phan qua
        # lv.timer_create thay vi mot lan goi scan_tree() day du.
        self.status_label.set_text("Dang quet %s ..." % _SCAN_ROOT)
        results = SentinelFS.scan_tree(_SCAN_ROOT)
        files_with_alerts = sum(1 for r in results if r.get("alerts"))
        self.status_label.set_text(
            "Da quet %d file trong %s — %d file co canh bao."
            % (len(results), _SCAN_ROOT, files_with_alerts)
        )
        self._refresh_alerts_text()

    def _refresh_alerts_text(self):
        alerts = SentinelFS.get_recent_alerts()
        if not alerts:
            self.alerts_label.set_text("Khong co canh bao nao.")
            self.alerts_label.set_style_text_color(lv.color_hex(0x66FF66), lv.PART.MAIN)
            return
        lines = []
        # Chi hien 10 canh bao gan nhat de tranh label qua dai tren man hinh
        # nho — toan bo van con trong SentinelFS.get_recent_alerts() neu can.
        for entry in alerts[-10:]:
            path = entry.get("path") or "(nhieu file)"
            for a in entry.get("alerts", []):
                lines.append("%s: %s" % (path, a))
        self.alerts_label.set_text("\n".join(lines))
        self.alerts_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)
