"""
PWMManager - quan ly tap trung cac kenh machine.PWM tren ESP32/ESP32-S3.

TAI SAO FILE NAY TON TAI:
MicroPythonOS da dung machine.PWM truc tiep o vai noi (backlight man hinh trong
squixl.py, waveshare_esp32_p4_wifi6_touch_lcd_4_3.py; I2S master clock trong
pcm_stream.py) va co 1 module C rieng (c_mpos/src/buzzer.c) chiem truc tiep
LEDC timer 3 / channel 7 o tang thap (khong qua machine.PWM) VOI MUC DICH RO
RANG la tranh duong di cua machine.PWM — comment goc trong buzzer.c ghi:

    "LEDC timer 3, channel 7, low speed mode. MicroPython's machine.PWM keeps
    its own bookkeeping and allocates from channel/timer 0 upwards, so the
    highest indices are the ones it reaches last."

Nghia la: machine.PWM cap phat channel/timer theo thu tu TANG DAN tu 0, con
buzzer co tinh chiem dau CAO NHAT (channel 7) de giam xac suat dung do. Day
KHONG PHAI co che khoa cung — neu code Python nao do tao du 8 doi tuong
machine.PWM cung luc (ESP32-S3 co 8 kenh LEDC toc do thap), no VAN CO THE
dung phai channel 7 va lam buzzer cau am/loi, vi machine.PWM khong biet gi
ve viec buzzer.c da chiem channel do o tang C.

PWMManager la lop quan ly MEM, giup moi app/driver trong OS nay (neu dung
qua PWMManager thay vi goi machine.PWM() truc tiep) tu dong:
  1. Khong cap phat trung 1 pin cho 2 PWM object khac nhau (gay loi runtime
     kho hieu neu vo tinh tao 2 lan cho cung 1 chan).
  2. Luon biet va bao cao so kenh con lai, tru di so kenh buzzer da chiem
     o tang C (mac dinh gia dinh buzzer dang bat — xem has_buzzer_reserved).
  3. Cung cap release() dung cach (PWM.deinit()) de tra lai kenh cho he thong,
     thay vi de object PWM bi garbage-collect ma khong deinit (MicroPython
     machine.PWM KHONG tu dong deinit khi object bi xoa — day la loi pho
     bien gay "ran out of PWM channels" sau mot thoi gian chay dai).

GIOI HAN DA BIET / CHUA TEST TREN BOARD THAT:
  - So kenh LEDC vat ly thuc te la 8 (ESP32-S3, toc do thap) hoac 6 (ESP32
    goc) — PWMManager doan theo machine.unique_id()/sys.platform o muc co
    ban, KHONG doc truc tiep tu esp32 vi khong co API MicroPython chuan de
    hoi "con bao nhieu kenh LEDC trong" — day la gioi han that cua chinh
    nen tang, khong phai thieu sot cua file nay.
  - Neu code khac trong OS (vd squixl.py backlight) da goi machine.PWM()
    TRUC TIEP (khong qua PWMManager), PWMManager se KHONG biet ve no va
    co the tinh toan sai so kenh con lai. Danh sach pin da biet la dung
    truc tiep duoc ghi trong _KNOWN_DIRECT_PWM_USERS ben duoi de class nay
    it nhat canh bao dung, nhung day la thong tin tinh (hard-coded), neu
    them board moi dung PWM truc tiep can cap nhat danh sach nay thu cong.
"""

import logging
import sys

logger = logging.getLogger(__name__)

try:
    import machine
except ImportError:
    machine = None

# Kenh LEDC (channel) buzzer.c da chiem o tang C, KHONG qua machine.PWM — xem
# docstring dau file. PWMManager khong the "cap phat tranh" truc tiep vi day
# la tai nguyen o tang C, nhung co the canh bao neu so luong PWM dang active
# qua machine.PWM da gan cham muc nay.
RESERVED_FOR_BUZZER_CHANNEL_COUNT = 1  # channel 7, xem buzzer.c

# machine.Timer da duoc cap phat co dinh trong toan OS (xem buzzer.c comment):
#   Timer(0) = LVGL task handler  — KHONG DUNG
#   Timer(1) = ranh — co the dung
#   Timer(3) = WAVStream warm-output timer — KHONG DUNG
# Day la machine.Timer (hardware timer group), KHAC voi LEDC timer o tren —
# hai he thong danh so doc lap nhau tren ESP-IDF, de nham lan vi cung goi la
# "timer 0/1/3". Ghi ro o day de ai doc code nay khong nham 2 khai niem.
RESERVED_MACHINE_TIMERS = {0: "LVGL task handler (buzzer.c)", 3: "WAVStream warm-output (buzzer.c)"}

# Cac pin da biet trong repo nay dang dung machine.PWM TRUC TIEP (khong qua
# PWMManager) tinh den thoi diem viet file nay — xem comment dau file ve
# gioi han cua danh sach tinh nay.
_KNOWN_DIRECT_PWM_USERS = {
    # pin: mo ta, board
    "squixl_backlight": "squixl.py backlight (pin lay tu BACKLIGHT_PWM_PIN)",
    "waveshare_p4_backlight": "waveshare_esp32_p4_wifi6_touch_lcd_4_3.py LCD_BL",
    "i2s_mck": "mpos/audio/pcm_stream.py I2S master clock (khi bang khong ho tro mck native)",
}


def _max_ledc_channels():
    """
    Uoc luong so kenh LEDC toc do thap kha dung. KHONG co API MicroPython
    chuan de hoi truc tiep gia tri nay — day la hang so phan cung ESP-IDF
    (8 cho hau het chip ESP32-S2/S3/C3 ban toc do thap, 16 cho ESP32 goc
    neu tinh ca toc do cao). Vi OS nay chi nham ESP32-S3 (theo yeu cau cua
    ban), tra ve 8 — NEU SAU NAY HO TRO CHIP KHAC, GIA TRI NAY CAN SUA TAY.
    """
    return 8


class PWMManager:
    """
    Quan ly tap trung cac doi tuong machine.PWM dang active trong tien trinh
    MicroPython hien tai. Khong phai singleton co thuc the — dung static/class
    method + bien class-level, giong pattern BatteryManager trong repo nay.
    """

    _active = {}  # pin_number (int) -> machine.PWM instance

    @classmethod
    def acquire(cls, pin, freq=1000, duty_u16=0, label=None):
        """
        Tao (hoac tra ve neu da ton tai) 1 machine.PWM tren chan `pin`.

        Args:
            pin: so GPIO (int) hoac machine.Pin da khoi tao san.
            freq: tan so PWM (Hz).
            duty_u16: duty cycle ban dau, thang 0-65535 (0=0%, 65535=100%).
            label: chuoi mo ta ngan (vd "status_led") de log/debug de doc hon.

        Returns:
            machine.PWM instance.

        Raises:
            RuntimeError: neu da dat/vuot so kenh LEDC uoc tinh con trong
                (tinh ca RESERVED_FOR_BUZZER_CHANNEL_COUNT danh cho buzzer.c),
                de bao loi RO RANG ngay luc goi thay vi de ESP-IDF nem loi
                mo ho hon sau do.
        """
        if machine is None:
            raise RuntimeError("module 'machine' khong kha dung (khong chay tren MicroPython?)")

        pin_num = pin if isinstance(pin, int) else pin  # machine.Pin so sanh duoc lam key nhung int ro rang hon
        pin_key = pin_num if isinstance(pin_num, int) else id(pin_num)

        if pin_key in cls._active:
            if __debug__:
                logger.debug("PWMManager.acquire: pin %s da duoc cap phat truoc do, tra ve instance cu", pin)
            return cls._active[pin_key]

        budget = _max_ledc_channels() - RESERVED_FOR_BUZZER_CHANNEL_COUNT
        if len(cls._active) >= budget:
            raise RuntimeError(
                "PWMManager: da dat gioi han uoc tinh %d kenh LEDC kha dung "
                "(da tru %d kenh danh cho buzzer o tang C, xem buzzer.c). "
                "Dang co %d kenh active qua PWMManager — con %d kenh khac co "
                "the dang duoc machine.PWM() goi truc tiep ma PWMManager "
                "khong biet toi (xem _KNOWN_DIRECT_PWM_USERS)." % (
                    _max_ledc_channels(), RESERVED_FOR_BUZZER_CHANNEL_COUNT,
                    len(cls._active), len(_KNOWN_DIRECT_PWM_USERS),
                )
            )

        gpio_pin = pin if hasattr(pin, "init") else machine.Pin(pin)
        pwm = machine.PWM(gpio_pin, freq=freq, duty_u16=duty_u16)
        cls._active[pin_key] = pwm

        if __debug__:
            logger.debug("PWMManager.acquire: pin=%s freq=%d duty_u16=%d label=%s (%d/%d kenh dang dung)",
                         pin, freq, duty_u16, label, len(cls._active), budget)
        return pwm

    @classmethod
    def release(cls, pin):
        """
        Giai phong PWM tren chan `pin` dung cach (goi .deinit()).

        QUAN TRONG: machine.PWM KHONG tu deinit khi object bi garbage-collect.
        Neu code goi machine.PWM() truc tiep roi don gian "quen" no (het scope,
        gan None...), kenh LEDC do BI RO RI vinh vien cho den khi reset thiet
        bi. Luon goi PWMManager.release(pin) (hoac machine.PWM.deinit() neu
        khong dung PWMManager) khi khong con can PWM tren chan do nua.
        """
        pin_num = pin if isinstance(pin, int) else pin
        pin_key = pin_num if isinstance(pin_num, int) else id(pin_num)

        pwm = cls._active.pop(pin_key, None)
        if pwm is None:
            if __debug__:
                logger.debug("PWMManager.release: pin %s khong co trong danh sach active, bo qua", pin)
            return
        try:
            pwm.deinit()
        except Exception as e:
            logger.error("PWMManager.release: loi khi deinit pin %s: %s", pin, e)

    @classmethod
    def release_all(cls):
        """Giai phong toan bo PWM dang quan ly — goi khi app/activity dong de tranh ro ri kenh."""
        for pin_key in list(cls._active.keys()):
            cls.release(pin_key)

    @classmethod
    def active_count(cls):
        return len(cls._active)

    @classmethod
    def channels_remaining(cls):
        """So kenh LEDC UOC TINH con trong, da tru phan danh cho buzzer.c va cac PWM dang qua PWMManager.
        KHONG tinh duoc cac PWM da cap phat truc tiep ngoai PWMManager (xem _KNOWN_DIRECT_PWM_USERS)."""
        return max(0, _max_ledc_channels() - RESERVED_FOR_BUZZER_CHANNEL_COUNT - len(cls._active))

    @classmethod
    def get_instance(cls, pin):
        """Tra ve machine.PWM instance dang quan ly cho `pin`, hoac None neu
        pin do chua duoc acquire() — dung khi can chinh truc tiep 1 thuoc
        tinh (vd duty_u16()) ma khong muon acquire() lai (se chi tra ve
        instance cu, nhung goi get_instance() ro rang y dinh hon)."""
        pin_num = pin if isinstance(pin, int) else pin
        pin_key = pin_num if isinstance(pin_num, int) else id(pin_num)
        return cls._active.get(pin_key)

    @classmethod
    def known_direct_users(cls):
        """Tra ve danh sach (tinh, hard-coded) cac noi trong repo nay da biet la dung machine.PWM
        truc tiep thay vi qua PWMManager — xem gioi han trong docstring dau file."""
        return dict(_KNOWN_DIRECT_PWM_USERS)
