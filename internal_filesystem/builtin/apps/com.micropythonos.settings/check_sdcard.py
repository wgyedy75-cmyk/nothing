"""Check SD Card Activity.

Hien trang thai mount, che do (SPI/SDIO) va dung luong total/used/free cua
the SD, dung lai cac ham da co san trong SDCardManager (mount/is_mounted/
get_mode/format) va shutil.disk_usage (co san trong lib/shutil.py, xem
lib/README.md) thay vi tu viet logic doc dung luong tu dau.

KHONG THE "sua phan vung" (partition table MBR/FAT) theo nghia cuu du lieu
— MicroPython khong co binding toi cac cong cu muc do thap nhu fsck/fdisk.
Cai lam duoc that: kiem tra mount/doc ghi thu (da co trong
SDCardManager._check_mounted qua self-test mkdir/rmdir thu muc tam), va
format lai hoan toan (xoa sach, tao FAT32 moi) khi the bi loi khong mount
duoc — day la cach "sua loi" thuc te duy nhat kha thi o tang nay.
"""

import lvgl as lv
from mpos import Activity, DisplayMetrics, SDCardManager

try:
    import shutil
except ImportError:
    shutil = None


def _format_bytes_simple(n):
    """Dinh dang byte thanh MB/GB de doc. Don gian co y: chi 2 don vi (MB,
    GB) thay vi day du B/KB/MB/GB, vi dung luong SD/flash tren thiet bi nay
    luon o muc MB tro len, khong can hien B/KB."""
    if n is None:
        return "?"
    mb = n / (1024 * 1024)
    if mb < 1024:
        return "%.1f MB" % mb
    return "%.2f GB" % (mb / 1024)


class CheckSDCardActivity(Activity):
    """Hien trang thai va dung luong the SD, voi nut Refresh va Format."""

    status_label = None
    mode_label = None
    usage_label = None
    note_label = None

    def onCreate(self):
        screen = lv.obj()
        screen.set_style_pad_all(DisplayMetrics.pct_of_width(1), lv.PART.MAIN)
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        lv.group_get_default().add_obj(screen)
        self.setContentView(screen)

    def onResume(self, screen):
        super().onResume(screen)
        screen.clean()

        self.status_label = lv.label(screen)
        self.status_label.set_style_text_font(lv.font_montserrat_14, lv.PART.MAIN)

        self.mode_label = lv.label(screen)
        self.mode_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        sep = lv.obj(screen)
        sep.set_size(lv.pct(100), 2)
        sep.set_style_bg_color(lv.color_hex(0x666666), lv.PART.MAIN)

        self.usage_label = lv.label(screen)
        self.usage_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)
        self.usage_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.usage_label.set_width(lv.pct(95))

        self.note_label = lv.label(screen)
        self.note_label.set_style_text_font(lv.font_montserrat_10, lv.PART.MAIN)
        self.note_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
        self.note_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.note_label.set_width(lv.pct(95))
        self.note_label.set_text(
            "Luu y: day la kiem tra mount + dung luong, khong phai cong cu "
            "sua loi phan vung muc thap (fsck). Neu the khong mount duoc, "
            "lua chon thuc te duy nhat la Format (xoa sach, tao FAT32 moi)."
        )

        btn_cont = lv.obj(screen)
        btn_cont.set_style_pad_all(5, lv.PART.MAIN)
        btn_cont.set_width(lv.pct(100))
        btn_cont.set_height(lv.SIZE_CONTENT)
        btn_cont.set_style_border_width(0, lv.PART.MAIN)
        btn_cont.set_flex_flow(lv.FLEX_FLOW.ROW)
        btn_cont.set_style_flex_main_place(lv.FLEX_ALIGN.SPACE_BETWEEN, lv.PART.MAIN)

        back_btn = lv.button(btn_cont)
        back_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        back_lbl = lv.label(back_btn)
        back_lbl.set_text("Back")
        back_lbl.center()
        back_btn.add_event_cb(lambda e: self.finish(), lv.EVENT.CLICKED, None)

        refresh_btn = lv.button(btn_cont)
        refresh_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        refresh_lbl = lv.label(refresh_btn)
        refresh_lbl.set_text("Refresh")
        refresh_lbl.center()
        refresh_btn.add_event_cb(lambda e: self._refresh(), lv.EVENT.CLICKED, None)

        format_btn = lv.button(btn_cont)
        format_btn.set_size(lv.pct(30), lv.SIZE_CONTENT)
        format_lbl = lv.label(format_btn)
        format_lbl.set_text("Format")
        format_lbl.center()
        format_btn.add_event_cb(lambda e: self._confirm_format(), lv.EVENT.CLICKED, None)

        self._refresh()

    def _refresh(self):
        mounted = SDCardManager.is_mounted()
        mode = SDCardManager.get_mode()

        if mounted:
            self.status_label.set_text("Status: Mounted")
            self.status_label.set_style_text_color(lv.color_hex(0x66FF66), lv.PART.MAIN)
        else:
            self.status_label.set_text("Status: Not mounted")
            self.status_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)

        self.mode_label.set_text("Mode: %s" % (mode.upper() if mode else "unknown"))

        if not mounted:
            self.usage_label.set_text("No usage data (card not mounted).")
            return

        if shutil is None:
            self.usage_label.set_text("shutil module not available for disk_usage.")
            return

        mount_point = SDCardManager.get_mount_point()
        try:
            usage = shutil.disk_usage(mount_point)
            self.usage_label.set_text(
                "Total: %s\nUsed: %s\nFree: %s" % (
                    _format_bytes_simple(usage.total),
                    _format_bytes_simple(usage.used),
                    _format_bytes_simple(usage.free),
                )
            )
        except OSError as e:
            self.usage_label.set_text("Error reading disk usage: %s" % e)

    def _confirm_format(self):
        mbox = lv.msgbox(lv.layer_top())
        mbox.add_title("Format SD Card")
        mbox.add_text("This will ERASE ALL DATA on the SD card and create a new FAT32 filesystem. This cannot be undone.")
        cancel = mbox.add_footer_button("Cancel")
        cancel.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)
        confirm = mbox.add_footer_button("Format")
        confirm.add_event_cb(lambda e: self._do_format(mbox), lv.EVENT.CLICKED, None)
        close = mbox.add_close_button()
        close.add_event_cb(lambda e: mbox.delete(), lv.EVENT.CLICKED, None)

    def _do_format(self, mbox):
        mbox.delete()
        self.status_label.set_text("Formatting...")
        ok = SDCardManager.format()
        if ok:
            SDCardManager.mount()
        self._refresh()
