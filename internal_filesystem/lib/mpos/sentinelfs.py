"""SentinelFS — phat hien bat thuong file dua tren thong ke, khong phai AI/ML
nang va khong phai signature-database antivirus truyen thong.

GIOI HAN THAT, noi ro truoc: day KHONG PHAI antivirus theo nghia PC/Android
(khong co khai niem "virus thuc thi tu dong", khong co sandbox, khong chan
duoc gi dang chay — MicroPython khong co khai niem process). Day la mot bo
CANH BAO BAT THUONG dua tren 5 tin hieu thong ke, lay cam hung tu cac ky
thuat phat hien ransomware/malware thuc te (xem nguon duoi day), ap dung o
muc do kha thi tren ESP32-S3 (vai tram KB RAM, khong co numpy/sklearn).

NGUON KY THUAT (khong tu nghi ra, xem lai khi can kiem chung):
- Shannon entropy + nguong phan biet nen/ma hoa: mau thuc te tu patent US
  11178172 "Methods and systems for detecting a ransomware attack using
  entropy analysis and file update patterns" — RAR nen thuong ~5.05,
  ma hoa manh ~7.8-8.0, nguong phan biet dung o ~0.8 tren thang 0-1 (tuong
  duong ~6.4 tren thang 0-8 cua Shannon entropy don vi byte).
- Layered/segmented entropy (chia file thanh N doan, tinh entropy tung
  doan) de phat hien file bi "nhoi" them du lieu ngau nhien o 1 phan thay
  vi toan bo — cung tu cac patent ransomware-detection da doc.
- Magic number vs extension mismatch — ky thuat pho bien, doc lap voi
  patent nao, dung signature dau file chuan (xem MAGIC_NUMBERS duoi day).
- "Change velocity" (toc do thay doi file) — lay cam hung tu khai niem
  "rate of file modification" trong cac he thong phat hien ransomware thuc
  te: nhieu file doi SHA256 trong khoang thoi gian ngan la dau hieu kinh
  dien cua ransomware/sau quet hang loat.
- Vi tri bat thuong (file .py xuat hien ngoai thu muc apps/) — heuristic
  rieng cua repo nay, dua tren cau truc thu muc thuc te cua MicroPythonOS
  (xem AGENTS.md: builtin/apps/, apps/ la noi app hop le nam).

CHUA TEST TREN BOARD THAT. Nguong entropy/change-velocity la diem khoi dau
tu tai lieu tham khao, CAN duoc hieu chinh lai sau khi quan sat hanh vi
thuc te cua file he thong + file nguoi dung tao tren chinh thiet bi nay —
file nho (vai chuc byte) co entropy dao dong manh hon nhieu so voi file lon,
nen co the can nguong rieng theo kich thuoc file.
"""

import hashlib
import json
import logging
import math
import os
import time

logger = logging.getLogger(__name__)

# ---- Nguong entropy (thang 0.0-8.0, don vi bit/byte cua Shannon entropy) ----
# 6.4 tuong duong ~0.8 tren thang 0-1 ma patent tham khao dung — xem docstring.
ENTROPY_SUSPICIOUS_THRESHOLD = 6.4

# So doan de chia file khi tinh layered entropy. 4 la gia tri khoi dau hop
# ly: du nho de chay nhanh tren ESP32-S3, du lon de phat hien 1 doan bi
# "nhoi" bat thuong so voi 3 doan con lai.
LAYERED_SEGMENTS = 4

# Do lech entropy giua doan cao nhat va doan thap nhat trong 1 file, tinh
# bang bit/byte, de coi la "bat thuong ve phan bo" (vd dau file binh thuong,
# cuoi file bi ghi de bang du lieu ma hoa).
LAYERED_ENTROPY_SPREAD_THRESHOLD = 3.0

# Cua so thoi gian (ms) va nguong so file thay doi trong cua so do de coi
# la "thay doi hang loat bat thuong". UOC LUONG BAN DAU: nguoi dung thong
# thuong hiem khi sua > 5 file trong 10 giay; ransomware/sau quet hang loat
# thuong doi HANG CHUC file trong vai giay.
CHANGE_VELOCITY_WINDOW_MS = 10_000
CHANGE_VELOCITY_THRESHOLD = 5

# Chu ky quet nen tu dong (ms). 10 phut — du thua de khong ton CPU/pin lien
# tuc, du thuong xuyen de phat hien kip thoi.
BACKGROUND_SCAN_PERIOD_MS = 10 * 60 * 1000

_BASELINE_FILE = "/sentinelfs_baseline.json"
_EVENTS_FILE = "/sentinelfs_events.json"

# Chu ky file hop le (magic number) theo vai byte dau — danh sach khong day
# du, chi phu cac loai pho bien se gap tren thiet bi nay (anh, audio, zip/
# app .mpk neu co, python bytecode). Extension khong khop VOI BAT KY entry
# nao trong danh sach nay thi KHONG bi coi la mismatch (tranh false-positive
# cho cac dinh dang chua liet ke, vd .txt/.py/.json von khong co magic
# number co dinh).
MAGIC_NUMBERS = {
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".gif": [b"GIF87a", b"GIF89a"],
    ".bmp": [b"BM"],
    ".zip": [b"PK\x03\x04", b"PK\x05\x06"],
    ".wav": [b"RIFF"],
    ".mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"],
    ".pdf": [b"%PDF"],
}

# Thu muc duoc coi la "hop le" cho file thuc thi (.py). File .py nam NGOAI
# cac prefix nay (vd trong /sd/downloads/, /uploads/) bi coi la vi tri bat
# thuong — theo dung cau truc thu muc thuc te cua MicroPythonOS (xem
# AGENTS.md va manifests/manifest.py: builtin/apps/ va apps/ la noi app
# hop le nam, duoc freeze/preload vao firmware).
_LEGITIMATE_EXECUTABLE_PREFIXES = ("/builtin/apps/", "/apps/", "/lib/")


def _shannon_entropy(data):
    """Entropy Shannon chuan, don vi bit/byte (0.0 - 8.0). Khong dung thu
    vien ngoai — chi dem tan suat byte va ap dung cong thuc entropy."""
    if not data:
        return 0.0
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    length = len(data)
    entropy = 0.0
    for c in counts:
        if c == 0:
            continue
        p = c / length
        # log2(p) = ln(p) / ln(2) — MicroPython's math module co log() co
        # ban (natural log) nhung khong phai luon co log2() truc tiep tren
        # moi build, nen tinh thu cong qua ln de chac chan chay duoc.
        entropy -= p * (math.log(p) / math.log(2))
    return entropy


def _layered_entropy(data, segments=LAYERED_SEGMENTS):
    """Chia data thanh `segments` doan gan bang nhau, tra ve list entropy
    tung doan. File qua nho (< segments byte) tra ve 1 doan duy nhat."""
    n = len(data)
    if n < segments:
        return [_shannon_entropy(data)]
    seg_len = n // segments
    result = []
    for i in range(segments):
        start = i * seg_len
        end = start + seg_len if i < segments - 1 else n
        result.append(_shannon_entropy(data[start:end]))
    return result


def _sha256_hex(data):
    h = hashlib.sha256()
    h.update(data)
    return "".join("{:02x}".format(b) for b in h.digest())


def _check_magic_number(path, data):
    """Tra ve (expected_ok: bool, detail: str) — expected_ok=True nghia la
    KHONG phat hien mismatch (hoac extension khong nam trong MAGIC_NUMBERS
    nen khong kiem tra duoc, coi la binh thuong)."""
    ext = None
    name = path.rstrip("/").split("/")[-1].lower()
    for known_ext in MAGIC_NUMBERS:
        if name.endswith(known_ext):
            ext = known_ext
            break
    if ext is None:
        return True, "extension khong trong danh sach kiem tra"

    signatures = MAGIC_NUMBERS[ext]
    for sig in signatures:
        if data[:len(sig)] == sig:
            return True, "magic number khop voi %s" % ext
    return False, "extension %s nhung magic number khong khop bat ky chu ky nao da biet" % ext


def _check_location(path):
    """Tra ve (ok: bool, detail: str) cho file thuc thi (.py) o vi tri bat
    thuong. File khong phai .py luon duoc coi la ok (khong kiem tra).

    QUAN TRONG: phai dung startswith(), KHONG duoc dung "in" (substring).
    Ly do: voi "in", mot file doc hai dat tai vd "/sd/downloads/apps/payload.py"
    hoac "/sd/my_apps/evil.py" se duoc coi la "hop le" chi vi chuoi "/apps/"
    xuat hien o dau do trong duong dan, du khong phai thu muc goc hop le —
    day la lo hong bypass thuc su vi no vo hieu hoa chinh tin hieu nay."""
    if not path.lower().endswith(".py"):
        return True, "khong phai file .py, bo qua kiem tra vi tri"
    for prefix in _LEGITIMATE_EXECUTABLE_PREFIXES:
        if path.startswith(prefix):
            return True, "nam trong %s, vi tri hop le" % prefix
    return False, "file .py nam ngoai cac thu muc app hop le (%s)" % ", ".join(_LEGITIMATE_EXECUTABLE_PREFIXES)


class SentinelFS:
    """
    API chinh:
        SentinelFS.scan_file(path) -> dict ket qua 1 file (entropy, magic,
            vi tri, so sanh baseline neu co)
        SentinelFS.scan_tree(root) -> list ket qua toan bo cay thu muc
        SentinelFS.record_change(path) -> ghi nhan 1 su kien thay doi file
            (goi tu noi nao do ghi file, vd sau khi File Manager paste/
            rename xong) de theo doi change velocity
        SentinelFS.get_recent_alerts() -> list canh bao tu lan quet gan nhat
        SentinelFS.start_background_scan(root) -> bat quet nen dinh ky qua
            lv.timer_create (xem ghi chu duoi ham do)
    """

    _baseline = None  # dict: path -> {"sha256":, "entropy":, "size":, "scanned_at":}
    _change_log = []  # list cac (path, ticks_ms) gan day, cho change velocity
    _recent_alerts = []
    _bg_timer = None

    # ------------------------------------------------------------------ #
    @classmethod
    def _load_baseline(cls):
        if cls._baseline is not None:
            return
        try:
            with open(_BASELINE_FILE, "r") as f:
                cls._baseline = json.load(f)
        except Exception:
            cls._baseline = {}

    @classmethod
    def _save_baseline(cls):
        try:
            with open(_BASELINE_FILE, "w") as f:
                json.dump(cls._baseline, f)
        except Exception as e:
            logger.error("SentinelFS: loi luu baseline: %s", e)

    # ------------------------------------------------------------------ #
    @classmethod
    def scan_file(cls, path, update_baseline=False):
        """Quet 1 file, tra ve dict ket qua. update_baseline=True se ghi/
        cap nhat baseline cho file nay (dung luc "hoc" lan dau, vd khi File
        Manager tao file moi — xem record_change)."""
        cls._load_baseline()
        result = {
            "path": path,
            "alerts": [],
            "entropy": None,
            "layered_entropy": None,
            "size": None,
            "sha256": None,
        }

        try:
            is_dir = os.stat(path)[0] & 0x4000
        except OSError as e:
            result["alerts"].append("khong the stat file: %s" % e)
            return result
        if is_dir:
            result["alerts"].append("la thu muc, bo qua cac kiem tra noi dung")
            loc_ok, loc_detail = _check_location(path)
            if not loc_ok:
                result["alerts"].append("VI TRI BAT THUONG: " + loc_detail)
            return result

        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            result["alerts"].append("khong doc duoc file: %s" % e)
            return result
        except MemoryError:
            # File qua lon de doc het vao RAM mot lan — bo qua phan entropy/
            # SHA256 thay vi crash ca qua trinh quet. Day la gioi han that
            # cua ESP32-S3 (vai tram KB RAM), khong phai loi logic.
            result["alerts"].append("file qua lon de doc vao RAM, bo qua kiem tra entropy/SHA256")
            loc_ok, loc_detail = _check_location(path)
            if not loc_ok:
                result["alerts"].append("VI TRI BAT THUONG: " + loc_detail)
            return result

        result["size"] = len(data)
        result["entropy"] = _shannon_entropy(data)
        result["layered_entropy"] = _layered_entropy(data)
        result["sha256"] = _sha256_hex(data)

        # Tin hieu 1: entropy tong the
        if result["entropy"] >= ENTROPY_SUSPICIOUS_THRESHOLD:
            result["alerts"].append(
                "ENTROPY CAO: %.2f bit/byte (nguong %.2f) — co the la du lieu da nen/ma hoa"
                % (result["entropy"], ENTROPY_SUSPICIOUS_THRESHOLD)
            )

        # Tin hieu 2: layered entropy (do lech giua cac doan)
        spread = max(result["layered_entropy"]) - min(result["layered_entropy"])
        if spread >= LAYERED_ENTROPY_SPREAD_THRESHOLD:
            result["alerts"].append(
                "PHAN BO ENTROPY BAT THUONG: chenh lech %.2f bit/byte giua cac doan (nguong %.2f) "
                "— mot phan file co the da bi ghi de boi du lieu ngau nhien"
                % (spread, LAYERED_ENTROPY_SPREAD_THRESHOLD)
            )

        # Tin hieu 3: magic number vs extension
        magic_ok, magic_detail = _check_magic_number(path, data)
        if not magic_ok:
            result["alerts"].append("MAGIC NUMBER KHONG KHOP: " + magic_detail)

        # Tin hieu 5: vi tri bat thuong (tin hieu 4 la change velocity, xem
        # record_change/_check_change_velocity rieng, khong phai tren 1 file)
        loc_ok, loc_detail = _check_location(path)
        if not loc_ok:
            result["alerts"].append("VI TRI BAT THUONG: " + loc_detail)

        # So sanh voi baseline neu co
        baseline_entry = cls._baseline.get(path)
        if baseline_entry and not update_baseline:
            if baseline_entry.get("sha256") != result["sha256"]:
                old_entropy = baseline_entry.get("entropy", 0)
                entropy_jump = result["entropy"] - old_entropy
                result["alerts"].append(
                    "FILE DA THAY DOI tu lan quet truoc (SHA256 khac). Entropy: %.2f -> %.2f (%s%.2f)"
                    % (old_entropy, result["entropy"], "+" if entropy_jump >= 0 else "", entropy_jump)
                )

        if update_baseline or baseline_entry is None:
            cls._baseline[path] = {
                "sha256": result["sha256"],
                "entropy": result["entropy"],
                "size": result["size"],
                "scanned_at": time.ticks_ms(),
            }
            cls._save_baseline()

        if result["alerts"]:
            cls._recent_alerts.append(result)
            if len(cls._recent_alerts) > 100:
                cls._recent_alerts.pop(0)

        return result

    @classmethod
    def scan_tree(cls, root="/", update_baseline=False, skip_prefixes=("/lib/", "/builtin/")):
        """Quet de quy tu `root`. skip_prefixes mac dinh bo qua code he
        thong (lib/, builtin/) vi day la file OS da duoc tin tuong luc build,
        quet chung moi lan chi ton thoi gian/pin ma it gia tri — tap trung
        vao file nguoi dung tao/tai ve."""
        results = []
        cls._scan_tree_recursive(root, results, update_baseline, skip_prefixes)
        return results

    @classmethod
    def _scan_tree_recursive(cls, path, results, update_baseline, skip_prefixes):
        for prefix in skip_prefixes:
            if path.startswith(prefix):
                return
        try:
            items = os.listdir(path.rstrip("/") or "/")
        except OSError:
            return
        for item in items:
            full = path.rstrip("/") + "/" + item
            try:
                is_dir = os.stat(full)[0] & 0x4000
            except OSError:
                continue
            if is_dir:
                cls._scan_tree_recursive(full + "/", results, update_baseline, skip_prefixes)
            else:
                results.append(cls.scan_file(full, update_baseline=update_baseline))

    # ------------------------------------------------------------------ #
    # Tin hieu 4: change velocity (toc do thay doi hang loat)
    # ------------------------------------------------------------------ #
    @classmethod
    def record_change(cls, path):
        """Goi ham nay moi khi 1 file duoc ghi/sua/tao (vd tu File Manager
        sau Paste/Rename/New). Theo doi trong cua so CHANGE_VELOCITY_WINDOW_MS
        va canh bao neu vuot CHANGE_VELOCITY_THRESHOLD lan thay doi."""
        now = time.ticks_ms()
        cls._change_log.append((path, now))
        # Don dep cac entry qua cu (ngoai cua so) de list khong phinh to vo han.
        cls._change_log = [
            (p, t) for (p, t) in cls._change_log
            if time.ticks_diff(now, t) <= CHANGE_VELOCITY_WINDOW_MS
        ]
        if len(cls._change_log) >= CHANGE_VELOCITY_THRESHOLD:
            alert = {
                "path": None,
                "alerts": [
                    "THAY DOI HANG LOAT BAT THUONG: %d file thay doi trong %d giay gan nhat "
                    "(nguong %d) — co the la dau hieu ransomware/script quet hang loat"
                    % (len(cls._change_log), CHANGE_VELOCITY_WINDOW_MS // 1000, CHANGE_VELOCITY_THRESHOLD)
                ],
                "changed_paths": [p for (p, t) in cls._change_log],
            }
            cls._recent_alerts.append(alert)
            if __debug__: logger.debug("SentinelFS: change velocity alert: %s", alert["alerts"][0])

    @classmethod
    def get_recent_alerts(cls):
        return list(cls._recent_alerts)

    @classmethod
    def clear_alerts(cls):
        cls._recent_alerts = []

    # ------------------------------------------------------------------ #
    # Quet nen tu dong
    # ------------------------------------------------------------------ #
    @classmethod
    def start_background_scan(cls, root="/sd/"):
        """Bat quet nen dinh ky qua lv.timer_create (dung chung co che timer
        voi phan con lai cua UI, khong tao FreeRTOS task/thread rieng —
        don gian hon va nhat quan voi cach OS nay xu ly viec dinh ky o noi
        khac, vd topmenu.py). Mac dinh quet /sd/ (noi nguoi dung thuong luu
        file tai ve/tao moi) thay vi toan bo "/" de tranh quet lai code he
        thong moi 10 phut mot cach khong can thiet.

        CHUA TEST TREN BOARD THAT — thoi gian 1 lan quet tren the SD thuc
        voi nhieu file chua duoc do dac; neu qua cham lam giat UI, giam tan
        suat (tang BACKGROUND_SCAN_PERIOD_MS) hoac quet it thu muc hon."""
        import lvgl as lv
        if cls._bg_timer is not None:
            return
        def _on_timer(timer):
            if __debug__: logger.debug("SentinelFS: bat dau quet nen dinh ky tren %s", root)
            cls.scan_tree(root)
        cls._bg_timer = lv.timer_create(_on_timer, BACKGROUND_SCAN_PERIOD_MS, None)

    @classmethod
    def stop_background_scan(cls):
        if cls._bg_timer is not None:
            cls._bg_timer.delete()
            cls._bg_timer = None

    @classmethod
    def is_background_scan_active(cls):
        return cls._bg_timer is not None
