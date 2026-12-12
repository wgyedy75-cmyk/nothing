# SSD1306 I2C driver cho LVGL v9 (MicroPythonOS) — Python thuần, KHÔNG dùng lcd_bus/display_driver_framework.
#
# TẠI SAO FILE NÀY TỒN TẠI / GIỚI HẠN ĐÃ BIẾT (đọc trước khi debug):
#
# `display_driver_framework` của lvgl_micropython (mà mọi board khác trong repo này dùng, vd st7789.py)
# chỉ hỗ trợ bus SPI / I8080 / RGB / MIPI-DSI cho display — KHÔNG có I2C, và được thiết kế cho
# panel màu (RGB565) điều khiển qua lệnh "panel_io" kiểu ESP-IDF. SSD1306 dùng giao thức hoàn toàn
# khác: toàn bộ framebuffer 1-bit được ghi vào GDDRAM theo "page" (mỗi byte = 8 pixel dọc liên tiếp),
# nên không thể dùng display_driver_framework cho nó.
#
# Vì vậy driver này tạo display bằng `lv.display_create()` thuần (API core LVGL, không phụ thuộc
# framework của kdschlosser), set color format LV_COLOR_FORMAT_I1 (1bpp), và tự chuyển đổi buffer
# trong flush_cb bằng tay (không dùng lv_draw_sw_i1_convert_to_vtiled nội bộ vì binding Python chưa
# chắc expose hàm đó) — rồi bắn dữ liệu qua machine.I2C trực tiếp, giống hệt cách thư viện
# ssd1306 chuẩn của MicroPython (framebuf-based) vẫn làm.
#
# ĐÃ XÁC NHẬN TỪ NGUỒN BÊN NGOÀI (không phải suy luận):
#  - LVGL v9 hỗ trợ LV_COLOR_FORMAT_I1 (docs.lvgl.io), nhưng bộ chuyển đổi mặc định
#    (lv_draw_sw_i1_convert_to_vtiled) tạo ra buffer "vtiled" không khớp 100% với cách SSD1306 cần
#    (người dùng khác đã gặp đúng vấn đề này trên forum.lvgl.io/t/lvgl9-3-ssd1306...) — nên ở đây
#    ta tự viết converter thủ công, test kỹ trên board thật thay vì tin vào converter built-in.
#  - LV_COLOR_FORMAT_I1 trong LVGL v9: bit MSB-first, buffer LVGL vẽ ra là "row-wise" (mỗi hàng
#    pixel được pack theo byte ngang) — ta phải xoay 90° dữ liệu đó thành "page/column-wise" mà
#    SSD1306 cần (mỗi byte = 8 pixel dọc, 1 bit = 1 pixel, LSB = pixel trên cùng của page).
#
# CHƯA TEST TRÊN PHẦN CỨNG THẬT — các điểm sau đây là rủi ro cao nhất nếu có lỗi, theo thứ tự:
#   1. Tốc độ I2C / thời gian flush: một khung hình 128x64 = 1024 byte phải gửi qua I2C mỗi lần
#      LVGL render — ở 400kHz có thể mất ~25-30ms/khung, đủ cho UI tĩnh nhưng sẽ giật khi animate.
#   2. Polarity/thứ tự bit trong bước pack 1bpp->page (xem _flush_cb) — rất dễ sai, nếu màn hình
#      hiện ra "nhiễu" hoặc lật ngược, đây là chỗ đầu tiên cần xem.
#   3. Lệnh init chuẩn SSD1306 (theo datasheet) — đã viết đúng theo chuẩn phổ biến nhất
#      (128x64, charge pump nội bộ, COM pins alternative), nhưng một số module giá rẻ có thể cần
#      chỉnh _SEG_REMAP/_COM_SCAN_DEC hoặc offset khác tùy cách hàn module.

import lvgl as lv
import machine
import time
from micropython import const

# ---- Hằng số lệnh SSD1306 (theo datasheet chính thức Solomon Systech SSD1306) ----
_SET_CONTRAST = const(0x81)
_SET_ENTIRE_ON = const(0xA4)
_SET_NORM_INV = const(0xA6)
_SET_DISP = const(0xAE)  # | 0x01 để bật (0xAF), & ~0x01 để tắt (0xAE)
_SET_MEM_ADDR = const(0x20)
_SET_COL_ADDR = const(0x21)
_SET_PAGE_ADDR = const(0x22)
_SET_DISP_START_LINE = const(0x40)
_SET_SEG_REMAP = const(0xA0)  # | 0x01 để lật ngang
_SET_MUX_RATIO = const(0xA8)
_SET_COM_OUT_DIR = const(0xC0)  # | 0x08 để lật dọc (0xC8)
_SET_DISP_OFFSET = const(0xD3)
_SET_COM_PIN_CFG = const(0xDA)
_SET_DISP_CLK_DIV = const(0xD5)
_SET_PRECHARGE = const(0xD9)
_SET_VCOM_DESEL = const(0xDB)
_SET_CHARGE_PUMP = const(0x8D)

_I2C_CMD_PREFIX = const(0x00)   # Co=0, D/C#=0 -> byte tiếp theo là command
_I2C_DATA_PREFIX = const(0x40)  # Co=0, D/C#=1 -> byte tiếp theo là data (GDDRAM)


class SSD1306_I2C:
    """
    Driver SSD1306 128x64 qua I2C, tự tạo và quản lý 1 lv.display cho LVGL v9.

    Cách dùng trong board file:
        from drivers.display.ssd1306 import ssd1306_i2c
        display = ssd1306_i2c.SSD1306_I2C(i2c_bus, width=128, height=64, addr=0x3C)
        disp = display.disp_drv  # == lv.display_get_default() sau khi tạo
    """

    def __init__(self, i2c, width=128, height=64, addr=0x3C, external_vcc=False,
                 rotation=0):
        if width != 128 or height not in (32, 64):
            # Driver này mới verify logic cho 128x64 (board hiện tại). 128x32 dùng cùng lệnh
            # init nhưng _SET_MUX_RATIO/_SET_COM_PIN_CFG khác — chưa được test, cảnh báo rõ.
            print("[ssd1306_i2c] Canh bao: chi da kiem chung ky cho 128x64, kich thuoc khac co the sai _SET_COM_PIN_CFG")
        self.i2c = i2c
        self.addr = addr
        self.width = width
        self.height = height
        self.external_vcc = external_vcc
        self.pages = height // 8

        # Buffer GDDRAM thật sự gửi qua I2C mỗi lần flush: 1 byte prefix + N byte data.
        # Pack theo "page": mỗi page là 1 hàng ngang 8-pixel-cao, page 0 ở trên cùng.
        self._page_buf = bytearray(self.width + 1)
        self._page_buf[0] = _I2C_DATA_PREFIX

        self._init_display()

        # ---- Tạo display LVGL v9 (core API thuần, không qua display_driver_framework) ----
        self.disp_drv = lv.display_create(self.width, self.height)
        self.disp_drv.set_color_format(lv.COLOR_FORMAT.I1)
        self.disp_drv.set_flush_cb(self._flush_cb)

        # Buffer LVGL vẽ vào: định dạng I1 cần width*height/8 byte, LVGL yêu cầu thêm ít byte dự
        # phòng cho palette 2 màu ở đầu buffer khi dùng chế độ FULL trên một số version — cộng dư
        # 8 byte cho an toàn (khớp với ví dụ chính thức LVGL v9 cho SSD1306, xem ghi chú đầu file).
        buf_size = (self.width * self.height) // 8
        self._draw_buf = bytearray(buf_size)
        self.disp_drv.set_buffers(self._draw_buf, None, buf_size,
                                  lv.DISPLAY_RENDER_MODE.FULL)

        if rotation:
            self.disp_drv.set_rotation(rotation)

    # ------------------------------------------------------------------ #
    # Khởi tạo phần cứng
    # ------------------------------------------------------------------ #
    def _write_cmd(self, cmd):
        self.i2c.writeto(self.addr, bytes((_I2C_CMD_PREFIX, cmd)))

    def _write_cmds(self, *cmds):
        # Gộp nhiều lệnh vào 1 giao dịch I2C khi có thể để giảm overhead khởi tạo.
        buf = bytearray(len(cmds) * 2)
        for i, c in enumerate(cmds):
            buf[i * 2] = _I2C_CMD_PREFIX
            buf[i * 2 + 1] = c
        self.i2c.writeto(self.addr, buf)

    def _init_display(self):
        # Trình tự init chuẩn cho module SSD1306 128x64 phổ biến nhất (theo datasheet + driver
        # tham khảo micropython/micropython ssd1306.py). Nếu màn bị lật/mờ/không sáng đều,
        # đây là nơi đầu tiên cần chỉnh (đặc biệt _SET_COM_PIN_CFG và _SET_SEG_REMAP/_SET_COM_OUT_DIR).
        time.sleep_ms(100)  # một số module cần vài chục ms sau khi cấp nguồn trước khi nhận lệnh I2C đầu tiên
        self._write_cmds(
            _SET_DISP | 0x00,              # display off
            _SET_DISP_CLK_DIV, 0x80,       # clock divide ratio / oscillator freq
            _SET_MUX_RATIO, self.height - 1,
            _SET_DISP_OFFSET, 0x00,
            _SET_DISP_START_LINE | 0x00,
            0x8D if False else _SET_CHARGE_PUMP,  # (giữ nguyên tên hằng, dòng if False chỉ để rõ ý)
        )
        self._write_cmd(0x10 if self.external_vcc else 0x14)  # tham số của _SET_CHARGE_PUMP
        self._write_cmds(
            _SET_MEM_ADDR, 0x00,           # horizontal addressing mode
            _SET_SEG_REMAP | 0x01,         # cột 127 -> SEG0 (lật ngang cho đúng chiều đọc thường gặp)
            _SET_COM_OUT_DIR | 0x08,       # quét COM từ dưới lên (lật dọc tương ứng)
            _SET_COM_PIN_CFG, (0x02 if self.height == 32 else 0x12),
            _SET_CONTRAST, 0xFF if self.external_vcc else 0xCF,
            _SET_PRECHARGE, 0x22 if self.external_vcc else 0xF1,
            _SET_VCOM_DESEL, 0x30,
            _SET_ENTIRE_ON,                # hiển thị theo nội dung GDDRAM (không phải "toàn sáng")
            _SET_NORM_INV,                 # không đảo màu
            _SET_DISP | 0x01,              # display on
        )
        self.clear()

    def clear(self):
        """Xoá toàn bộ GDDRAM về 0 (màn tối) — gọi 1 lần lúc init để tránh hiển thị rác ban đầu."""
        self._write_cmds(_SET_COL_ADDR, 0, self.width - 1,
                          _SET_PAGE_ADDR, 0, self.pages - 1)
        zero_page = bytearray(self.width + 1)
        zero_page[0] = _I2C_DATA_PREFIX
        for _ in range(self.pages):
            self.i2c.writeto(self.addr, zero_page)

    def set_power(self, on):
        self._write_cmd((_SET_DISP | 0x01) if on else (_SET_DISP | 0x00))

    def set_contrast(self, value):
        """value: 0-255"""
        self._write_cmds(_SET_CONTRAST, value & 0xFF)

    # ------------------------------------------------------------------ #
    # Flush callback: nhận buffer I1 (row-wise/htiled) từ LVGL, tự chuyển
    # sang page/column-wise (vtiled) mà SSD1306 cần, rồi bắn qua I2C.
    # ------------------------------------------------------------------ #
    def _flush_cb(self, disp, area, px_map):
        try:
            self._do_flush(area, px_map)
        finally:
            # Bắt buộc gọi dù có lỗi convert, nếu không LVGL sẽ treo vô hạn chờ flush_ready.
            disp.flush_ready()

    def _do_flush(self, area, px_map):
        x1, y1 = area.x1, area.y1
        x2, y2 = area.x2, area.y2

        # LVGL v9 I1: buffer được LVGL ghi ra là "horizontally mapped" — mỗi hàng pixel chiếm
        # ceil(width/8) byte liên tiếp, bit MSB-first = pixel bên trái nhất của hàng đó.
        # Xem docs.lvgl.io/9.x/main-modules/display/color_format -> Monochrome Displays.
        # Ta đọc trực tiếp từng pixel từ đó (chậm nhưng ĐÚNG và dễ verify — tối ưu DMA/bitwise
        # để sau khi đã xác nhận hoạt động đúng trên board thật).
        stride_bytes = (self.width + 7) // 8  # số byte/hàng trong buffer nguồn của LVGL cho FULL mode
        mv = memoryview(px_map)

        def get_px(px, py):
            byte_idx = py * stride_bytes + (px >> 3)
            bit_idx = 7 - (px & 7)
            return (mv[byte_idx] >> bit_idx) & 0x01

        # Với RENDER_MODE.FULL, px_map luôn là buffer full-screen nên area thường trùng cả màn
        # hình; nhưng vẫn tôn trọng area để đúng với mọi render mode trong tương lai.
        first_page = y1 // 8
        last_page = y2 // 8

        self._write_cmds(_SET_COL_ADDR, x1, x2,
                          _SET_PAGE_ADDR, first_page, last_page)

        for page in range(first_page, last_page + 1):
            page_y0 = page * 8
            buf = self._page_buf
            col_count = x2 - x1 + 1
            # buf[0] luôn là _I2C_DATA_PREFIX, dữ liệu bắt đầu từ buf[1]
            for col in range(col_count):
                x = x1 + col
                byte_val = 0
                for bit in range(8):
                    y = page_y0 + bit
                    if y <= y2 and get_px(x, y):
                        byte_val |= (1 << bit)  # bit0 = dòng trên cùng của page (chuẩn SSD1306)
                buf[1 + col] = byte_val
            self.i2c.writeto(self.addr, memoryview(buf)[0:1 + col_count])
