# Audit driver/tính năng — MicroPythonOS trên ESP32-S3 (PSRAM)

Dựa trên việc đọc trực tiếp mã nguồn trong file zip bạn gửi (không suy đoán). Submodule
`lvgl_micropython/` nằm trống trong zip (git submodule), nên các dòng đánh dấu "ngoài tầm
nhìn" là phần build trên ESP-IDF mà repo kế thừa nhưng không có file cấu hình cụ thể trong zip.

## Đã có sẵn, hoạt động được ngay (xác nhận qua code thật)

| Hạng mục | Bằng chứng trong repo |
|---|---|
| FreeRTOS | Nền tảng ESP-IDF mặc định, MicroPython port esp32 luôn chạy trên FreeRTOS |
| WiFi | `internal_filesystem/lib/mpos/net/wifi_service.py` (class `WifiService`, `is_connected()`) |
| BLE (NimBLE) | Module `bluetooth` chuẩn MicroPython (dùng NimBLE stack trên ESP-IDF) — chưa thấy wrapper riêng trong `mpos/`, app tự gọi `bluetooth.BLE()` trực tiếp |
| I2C / SPI / UART | Dùng trực tiếp qua `machine.I2C`, `machine.SPI`, `i2c.I2C.Bus` (binding riêng của lvgl_micropython cho I2C dùng chung giữa SPI/I2C bus) — thấy ở hầu hết board file (`freenove_esp32s3_display.py`, `waveshare_esp32_s3_touch_lcd_1_54.py`) |
| FATFS | `partitions/*.csv` có partition `vfs` kiểu `fat`; `SDCardManager` (`internal_filesystem/lib/mpos/sdcard.py`) mount SD qua `vfs` |
| NVS | Partition `nvs` có trong mọi file `partitions/*.csv` (vd `esp32s3_16mb_badge.csv`: `nvs, data, nvs, 0xb000, 0x5000`); dùng ở `board/unphone.py` |
| ADC | `BatteryManager.init_adc()` (`internal_filesystem/lib/mpos/battery_manager.py`) — đã xử lý sẵn khác biệt ADC1/ADC2 trên ESP32-S3 |
| PWM | Không thấy wrapper riêng trong `mpos/`, nhưng `machine.PWM` chuẩn MicroPython luôn sẵn có; `buzzer.c` (`c_mpos/src/buzzer.c`) là module C riêng cho buzzer, có thể đã tự quản lý PWM ở tầng C |
| I2S | `c_mpos/src/pdm_mic.c`, `c_mpos/src/adc_mic.c` — module C cho mic; audio ra loa qua `audiomanager.py`. Có nhắc tới ESP-ADF trong yêu cầu của bạn nhưng **không tìm thấy** tham chiếu ESP-ADF nào trong repo — audio hiện dùng mbedTLS+machine.I2S chuẩn, không phải ESP-ADF framework |
| DMA | Dùng ngầm bởi `display_driver_framework`/`lcd_bus` cho các màn SPI hiện có (ví dụ `st7789.py`), và bởi `machine.I2S` |
| TLS 1.2 | `download_manager.py`, `audiomanager.py`, `stream_rtttl.py` dùng `ssl`/mbedTLS; `CONFIG_MBEDTLS_TLS_CLIENT_ONLY=y` đã có sẵn trong `build_mpos.sh` |
| **TLS 1.3** | ✅ **Đã thêm** `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` vào `extra_configs` trong `scripts/build_mpos.sh` (xác nhận qua docs.espressif.com: macro này KHÔNG bật mặc định trong mọi preset mbedTLS, cần khai báo rõ) |
| GPIO | `machine.Pin` dùng khắp nơi |

## Thiếu / cần làm thêm (xác nhận qua vắng mặt trong repo)

| Hạng mục | Tình trạng thật | Việc cần làm |
|---|---|---|
| **Secure Boot v2** | ✅ **Đã code**: `./scripts/build_mpos.sh esp32s3 --secure-boot` tự tạo signing key + ký firmware lúc build | Build xong, chạy `./scripts/secure_boot_burn_efuse.sh --port /dev/ttyUSB0` (script riêng, tự hỏi xác nhận gõ "BURN") để đốt eFuse — đây là bước **duy nhất** không tự động hoá được, vì tự đốt thay bạn sẽ làm vô nghĩa chính cơ chế bảo mật |
| **Flash encryption** | ✅ **Đã code**: `./scripts/build_mpos.sh esp32s3 --secure` bật `CONFIG_SECURE_FLASH_ENC_ENABLED=y` + Development mode | Chỉ cần build với cờ `--secure`. Build không đốt eFuse gì — eFuse chỉ bị đốt ở lần flash+boot đầu tiên trên thiết bị thật (không hoàn tác), xem cảnh báo trong `SECURITY_SETUP.md` |
| **NVS encryption** | ✅ **Đã code**: cùng cờ `--secure` bật `CONFIG_NVS_ENCRYPTION=y` với scheme **HMAC Peripheral-Based** (không cần sửa partition CSV — xem `SECURITY_SETUP.md` mục 1 để biết lý do chọn scheme này) | Chỉ cần build với cờ `--secure`, không cần sửa file nào khác |
| **ESP-ADF** | Không có trong `.gitmodules`, không có file nào tham chiếu | Audio hiện dùng `machine.I2S` chuẩn — nếu thực sự cần ESP-ADF (framework riêng của Espressif, không phải thành phần ESP-IDF mặc định) thì đây là một tích hợp lớn, cần đánh giá có thật sự cần thiết hay `machine.I2S` hiện tại đã đủ |
| **BLE security (pairing/bonding)** | Không thấy code quản lý bonding/pairing trong `mpos/` | Cần viết wrapper dùng `bluetooth.BLE().config()` với `bond`, `mitm`, `io`, `le_secure` — ESP-IDF NimBLE hỗ trợ sẵn, chỉ là chưa có code MicroPythonOS nào gọi tới |
| **SSD1306** | Không hỗ trợ (xem driver mới viết trong `drivers/display/ssd1306/`) | Đã viết — xem phần dưới |
| **Status bar CPU/RAM/nhiệt/wifi/sd/ble/flash/psram** | `topmenu.py` gốc chỉ có vài mục (wifi, battery, clock), không đủ hết danh sách bạn muốn | Đã viết `topmenu_mono.py` — xem phần dưới. **Lưu ý: không có "CPU %"** — MicroPython không expose % tải CPU theo cách chuẩn, chỉ có `machine.freq()` (xung nhịp MHz) |

## File đã viết/sửa trong lần này (đã gộp thẳng vào cây thư mục MicroPythonOS-main)

1. `internal_filesystem/lib/drivers/display/ssd1306/ssd1306_i2c.py` (MỚI) — driver SSD1306 cho
   LVGL v9, viết thuần Python, không qua `lcd_bus`/`display_driver_framework` (framework đó
   không hỗ trợ I2C cho display). **Chưa test trên board thật** — xem comment đầu file về các
   điểm rủi ro cao nhất.
2. `internal_filesystem/lib/mpos/board/esp32s3_ssd1306_i2c.py` (MỚI) — board config cho
   ESP32-S3 + SSD1306 128x64, I2C SCL=9/SDA=10.
3. `internal_filesystem/lib/mpos/main.py` (ĐÃ SỬA, 1 đoạn nhỏ) — thêm 1 nhánh vào
   `detect_board()` (cùng khối `is_esp32s3`, cạnh nhánh `lilygo_t_watch_s3_plus` đã có sẵn, cùng
   pattern `fail_save_i2c()` + `single_address_i2c_scan()`): scan I2C trên SDA=10/SCL=9 tìm địa
   chỉ `0x3C` hoặc `0x3D` (2 địa chỉ phổ biến của module SSD1306) — nếu thấy, nhận diện là board
   `esp32s3_ssd1306_i2c`. **Rủi ro false-positive thấp nhưng không phải zero**: nếu một board
   khác tình cờ có thiết bị I2C khác ở đúng tổ hợp (SDA=10, SCL=9, địa chỉ 0x3C/0x3D), nó sẽ bị
   nhận nhầm là board SSD1306 này. Nếu gặp vấn đề này, xoá nhánh đó và đặt
   `DeviceInfo.set_hardware_id("esp32s3_ssd1306_i2c")` thủ công trong
   `internal_filesystem/lib/mpos/main.py` ngay trước dòng `board = detect_board()`.
4. `internal_filesystem/lib/mpos/ui/topmenu.py` (ĐÃ SỬA, không phải file riêng) — đây là thay
   đổi quan trọng nhất về cách tích hợp: `topmenu.py` là module lõi được `main.py`, `view.py`,
   `gesture_navigation.py`, `app_manager.py`, `usbmanager.py` và vài driver bàn phím import
   trực tiếp (`mpos/__init__.py` và `mpos/ui/__init__.py` còn re-export `open_bar`, `close_bar`,
   `open_drawer`, `drawer_open` ở cấp cao nhất). Một file riêng như `topmenu_mono.py` sẽ
   **không bao giờ được gọi tới** vì không có cơ chế chọn module theo board trong main.py.
   Do đó, thay vì tạo file mới, ta **sửa trực tiếp `topmenu.py`**: thêm nhánh rẽ ở đầu
   `create_notification_bar()` và `create_drawer()` — nếu `DisplayMetrics.height() <= 64`
   (ngưỡng phát hiện màn mono rất nhỏ kiểu SSD1306), dùng 2 hàm mới
   `_create_notification_bar_mono()` / `_create_drawer_mono()` (status bar 8px, không
   animation, text-only); mọi board màu hiện có (height > 64) đi qua nhánh code gốc
   **không đổi một dòng nào**. File tăng từ 798 → 1056 dòng, đã kiểm tra cú pháp hợp lệ qua
   `ast.parse()` và xác nhận toàn bộ API bắt buộc (`create_notification_bar`, `create_drawer`,
   `open_bar`, `close_bar`, `open_drawer`, `close_drawer`, `toggle_drawer`, `move_to_display`,
   biến `drawer_open`) còn nguyên vẹn.

## Cập nhật: Flash Encryption + NVS Encryption + TLS 1.3 giờ đã code sẵn

8. `scripts/build_mpos.sh` (ĐÃ SỬA) — thêm:
   - `CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y` cho mọi build `esp32s3`/`unphone` (an toàn, luôn bật).
   - Cờ `--secure` (opt-in, chỉ cho target `esp32s3`): bật
     `CONFIG_SECURE_FLASH_ENC_ENABLED=y` + `CONFIG_SECURE_FLASH_ENCRYPTION_MODE_DEVELOPMENT=y`
     (Flash Encryption, Development mode) và `CONFIG_NVS_ENCRYPTION=y` +
     `CONFIG_NVS_SEC_KEY_PROTECT_USING_HMAC=y` + `CONFIG_NVS_SEC_HMAC_EFUSE_KEY_ID=3`
     (NVS Encryption, scheme HMAC — không cần sửa partition CSV). Cờ này **cố ý opt-in thay vì
     mặc định**: build với macro này không đốt eFuse gì, nhưng **flash + boot lần đầu trên
     thiết bị thật thì có**, không hoàn tác được — xem cảnh báo đầy đủ trong `SECURITY_SETUP.md`.
   - Cờ riêng `--secure-boot` (tách khỏi `--secure`, cũng chỉ cho `esp32s3`): tự tạo signing key
     RSA3072 (`espsecure.py generate_signing_key`) nếu chưa có tại
     `secure_keys/secure_boot_signing_key.pem`, dùng lại nếu đã có, rồi bật
     `CONFIG_SECURE_BOOT=y CONFIG_SECURE_BOOT_V2_ENABLED=y` + các macro ký binary liên quan để
     firmware được ký ngay lúc build. **Build với cờ này không đụng eFuse.**

9. `scripts/secure_boot_burn_efuse.sh` (MỚI) — script riêng biệt, **duy nhất trong repo thực sự
   ghi vào eFuse phần cứng** (`espefuse.py burn_key_digest`). Cố tình tách khỏi `build_mpos.sh`
   để "build" và "đốt eFuse không hoàn tác" không bao giờ lẫn vào nhau. Luồng: đọc trạng thái
   eFuse hiện tại (chỉ đọc) → tạo digest từ signing key → dừng lại bắt gõ chính xác chữ `BURN`
   (không phải y/n) → mới thực sự đốt. **Chưa test trên board thật.**

**→ Xem `SECURITY_SETUP.md` ở gốc repo** để biết chi tiết đầy đủ cách dùng cả 2 cờ và script
đốt eFuse. Phần duy nhất không thể tự động hoá: chính hành động gõ `BURN` và cắm board thật vào
— đây là ranh giới cố ý, vì Claude tự đốt eFuse thay bạn sẽ làm vô nghĩa chính cơ chế bảo mật.

## SentinelFS — phát hiện bất thường file (MỚI)

10. `internal_filesystem/lib/mpos/sentinelfs.py` (MỚI) — 5 tín hiệu: Shannon entropy tổng thể,
    layered entropy (chia file làm 4 đoạn, phát hiện đoạn bị "nhồi" dữ liệu ngẫu nhiên khác
    thường so với phần còn lại), magic number vs extension mismatch, change velocity (số file
    đổi SHA256 trong cửa sổ 10s), vị trí bất thường (file `.py` ngoài `apps/`/`builtin/`/`lib/`).
    Ngưỡng entropy (6.4 bit/byte) lấy từ số liệu thật trong patent US11178172 về phát hiện
    ransomware — **chưa hiệu chỉnh trên dữ liệu thật của board này**, xem docstring đầu file.
    **KHÔNG PHẢI antivirus truyền thống** — không chặn được gì đang chạy (MicroPython không có
    khái niệm process), chỉ cảnh báo bất thường dựa trên thống kê.
11. `internal_filesystem/builtin/apps/com.micropythonos.settings/sentinelfs_scan.py` (MỚI) —
    Settings Activity: nút "Scan now" (quét thủ công `/sd/`), toggle "Quét nền tự động" (mỗi
    10 phút qua `lv.timer_create`), danh sách cảnh báo gần nhất, nút Clear.
12. File Manager (`file_explorer_activity.py`) giờ gọi `SentinelFS.record_change()` sau mỗi
    Delete/Rename/Paste/New — để tín hiệu "change velocity" có dữ liệu thật để theo dõi.

## Full app vào build (MỚI)

13. `scripts/preload_apps.txt` (ĐÃ SỬA) — từ 18 lên 37 app `repo` (tổng 39 entry kể cả 2
    `badgehub`). Loại trừ có chủ đích: `com.micropythonos.errortest*` (3 app, manifest tự ghi
    "Test app with intentional error"), và `doom_launcher`/`duke_launcher`/`duke3d`/
    `retrocore_launcher` (dùng cơ chế app-partition XIP riêng — `ota_2`/`ota_3` trong
    `partitions/esp32s3_16mb_badge.csv` — không nạp qua filesystem `apps/`, thêm vào đây mà
    không build kèm native core sẽ chỉ tạo launcher báo lỗi khi mở). Đã xác nhận bằng cách chạy
    thật `preload_fs.parse_apps()` (không chỉ đọc cú pháp) và kiểm tra mọi thư mục app tồn tại.
    Thêm ~944 KB source (nén `.mpy` sẽ nhỏ hơn nhiều, theo tỷ lệ ghi trong comment gốc của file).

## BLE Security UI + PWM Test UI (MỚI)

14. `internal_filesystem/builtin/apps/com.micropythonos.settings/ble_security_settings.py`
    (MỚI) — bật/tắt `BLESecurityManager` (IO capability mặc định `NO_INPUT_OUTPUT`, vì board
    không có màn cảm ứng/bàn phím để xác nhận passkey), xem dung lượng file bonding đã lưu, nút
    xoá toàn bộ bonding (`/ble_secrets.json`).
15. `internal_filesystem/builtin/apps/com.micropythonos.settings/pwm_test.py` (MỚI) — nhập số
    GPIO + tần số, slider điều khiển duty cycle trực tiếp qua `PWMManager`, tự `release()` khi
    rời màn hình (tránh rò rỉ kênh LEDC nếu người dùng quên bấm Stop).
16. `pwm_manager.py` thêm `get_instance(pin)` (public) — thay cho việc UI PWM Test đọc thẳng
    biến private `_active`, giữ encapsulation sạch.

**Tất cả các mục 10-16 đều chưa test trên board thật.**

## PWM manager và BLE security (MỚI — làm được hoàn toàn bằng code Python/MicroPython)

6. `internal_filesystem/lib/mpos/pwm_manager.py` (MỚI) — `PWMManager`: quản lý tập trung các
   kênh `machine.PWM`, biết trước rằng `buzzer.c` đã chiếm cứng LEDC timer 3/channel 7 ở tầng C
   (xác nhận qua chính comment trong `c_mpos/src/buzzer.c`) để tránh cấp phát trùng, và cung cấp
   `release()` đúng cách (gọi `.deinit()`) để tránh rò rỉ kênh LEDC khi app đóng.
7. `internal_filesystem/lib/mpos/ble_security.py` (MỚI) — `BLESecurityManager`: wrapper cho
   pairing/bonding/MITM protection/LE Secure của module `bluetooth` chuẩn MicroPython (NimBLE),
   dùng đúng API đã xác nhận qua docs chính thức MicroPython + 3 ví dụ độc lập (`bond`, `mitm`,
   `le_secure`, `io` capability, xử lý `_IRQ_PASSKEY_ACTION`/`_IRQ_GET_SECRET`/`_IRQ_SET_SECRET`),
   kèm secret store lưu trên filesystem để bonding tồn tại qua các lần khởi động lại. **Lưu ý
   bảo mật quan trọng**: nếu Flash Encryption chưa bật (mặc định hiện tại của repo), file secret
   này nằm ở dạng không mã hoá trên flash — xem `SECURITY_SETUP.md`.
   Cả 2 class đều được re-export qua `from mpos import PWMManager, BLESecurityManager`.
   **Chưa test trên board thật.**
