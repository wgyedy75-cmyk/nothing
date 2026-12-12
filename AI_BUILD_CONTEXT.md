# NGỮ CẢNH CHO AI / GITHUB COPILOT — ĐỌC TRƯỚC KHI ĐỀ XUẤT BẤT KỲ LỆNH BUILD NÀO

File này mô tả CHÍNH XÁC trạng thái hiện tại của repo này. Đừng đoán, đừng giả định,
đừng tự "sửa giúp" cấu trúc thư mục dựa trên suy luận chung về dự án MicroPython/ESP-IDF.
Mọi câu trả lời về cách build PHẢI dựa trên sự thật dưới đây.

## 1. Đây KHÔNG PHẢI git repo đầy đủ

Thư mục này được tạo bằng cách giải nén 2 file ZIP tải từ GitHub (không phải `git clone`),
rồi chép thủ công `lvgl_micropython` vào đúng vị trí. Vì vậy:

- KHÔNG có `.git` ở gốc (trừ khi bạn đã tự `git init`).
- File `.gitmodules` ở gốc liệt kê 7 submodule, nhưng **tất cả đang là thư mục RỖNG**:
  `freezeFS`, `secp256k1-embedded-ecdh`, `micropython-camera-API`, `micropython-nostr`,
  `esp32-component-rvswd`, `third_party/littlefs2e`, `third_party/mklittlefs`.
- Bên trong `lvgl_micropython/lib/`, các thư mục `esp-idf`, `micropython`, `lvgl`, `SDL`,
  `pycparser` cũng đang **RỖNG** (đây là submodule lồng của `lvgl_micropython`, không phải
  của repo này).

**KHÔNG đề xuất chạy `./scripts/build_mpos.sh` ngay trên trạng thái hiện tại** — nó sẽ
fail ở hàm `check_dangling_symlinks()` hoặc ở bước đầu `make.py` vì các thư mục trên rỗng.

## 2. Việc cần làm trước khi build (thứ tự bắt buộc)

1. Biến thư mục này thành git repo thật: `git init -b main`
2. Add lại 7 submodule ở gốc đúng URL trong `.gitmodules` hiện có (dùng `git submodule add`,
   KHÔNG tự bịa URL khác).
3. Submodule `lvgl_micropython` nếu đã bị người dùng tuỳ biến (patch riêng), phải trỏ về
   một repo GitHub riêng của người dùng (không phải repo gốc MicroPythonOS team), vì nội
   dung trong thư mục `lvgl_micropython/` ở đây có thể KHÁC bản gốc trên GitHub.
4. Sau khi `lvgl_micropython` đã là submodule thật, các submodule lồng của NÓ
   (`lib/esp-idf`, `lib/micropython`, `lib/lvgl`, `lib/SDL`, `lib/pycparser`) sẽ được
   `make.py` (bên trong `lvgl_micropython`) tự động `git submodule update --init` khi
   build chạy — KHÔNG cần người dùng tự thêm 5 submodule này ở bước trên, trừ khi muốn
   kiểm soát version thủ công.
5. `lib/esp-idf` được pin ở **ESP-IDF v5.5.1** theo code trong
   `lvgl_micropython/builder/esp32.py` (hàm `get_espidf()`). Nếu đổi version ESP-IDF,
   rất dễ vỡ build — không tự ý nâng cấp trừ khi người dùng yêu cầu rõ.

## 3. Build KHÔNG chạy được trên Windows cmd.exe / PowerShell thuần

`scripts/build_mpos.sh` là bash script, dùng `patch`, `pushd/popd`, symlink kiểu POSIX.
Chỉ chạy được trên: Linux thật, macOS, WSL2 (Ubuntu), hoặc GitHub Actions runner
(`ubuntu-24.04`, xem `.github/workflows/linux.yml`).

**Nếu người dùng đang ở Windows cmd/PowerShell và hỏi cách build: đề xuất WSL2 hoặc
GitHub Actions, KHÔNG đề xuất chạy trực tiếp `.sh` trên cmd/PowerShell.**

## 4. Cách build đã được kiểm chứng, dùng đúng cái này

### Cách A — GitHub Actions (khuyến nghị nếu máy cá nhân thiếu tài nguyên/dung lượng)
Repo đã có sẵn workflow `.github/workflows/linux.yml` với trigger `workflow_dispatch`,
build sẵn 2 target:
- `./scripts/build_mpos.sh esp32` (dòng ~85)
- `./scripts/build_mpos.sh esp32s3 --usb` (dòng ~176)

Và `.github/workflows/linux-specials.yml` build thêm `esp32-small`, `esp32p4`.

Chỉ cần: push repo (đã có đủ submodule thật theo mục 2) lên GitHub → tab Actions →
bật Actions → chọn workflow → "Run workflow". KHÔNG cần viết workflow mới.

### Cách B — Local trên Linux/macOS/WSL2 có đủ dung lượng (tối thiểu ~15GB trống)
```bash
git clone --recurse-submodules --shallow-submodules <URL_REPO_CUA_BAN>
cd <ten-repo>
sudo apt-get install -y git wget flex bison gperf python3 python3-venv python3-pip \
    cmake ninja-build ccache libffi-dev libssl-dev dfu-util libusb-1.0-0 patch build-essential
./scripts/build_mpos.sh esp32s3
```
KHÔNG tự cài ESP-IDF riêng bằng `install.sh`/`export.sh` thủ công trước — `make.py`
(gọi từ `build_mpos.sh`) tự làm việc đó trong lần build đầu.

## 5. Nếu Copilot được hỏi "tại sao build lỗi X" — kiểm tra theo thứ tự này trước khi đoán

1. Có đang chạy trên Windows cmd/PowerShell không? → không hỗ trợ, cần WSL2/Linux/Actions.
2. `git submodule status` có dòng nào bắt đầu bằng `-` không? (nghĩa là submodule đó
   CHƯA init) → chạy `git submodule update --init --recursive`.
3. Thư mục `lvgl_micropython/lib/esp-idf` có file `export.sh` không? Nếu không, ESP-IDF
   chưa được submodule-update — đừng tự ý tải ESP-IDF rời bằng tay, để `make.py` tự lo.
4. Lỗi liên quan đến dung lượng đĩa ("No space left on device")? → không liên quan gì
   đến code hay cấu hình, chỉ cần dọn ổ đĩa hoặc đổi sang GitHub Actions.

## 6. Đừng tự ý làm những việc sau trừ khi được yêu cầu rõ

- Đừng tự đổi version ESP-IDF, MicroPython, LVGL ghim trong `.gitmodules` của
  `lvgl_micropython`.
- Đừng tự xoá/ghi đè `partitions/*.csv` — các file partition layout đã được tính toán
  khớp với từng board cụ thể.
- Đừng tự thêm `localStorage`/browser-storage nào vào bất kỳ phần web nào của dự án này
  nếu được hỏi — không liên quan context ESP-IDF.
- Đừng tự generate lại `manifests/manifest.py` hay file frozen-manifest nếu không hiểu
  rõ nó ảnh hưởng gì đến firmware size (xem comment trong `scripts/build_mpos.sh`).
