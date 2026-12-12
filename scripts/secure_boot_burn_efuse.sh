#!/bin/bash
# secure_boot_burn_efuse.sh — DOT DIGEST SECURE BOOT V2 VAO EFUSE CUA THIET BI THAT.
#
# TACH BIET HOAN TOAN KHOI build_mpos.sh LA CO Y: build chi TAO FILE (khong dong
# cham phan cung), con script nay la buoc DUY NHAT trong toan bo repo thuc su
# GHI VAO CHIP VAT LY mot cach KHONG THE HOAN TAC. Giu 2 viec nay tach roi de
# khong bao gio "build" vo tinh lam luon "dot eFuse".
#
# CHUA TEST TREN BOARD THAT. Lenh duoi day dung dung cu phap espsecure.py/
# espefuse.py chinh thuc cua Espressif (xem SECURITY_SETUP.md de biet nguon),
# nhung chua co phan cung that de chay thu — tu kiem tra lai output cua
# espefuse.py --do-not-confirm summary (buoc 1 ben duoi) truoc khi dong y dot.
#
# CANH BAO DOC KY:
#   - Lenh burn_key_digest KHONG THE HOAN TAC. Lam sai (nham port, nham key,
#     dot nham eFuse) co the BRICK VINH VIEN thiet bi.
#   - Script nay se DUNG LAI va BAT BUOC ban go chinh xac chu "BURN" (khong
#     phai y/n, khong phai yes — go het 1 tu "BURN" vi day la hanh dong qua
#     nghiem trong de chi can an Enter hay go "y" nhanh tay).
#   - Chi chay script nay tren 1 board THU NGHIEM RIENG, khong phai board ban
#     dang dung hang ngay, cho den khi ban tu tin voi quy trinh.

set -e

mydir=$(readlink -f "$0")
mydir=$(dirname "$mydir")
codebasedir=$(readlink -f "$mydir"/..)
signing_key="$codebasedir/secure_keys/secure_boot_signing_key.pem"

usage() {
	echo "Dung: $0 --port /dev/ttyUSB0 [--keyfile DUONG_DAN_KEY.pem]"
	echo ""
	echo "  --port       Cong serial cua thiet bi ESP32-S3 (bat buoc)."
	echo "  --keyfile    Duong dan signing key .pem. Mac dinh:"
	echo "               $signing_key"
	echo "               (file nay duoc ./scripts/build_mpos.sh esp32s3 --secure-boot"
	echo "               tu tao neu chua co, luc build firmware)."
	exit 1
}

port=""
while [[ $# -gt 0 ]]; do
	case "$1" in
		--port)
			port="$2"
			shift 2
			;;
		--keyfile)
			signing_key="$2"
			shift 2
			;;
		*)
			echo "Tham so khong nhan dien: $1"
			usage
			;;
	esac
done

if [ -z "$port" ]; then
	echo "FATAL: thieu --port" >&2
	usage
fi

if [ ! -f "$signing_key" ]; then
	echo "FATAL: khong tim thay signing key tai $signing_key" >&2
	echo "Chay truoc: ./scripts/build_mpos.sh esp32s3 --secure-boot (se tu tao key nay)" >&2
	exit 1
fi

if ! command -v espsecure.py >/dev/null 2>&1; then
	echo "FATAL: espsecure.py khong tim thay. Chay: pip install esptool" >&2
	exit 1
fi
if ! command -v espefuse.py >/dev/null 2>&1; then
	echo "FATAL: espefuse.py khong tim thay. Chay: pip install esptool" >&2
	exit 1
fi

digest_file="$codebasedir/secure_keys/secure_boot_digest.bin"

echo "=========================================================================="
echo "BUOC 1/3: Doc trang thai eFuse HIEN TAI cua thiet bi tren $port (chi doc,"
echo "chua ghi gi ca). Tu kiem tra ky output duoi day truoc khi tiep tuc."
echo "=========================================================================="
espefuse.py --port "$port" --chip esp32s3 summary

echo ""
echo "=========================================================================="
echo "BUOC 2/3: Tao digest tu signing key: $signing_key"
echo "=========================================================================="
espsecure.py digest_sbv2_public_key --keyfile "$signing_key" --output "$digest_file"
echo "Da tao: $digest_file"

echo ""
echo "=========================================================================="
echo "BUOC 3/3: SAP DOT DIGEST NAY VAO EFUSE CUA THIET BI TREN $port."
echo ""
echo "  !!! HANH DONG NAY KHONG THE HOAN TAC !!!"
echo ""
echo "Sau buoc nay, MOI firmware flash sau nay LEN THIET BI NAY deu phai duoc"
echo "ky bang dung file: $signing_key"
echo "Neu mat file key nay sau buoc nay, thiet bi KHONG BAO GIO cap nhat duoc"
echo "firmware nua (phai thay chip/board moi)."
echo ""
echo "Go chinh xac tu BURN (chu hoa, khong co gi khac) de tiep tuc, hoac bat ky"
echo "gi khac de huy:"
echo "=========================================================================="
read -r confirmation
if [ "$confirmation" != "BURN" ]; then
	echo "Da huy. Khong co gi bi ghi vao eFuse."
	exit 0
fi

espefuse.py --port "$port" --chip esp32s3 burn_key_digest "$digest_file"

echo ""
echo "=========================================================================="
echo "DA DOT XONG. Thiet bi tren $port gio chi boot firmware da ky bang:"
echo "  $signing_key"
echo "GIU FILE NAY AN TOAN VA CO BACKUP."
echo "=========================================================================="
