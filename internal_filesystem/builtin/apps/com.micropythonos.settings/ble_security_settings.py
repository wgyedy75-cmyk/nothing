"""BLE Security Settings Activity.

Man hinh Settings de bat/tat BLESecurityManager (pairing/bonding/MITM
protection qua mpos/ble_security.py) va xoa toan bo bonding da luu. Xem
docstring trong ble_security.py cho gioi han that (IO_CAPABILITY_NO_INPUT_
OUTPUT la mac dinh an toan nhat cho board khong co man cam ung/ban phim de
xac nhan passkey that)."""

import os

import lvgl as lv
from mpos import Activity, DisplayMetrics, BLESecurityManager

try:
    import bluetooth
except ImportError:
    bluetooth = None


class BLESecuritySettingsActivity(Activity):
    status_label = None
    enable_toggle = None

    # Instance BLESecurityManager dang active, giu o CLASS-level (giong cach
    # topmenu.py giu notification_bar) de ton tai qua viec dong/mo lai man
    # hinh Settings nay — tat Settings khong co nghia la tat luon BLE radio
    # dang chay cho app khac.
    _security = None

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
        title.set_text("BLE Security")
        title.set_style_text_font(lv.font_montserrat_14, lv.PART.MAIN)

        subtitle = lv.label(screen)
        subtitle.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        subtitle.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        subtitle.set_long_mode(lv.label.LONG_MODE.WRAP)
        subtitle.set_width(lv.pct(95))
        subtitle.set_text(
            "Bat pairing/bonding/MITM protection cho ket noi BLE. Board nay "
            "khong co man cam ung/ban phim rieng de xac nhan passkey, nen "
            "dung che do No Input/Output (khong hoi passkey, van ma hoa "
            "ket noi nhung khong chong duoc MITM hoan toan)."
        )

        sep = lv.obj(screen)
        sep.set_size(lv.pct(100), 2)
        sep.set_style_bg_color(lv.color_hex(0x666666), lv.PART.MAIN)

        self.status_label = lv.label(screen)
        self.status_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        toggle_cont = lv.obj(screen)
        toggle_cont.set_width(lv.pct(100))
        toggle_cont.set_height(lv.SIZE_CONTENT)
        toggle_cont.set_style_border_width(0, lv.PART.MAIN)
        toggle_cont.set_style_pad_all(0, lv.PART.MAIN)
        toggle_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        toggle_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)
        toggle_label = lv.label(toggle_cont)
        toggle_label.set_text("Secure BLE pairing")
        self.enable_toggle = lv.switch(toggle_cont)
        if BLESecuritySettingsActivity._security is not None:
            self.enable_toggle.add_state(lv.STATE.CHECKED)
        self.enable_toggle.add_event_cb(self._on_toggle, lv.EVENT.VALUE_CHANGED, None)

        bonded_label = lv.label(screen)
        bonded_label.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        bonded_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        try:
            size = os.stat("/ble_secrets.json")[6]
            bonded_label.set_text("Bonding data: %d bytes stored" % size)
        except OSError:
            bonded_label.set_text("Bonding data: none stored yet")
        self._bonded_label = bonded_label

        btn_cont = lv.obj(screen)
        btn_cont.set_width(lv.pct(100))
        btn_cont.set_height(lv.SIZE_CONTENT)
        btn_cont.set_style_border_width(0, lv.PART.MAIN)
        btn_cont.set_style_pad_all(5, lv.PART.MAIN)
        btn_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        btn_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)

        back_btn = lv.button(btn_cont)
        back_btn.set_size(lv.pct(45), lv.SIZE_CONTENT)
        back_lbl = lv.label(back_btn)
        back_lbl.set_text("Back")
        back_lbl.center()
        back_btn.add_event_cb(lambda e: self.finish(), lv.EVENT.CLICKED, None)

        clear_btn = lv.button(btn_cont)
        clear_btn.set_size(lv.pct(45), lv.SIZE_CONTENT)
        clear_lbl = lv.label(clear_btn)
        clear_lbl.set_text("Clear bonding")
        clear_lbl.center()
        clear_btn.add_event_cb(lambda e: self._confirm_clear_bonding(), lv.EVENT.CLICKED, None)

        self._refresh_status()

    def _refresh_status(self):
        if bluetooth is None:
            self.status_label.set_text("Status: bluetooth module not available")
            self.status_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)
            return
        if BLESecuritySettingsActivity._security is not None:
            self.status_label.set_text("Status: Active (bond+MITM+LE Secure)")
            self.status_label.set_style_text_color(lv.color_hex(0x66FF66), lv.PART.MAIN)
        else:
            self.status_label.set_text("Status: Inactive")
            self.status_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)

    def _on_toggle(self, event):
        if self.enable_toggle.has_state(lv.STATE.CHECKED):
            if bluetooth is None:
                self.enable_toggle.remove_state(lv.STATE.CHECKED)
                return
            ble = bluetooth.BLE()
            security = BLESecurityManager(ble, io_capability=BLESecurityManager.IO_CAPABILITY_NO_INPUT_OUTPUT)
            security.activate()
            BLESecuritySettingsActivity._security = security
        else:
            # Khong co API "deactivate" rieng trong BLESecurityManager (xem
            # ble_security.py) — tat o day nghia la ngung tham chieu instance
            # (ble.active(False) se tat ca radio, anh huong app khac dang
            # dung BLE, nen KHONG goi o day; chi ngung quan ly bao mat, radio
            # van hoat dong binh thuong nhu truoc khi bat tinh nang nay).
            BLESecuritySettingsActivity._security = None
        self._refresh_status()

    def _confirm_clear_bonding(self):
        mbox = lv.msgbox(lv.layer_top())
        mbox.add_title("Clear BLE bonding")
        mbox.add_text("This removes all saved BLE pairing data. Previously paired devices will need to pair again.")
        cancel = mbox.add_footer_button("Cancel")
        cancel.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
        confirm = mbox.add_footer_button("Clear")
        confirm.add_event_cb(lambda e: self._do_clear_bonding(mbox), lv.EVENT.CLICKED, None)
        close = mbox.add_close_button()
        close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)

    def _do_clear_bonding(self, mbox):
        mbox.delete()
        try:
            os.remove("/ble_secrets.json")
        except OSError:
            pass
        self._bonded_label.set_text("Bonding data: none stored yet")
