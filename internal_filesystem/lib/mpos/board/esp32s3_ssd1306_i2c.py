import logging

logger = logging.getLogger(__name__)

if __debug__: logger.debug("esp32s3_ssd1306_i2c.py initialization")
# Hardware config: ESP32-S3 + man OLED SSD1306 128x64, giao tiep I2C.
# - MCU: ESP32-S3 (co PSRAM)
# - Display: SSD1306 128x64 1bpp, I2C, SCL=GPIO9, SDA=GPIO10, dia chi 0x3C (mac dinh pho bien)
# - Driver: xem drivers/display/ssd1306/ssd1306_i2c.py — driver nay viet thuan Python, KHONG
#   dung display_driver_framework/lcd_bus (khong ho tro I2C cho display, xem comment trong file do).
#
# CHUA TEST TREN BOARD THAT. Neu dia chi I2C sai, man khong len, hay chay i2c_bus.scan() truoc
# (xem ham scan_i2c_once() o duoi) de xac nhan dia chi thuc te cua module (0x3C hoac 0x3D).

import time

import lvgl as lv
import machine
from machine import Pin
from micropython import const
from mpos import InputManager

import drivers.display.ssd1306.ssd1306_i2c as ssd1306_i2c

# ---- Chan I2C cho man hinh (theo yeu cau: SCL=9, SDA=10) ----
DISPLAY_I2C_BUS  = const(0)
DISPLAY_SCL      = const(9)
DISPLAY_SDA      = const(10)
DISPLAY_I2C_FREQ = const(400000)  # 400kHz fast-mode; neu man nhieu/mat ket noi, thu giam xuong 100000
DISPLAY_I2C_TIMEOUT_US = const(20000)
DISPLAY_ADDR     = const(0x3C)    # dia chi I2C pho bien nhat cho module SSD1306 0.96"; mot so module la 0x3D

# Do phan giai man hinh
OLED_WIDTH  = const(128)
OLED_HEIGHT = const(64)


def _scan_i2c_once(i2c_bus):
    """Goi ham nay thu cong tu REPL neu man khong len, de xac nhan dia chi I2C that:
        import mpos.board.esp32s3_ssd1306_i2c as b
        b._scan_i2c_once(b.i2c_bus)
    """
    logger.warning("esp32s3_ssd1306_i2c.py: before i2c.scan()")
    try:
        found = i2c_bus.scan()
    except OSError as e:
        logger.error("esp32s3_ssd1306_i2c.py: i2c.scan() failed: %s", e)
        raise
    logger.warning("esp32s3_ssd1306_i2c.py: after i2c.scan()")
    if __debug__: logger.debug("I2C scan tren bus %d: %s", DISPLAY_I2C_BUS, [hex(a) for a in found])
    return found


def _detect_address(i2c_bus):
    """Use the address actually found on the board instead of assuming 0x3C."""
    try:
        found = _scan_i2c_once(i2c_bus)
    except OSError:
        logger.warning("esp32s3_ssd1306_i2c.py: I2C scan failed; falling back to addr=0x%02X",
                       DISPLAY_ADDR)
        return DISPLAY_ADDR
    if 0x3C in found:
        return 0x3C
    if 0x3D in found:
        return 0x3D
    return DISPLAY_ADDR


# ==============================
# Buoc 1: Khoi tao I2C bus va man hinh SSD1306
# ==============================
if __debug__: logger.debug("esp32s3_ssd1306_i2c.py: init I2C + SSD1306")
try:
    logger.warning("esp32s3_ssd1306_i2c.py: before machine.I2C() init")
    i2c_bus = machine.I2C(DISPLAY_I2C_BUS, sda=Pin(DISPLAY_SDA), scl=Pin(DISPLAY_SCL),
                           freq=DISPLAY_I2C_FREQ, timeout=DISPLAY_I2C_TIMEOUT_US)
    logger.warning("esp32s3_ssd1306_i2c.py: after machine.I2C() init")

    display_addr = _detect_address(i2c_bus)

    logger.warning("esp32s3_ssd1306_i2c.py: before SSD1306_I2C() constructor (addr=0x%02X)",
                   display_addr)
    display = ssd1306_i2c.SSD1306_I2C(i2c_bus, width=OLED_WIDTH, height=OLED_HEIGHT,
                                       addr=display_addr)
    logger.warning("esp32s3_ssd1306_i2c.py: after SSD1306_I2C() constructor")
    disp = display.disp_drv  # == lv.display_get_default(), main.py se tu nhan dien qua day
    logger.warning("esp32s3_ssd1306_i2c.py: after disp = display.disp_drv")

    if __debug__: logger.debug("esp32s3_ssd1306_i2c.py: SSD1306 OK (%dx%d, addr=0x%02X)",
                                OLED_WIDTH, OLED_HEIGHT, display_addr)
except OSError as e:
    logger.error("esp32s3_ssd1306_i2c.py: I2C/SSD1306 init failed: %s", e)
    raise
except Exception as e:
    logger.error("esp32s3_ssd1306_i2c.py: loi khoi tao man hinh SSD1306: %s", e)
    raise

# ==============================
# Buoc 2: Khong co cam ung/touch tren board nay (SSD1306 I2C thuan khong tich hop touch).
# Neu sau nay gan them 1 nut bam vat ly cho dieu huong, dang ky InputManager o day
# (xem lilygo_t_display_s3.py de lay pattern keypad_read_cb).
# ==============================

if __debug__: logger.debug("esp32s3_ssd1306_i2c.py finished")
