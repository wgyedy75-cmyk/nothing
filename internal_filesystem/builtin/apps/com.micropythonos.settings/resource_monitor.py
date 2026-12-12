"""Resource Monitor Activity.

Theo doi RAM heap/PSRAM/flash free, so luong coroutine task (TaskManager) va
kenh PWM dang cap (PWMManager) theo thoi gian, va TU PHAT HIEN xu huong giam
dan khong hoi phuc (dau hieu ro ri bo nho) bang hoi quy tuyen tinh don gian
tren 1 cua so truot — khong dung AI/ML nang, chi la thong ke co ban nhung
van dung nghia la "tu dong phat hien", khong phai chi hien so tho.

GIOI HAN THAT, noi ro de khong hieu nham ve kha nang cua module nay:
- Day KHONG PHAI trinh quan ly tien trinh kieu `ps`/`top` cua Linux.
  MicroPython tren ESP32 khong co khai niem "process" voi PID o tang nay —
  "task" o day la asyncio coroutine quan ly boi TaskManager (mpos/
  task_manager.py), khac han FreeRTOS task o tang C (vd LVGL task handler,
  WAVStream timer trong buzzer.c) ma khong co binding MicroPython nao de
  liet ke tu Python.
- "Phat hien ro ri" o day la CANH BAO XU HUONG (RAM giam deu qua N mau),
  khong phai xac dinh chinh xac app nao gay ro ri — muon biet chinh xac can
  bat/tat tung app roi quan sat RAM truoc/sau thu cong.
"""

import gc
import os

try:
    import esp32
except ImportError:
    esp32 = None

import lvgl as lv
from mpos import Activity, DisplayMetrics, PWMManager, TaskManager

# So mau RAM free luu trong cua so truot de tinh xu huong (hoi quy tuyen
# tinh don gian). 20 mau x chu ky update 2s = 40s lich su — du de phan biet
# "dang giam deu that" voi dao dong binh thuong luc tai nang mot app.
_HISTORY_LEN = 20
_UPDATE_PERIOD_MS = 2000

# Nguong canh bao: RAM giam trung binh qua moi mau (byte/mau). Gia tri nay
# la UOC LUONG, CHUA DUOC HIEU CHINH TREN BOARD THAT — coi la diem khoi dau,
# dieu chinh lai sau khi quan sat hanh vi thuc te cua cac app trong OS nay.
_LEAK_SLOPE_THRESHOLD_BYTES = -500


def _linear_regression_slope(ys):
    """Tra ve do doc (slope) cua hoi quy tuyen tinh don gian tren ys (x = 0..n-1).
    Khong dung thu vien ngoai (numpy khong co tren MicroPython ESP32) — cong
    thuc closed-form chuan cho hoi quy tuyen tinh 1 bien."""
    n = len(ys)
    if n < 2:
        return 0
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((xs[i] - mean_x) * (ys[i] - mean_y) for i in range(n))
    den = sum((xs[i] - mean_x) ** 2 for i in range(n))
    if den == 0:
        return 0
    return num / den


def _psram_free_bytes():
    if esp32 is None or not hasattr(esp32, "idf_heap_info"):
        return None
    for attr_name in ("HEAP_SPIRAM", "HEAP_DATA_SPIRAM", "HEAP_EXTERNAL"):
        cap = getattr(esp32, attr_name, None)
        if cap is None:
            continue
        try:
            info = esp32.idf_heap_info(cap)
            return sum(region[1] for region in info)
        except Exception:
            continue
    return None


class ResourceMonitorActivity(Activity):
    """Hien RAM/PSRAM/flash/task/PWM va canh bao xu huong ro ri RAM."""

    ram_label = None
    psram_label = None
    flash_label = None
    task_label = None
    pwm_label = None
    leak_label = None
    update_timer = None

    def onCreate(self):
        screen = lv.obj()
        screen.set_style_pad_all(DisplayMetrics.pct_of_width(1), lv.PART.MAIN)
        screen.set_flex_flow(lv.FLEX_FLOW.COLUMN)
        lv.group_get_default().add_obj(screen)
        self.setContentView(screen)
        self._ram_history = []

    def onResume(self, screen):
        super().onResume(screen)
        screen.clean()

        title = lv.label(screen)
        title.set_text("Resource Monitor")
        title.set_style_text_font(lv.font_montserrat_14, lv.PART.MAIN)

        sep = lv.obj(screen)
        sep.set_size(lv.pct(100), 2)
        sep.set_style_bg_color(lv.color_hex(0x666666), lv.PART.MAIN)

        self.ram_label = lv.label(screen)
        self.ram_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        self.psram_label = lv.label(screen)
        self.psram_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        self.flash_label = lv.label(screen)
        self.flash_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        self.task_label = lv.label(screen)
        self.task_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        self.pwm_label = lv.label(screen)
        self.pwm_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)

        self.leak_label = lv.label(screen)
        self.leak_label.set_style_text_font(lv.font_montserrat_12, lv.PART.MAIN)
        self.leak_label.set_long_mode(lv.label.LONG_MODE.WRAP)
        self.leak_label.set_width(lv.pct(95))

        back_btn = lv.button(screen)
        back_btn.set_size(lv.pct(40), lv.SIZE_CONTENT)
        back_lbl = lv.label(back_btn)
        back_lbl.set_text("Back")
        back_lbl.center()
        back_btn.add_event_cb(lambda e: self.finish(), lv.EVENT.CLICKED, None)

        self._update(None)
        self.update_timer = lv.timer_create(self._update, _UPDATE_PERIOD_MS, None)

    def onPause(self, screen):
        if self.update_timer:
            self.update_timer.delete()
            self.update_timer = None
        super().onPause(screen)

    def _update(self, timer):
        gc.collect()
        ram_free = gc.mem_free()
        self.ram_label.set_text("RAM free: %d KB" % (ram_free // 1024))

        self._ram_history.append(ram_free)
        if len(self._ram_history) > _HISTORY_LEN:
            self._ram_history.pop(0)

        psram_free = _psram_free_bytes()
        if psram_free is not None:
            self.psram_label.set_text("PSRAM free: %d KB" % (psram_free // 1024))
        else:
            self.psram_label.set_text("PSRAM: N/A")

        try:
            st = os.statvfs("/")
            flash_free = st[0] * st[3]
            self.flash_label.set_text("Flash free: %d KB" % (flash_free // 1024))
        except OSError:
            self.flash_label.set_text("Flash: error reading")

        task_count = len(TaskManager.task_list)
        self.task_label.set_text("Active tasks: %d" % task_count)

        pwm_count = PWMManager.active_count()
        pwm_remaining = PWMManager.channels_remaining()
        self.pwm_label.set_text("PWM channels: %d active, %d remaining (est.)" % (pwm_count, pwm_remaining))

        self._check_leak()

    def _check_leak(self):
        if len(self._ram_history) < _HISTORY_LEN:
            remaining = _HISTORY_LEN - len(self._ram_history)
            self.leak_label.set_text("Collecting baseline... (%d more samples needed)" % remaining)
            self.leak_label.set_style_text_color(lv.color_hex(0x999999), lv.PART.MAIN)
            return

        slope = _linear_regression_slope(self._ram_history)
        if slope < _LEAK_SLOPE_THRESHOLD_BYTES:
            self.leak_label.set_text(
                "WARNING: RAM free da giam deu ~%d byte/mau qua %d mau gan nhat. "
                "Co the co ro ri bo nho — thu dong/mo lai cac app da dung gan day "
                "de xac dinh app nao." % (int(-slope), _HISTORY_LEN)
            )
            self.leak_label.set_style_text_color(lv.color_hex(0xFF6666), lv.PART.MAIN)
        else:
            self.leak_label.set_text("RAM trend: stable (no leak pattern detected)")
            self.leak_label.set_style_text_color(lv.color_hex(0x66FF66), lv.PART.MAIN)
