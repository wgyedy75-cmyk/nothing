# Hướng dẫn: Secure Boot v2, Flash Encryption, NVS Encryption, ESP-ADF

Tài liệu này dành riêng cho **luồng build thật của MicroPythonOS** (`scripts/build_mpos.sh` →
`make.py` của `lvgl_micropython` → ESP-IDF), không phải luồng `idf.py` chung chung. Nguồn tham
khảo chính thức Espressif cho ESP32-S3 cụ thể (không phải ESP32/C3, các chip có vài khác biệt
về số eFuse block):
- https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/security/security-features-enablement-workflows.html
- https://developer.espressif.com/blog/trying-out-esp32-c3s-security-features-using-qemu (danh sách macro `CONFIG_*` — xác nhận đúng tên, áp dụng được cho S3)
- https://docs.espressif.com/projects/esp-idf/en/v5.1/esp32/api-guides/partition-tables.html (định dạng partition `nvs_keys`)

## ⚠️ Cảnh báo bắt buộc đọc trước khi làm bất kỳ bước nào

- **Đốt eFuse (`espefuse.py burn_efuse`, `burn_key`) KHÔNG THỂ HOÀN TÁC.** Làm sai thứ tự hoặc
  sai tham số có thể **brick vĩnh viễn** thiết bị (không boot lại được, không sửa được).
- Mọi lệnh dưới đây **chỉ nên chạy trên 1 board thử nghiệm riêng**, không phải board bạn đang
  dùng hàng ngày, cho đến khi bạn tự tin với quy trình.
- Thứ tự bắt buộc khi dùng cả 2: **bật Flash Encryption TRƯỚC, Secure Boot v2 SAU** (theo đúng
  tài liệu Espressif ở trên) — làm ngược thứ tự gây xung đột eFuse không sửa được.
- **Đã code sẵn trong `scripts/build_mpos.sh`**: cờ `--secure` (xem mục 1) bật Flash Encryption
  Development mode + NVS Encryption khi build. Đây vẫn là macro **build-time** — bản thân việc
  build KHÔNG đốt eFuse gì cả; eFuse chỉ bị đốt ở **lần boot đầu tiên của chính thiết bị thật**
  sau khi flash file firmware đã build với cờ đó. Vì vậy build thử với `--secure` vẫn an toàn
  (chưa đốt gì) — rủi ro chỉ xảy ra khi bạn thực sự **flash + cấp nguồn cho board thật**.
- Secure Boot v2 (mục 2) **đã được code** ở mức tối đa có thể tự động hoá an toàn: cờ
  `--secure-boot` tự tạo signing key + ký firmware lúc build (không đụng eFuse). Việc **thực
  sự ghi vào eFuse** (`espefuse.py burn_key_digest`) vẫn là script riêng
  (`scripts/secure_boot_burn_efuse.sh`), bạn phải tự chạy và tự gõ xác nhận — đây là ranh giới
  không thể vượt qua bằng tự động hoá: nếu Claude tự tạo signing key rồi tự đốt eFuse thay bạn,
  Secure Boot sẽ vô nghĩa (chữ ký đó không còn là bí mật chỉ bạn giữ).

## 1. ĐÃ LÀM: cờ `--secure` trong `scripts/build_mpos.sh` (TLS 1.3 luôn bật, Flash+NVS Encryption opt-in)

Khác với dự kiến ban đầu ở bản nháp tài liệu này, phần này **đã được code thẳng vào
`scripts/build_mpos.sh`** (không chỉ là hướng dẫn) — xem đoạn ngay sau dòng
`usbhost=0` (cờ `--usb`) và đoạn `extra_configs=` trong nhánh `esp32s3`:

- **`CONFIG_MBEDTLS_SSL_PROTO_TLS1_3=y`** — luôn được thêm cho mọi build `esp32s3`/`unphone`,
  không cần cờ gì, vì không đụng eFuse (an toàn tuyệt đối, chỉ bật thêm 1 tính năng mbedTLS).
- **Flash Encryption (Development mode) + NVS Encryption (HMAC scheme)** — CHỈ bật khi build
  với cờ `--secure`:
  ```bash
  ./scripts/build_mpos.sh esp32s3 --secure
  ```
  Đây là lựa chọn thiết kế có chủ đích: Flash Encryption Development mode **tự đốt eFuse
  `SPI_BOOT_CRYPT_CNT` ngay ở lần boot đầu tiên** sau khi flash — không hoàn tác được. Nếu bật
  mặc định cho mọi build `esp32s3` (kể cả khi không gõ `--secure`), bất kỳ ai chạy
  `./build_mpos.sh esp32s3` theo cách thông thường (như toàn bộ phần còn lại của OS vẫn làm)
  sẽ vô tình đốt eFuse trên board của họ mà không hay biết. Gõ `--secure` là hành động cố ý,
  không cần hỏi xác nhận thêm lần nữa — script in cảnh báo rõ ràng 1 lần khi cờ này được dùng.

**Scheme NVS Encryption đã chọn: HMAC Peripheral-Based** (`CONFIG_NVS_SEC_KEY_PROTECT_USING_HMAC`),
KHÔNG PHẢI Flash-Encryption-Based. Lý do: scheme HMAC tự sinh key ngay trên chip ở lần boot đầu
(qua `nvs_flash_generate_keys_v2()`, xem
https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/storage/nvs_encryption.html),
**không cần thêm partition `nvs_keys` riêng và không cần file key tạo sẵn ở host bằng
`espsecure.py`** — đơn giản hơn hẳn và tránh phải sửa `partitions/esp32s3_16mb_badge.csv`
(tránh rủi ro dịch offset `ota_0`/`ota_1`/`vfs`, làm mất khả năng flash-chéo với ảnh firmware
gốc của badge Fri3d Camp — xem comment đầu file CSV đó). Nếu sau này muốn đổi sang scheme
Flash-Encryption-Based, cần tự thêm partition `nvs_keys` vào CSV và đổi macro trong
`build_mpos.sh` từ `*_USING_HMAC` sang `*_USING_FLASH_ENC`.

**Secure Boot v2 dùng cờ riêng `--secure-boot`, KHÔNG gộp vào `--secure`** — vì nếu bật
`CONFIG_SECURE_BOOT_V2_ENABLED=y` mà chưa có signing key, bootloader build ra sẽ **từ chối
boot ngay cả bản build bình thường**, dễ khiến người dùng tưởng nhầm là lỗi code trong khi thực
ra là thiếu bước ký firmware. Cờ `--secure-boot` tự giải quyết việc này bằng cách tự tạo key
trước khi build tiếp — xem mục 2 để biết chi tiết đầy đủ + bước đốt eFuse riêng.

## 2. ĐÃ LÀM: Secure Boot v2 — cờ `--secure-boot` + script đốt eFuse riêng

Giống mục 1, phần này **đã được code thẳng**, tách thành 2 bước rõ ràng để không bao giờ lẫn
"build" (an toàn) với "đốt eFuse" (không hoàn tác):

**Bước A — build, ký firmware, tự tạo signing key nếu chưa có:**
```bash
./scripts/build_mpos.sh esp32s3 --secure-boot
```
Lần đầu chạy, script tự tạo signing key RSA3072 tại `secure_keys/secure_boot_signing_key.pem`
bằng `espsecure.py generate_signing_key --version 2 --scheme rsa3072` và in cảnh báo backup file
này ngay. Lần sau chạy lại, script **tự phát hiện key đã tồn tại và dùng lại**, không tạo mới
(tránh tình huống tạo nhầm key thứ 2 làm mất khả năng ký khớp với key đã đốt vào eFuse trước đó).
`CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=y` khiến `make.py`/ESP-IDF tự ký app binary bằng key
này ngay trong lúc build — không cần ký tay thêm bước nào. **Bước này hoàn toàn không đụng tới
eFuse hay phần cứng** — chỉ tạo file trên máy bạn.

**Bước B — đốt eFuse (KHÔNG HOÀN TÁC), script riêng, tách khỏi build:**
```bash
./scripts/secure_boot_burn_efuse.sh --port /dev/ttyUSB0
```
Script này **cố tình nằm riêng, không bao giờ được gọi tự động từ `build_mpos.sh`**. Nó:
1. Đọc (chỉ đọc, không ghi) trạng thái eFuse hiện tại của thiết bị bằng
   `espefuse.py summary`, để bạn tự kiểm tra trước khi đồng ý tiếp tục.
2. Tạo digest từ signing key bằng `espsecure.py digest_sbv2_public_key`.
3. **Dừng lại, yêu cầu bạn gõ chính xác chữ `BURN`** (không phải `y`/`yes` — cố tình chọn từ
   dài hơn để tránh gõ nhầm theo phản xạ) trước khi chạy
   `espefuse.py burn_key_digest`. Gõ bất kỳ gì khác sẽ huỷ, không ghi gì vào eFuse.

Sau khi script B chạy xong, **mọi firmware flash sau này lên đúng thiết bị đó đều phải được ký
bằng đúng `secure_keys/secure_boot_signing_key.pem`**, nếu không thiết bị sẽ từ chối boot.

**Chưa test trên board thật** — cú pháp lệnh đã xác nhận đúng theo docs chính thức Espressif
(link ở đầu file), nhưng hành vi thực tế trên phần cứng (thời gian chạy, output chính xác của
`espefuse.py summary`...) chưa được kiểm chứng. Tự đọc kỹ output bước A của script B trước khi
gõ `BURN`.

## 3. Flash Encryption — chuyển từ Development sang Release mode (khi đã sẵn sàng production)

Development mode (`CONFIG_SECURE_FLASH_ENCRYPTION_MODE_DEVELOPMENT=y`) cho phép bạn vẫn flash
lại nhiều lần trong lúc test. Khi sẵn sàng khoá hẳn (production), đổi sang:

```bash
CONFIG_SECURE_FLASH_ENCRYPTION_MODE_RELEASE=y   # thay cho MODE_DEVELOPMENT
```

rồi theo đúng quy trình "Enable Flash Encryption Externally" trong link Espressif ở đầu file
(tạo key bằng `espsecure.py generate_flash_encryption_key`, đốt `SPI_BOOT_CRYPT_CNT`, mã hoá
từng partition có cờ `encrypted` bằng `espsecure.py encrypt_flash_data` trước khi flash).

## 4. Partition table — KHÔNG CẦN sửa (đã tránh được nhờ chọn scheme HMAC ở mục 1)

Bản nháp đầu tiên của tài liệu này dự định thêm partition `nvs_keys` vào
`partitions/esp32s3_16mb_badge.csv`, nhưng sau khi xác nhận lại với docs chính thức Espressif,
scheme HMAC Peripheral-Based đã chọn ở mục 1 **không cần partition riêng này** — key tự sinh
ngay trên chip. File `partitions/*.csv` giữ nguyên, không có thay đổi nào, và tính "flash-chéo"
với ảnh firmware gốc của badge Fri3d Camp (ghi trong comment đầu file CSV) không bị ảnh hưởng.

## 5. ESP-ADF — đánh giá có thực sự cần không trước khi tích hợp

**Xác nhận qua code thật**: audio trong MicroPythonOS hiện dùng `machine.I2S` chuẩn của
MicroPython (`mpos/audio/pcm_stream.py`) và module C riêng cho mic
(`c_mpos/src/pdm_mic.c`, `c_mpos/src/adc_mic.c`) — **không** dùng ESP-ADF (Espressif Audio
Development Framework) ở bất kỳ đâu.

ESP-ADF là 1 framework riêng biệt của Espressif (không phải thành phần mặc định của ESP-IDF),
cung cấp pipeline audio cấp cao (codec, streaming, DSP blocks) — tích hợp nó vào MicroPythonOS
nghĩa là:
1. Thêm ESP-ADF như 1 git submodule/component riêng trong `lvgl_micropython`'s ESP-IDF build.
2. Viết **module C mới** (tương tự `c_mpos/src/pdm_mic.c` hiện có) để expose API ESP-ADF ra
   MicroPython qua `micropython.cmake` user C module — vì ESP-ADF không có binding Python sẵn ở
   bất kỳ đâu (không riêng MicroPythonOS).
3. Đây là khối lượng công việc tương đương viết 1 module C mới từ đầu, không phải "bật 1 cờ".

**Khuyến nghị**: trước khi làm việc này, xác nhận `machine.I2S` + `pdm_mic.c`/`adc_mic.c` hiện
tại có thực sự thiếu tính năng gì bạn cần (ví dụ: echo cancellation, codec cứng cụ thể ES8311...)
mà ESP-ADF mới giải quyết được — nếu không, đây là công sức lớn cho lợi ích chưa rõ.
