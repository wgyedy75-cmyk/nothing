"""
BLESecurityManager - wrapper cho pairing/bonding/MITM protection cua module
`bluetooth` chuan MicroPython tren ESP32 (NimBLE).

TAI SAO FILE NAY TON TAI:
MicroPythonOS hien tai (tinh den luc viet file nay) chi dung bluetooth.BLE()
o muc co ban (vd trong status bar: bluetooth.BLE().active() de biet BLE da
bat hay chua) — KHONG CO wrapper nao cho pairing/bonding/MITM protection,
nen bat ky ket noi BLE nao hien tai deu KHONG duoc xac thuc/ma hoa ngoai
muc mac dinh cua stack.

NGUON API: tai lieu chinh thuc MicroPython (docs.micropython.org/library/
bluetooth.html) + 3 vi du doc lap (micropython/micropython examples,
micropython-lib aioble issue #800, MicroPythonBLEHID). File nay dung
THANG module `bluetooth` (khong qua aioble) de nhat quan voi cach OS nay
da dung BLE o cac noi khac (status bar). Docs chinh thuc MicroPython GHI
RO: "For most applications, we recommend using the higher-level aioble
library" — nhung aioble KHONG co san trong repo nay (khong thay trong
.gitmodules/manifest), nen dung bluetooth module thuan la lua chon nhat
quan hon la them 1 dependency moi chi cho 1 tinh nang.

CHUA TEST TREN BOARD THAT. Code duoc viet dung theo API da xac nhan tu
nhieu nguon doc lap (xem cac hang so IRQ/passkey action ben duoi, deu khop
nhau giua docs chinh thuc va 3 vi du thuc te khac nhau), nhung hanh vi thuc
te cua pairing/passkey phu thuoc ca vao thiet bi phia kia (dien thoai, PC)
va cau hinh NimBLE o tang ESP-IDF (CONFIG_BT_NIMBLE_SM_LEGACY, v.v. — nam
trong submodule lvgl_micropython, khong co trong zip goc) nen co the can
dieu chinh thuc te.

SECRET STORE: vi du chinh thuc cua MicroPython luu secret (bonding keys)
vao 1 file JSON tren filesystem. File nay lam giong vay, dung
"/ble_secrets.json" o thu muc goc filesystem noi bo — CAN LUU Y: day la
du lieu NHAY CAM (bonding key cho phep thiet bi da ghep doi ket noi lai
ma khong can passkey) — khong du dieu kien de minh gia dinh muc do bao
mat filesystem (co flash encryption hay khong — xem SECURITY_SETUP.md)
nen neu flash encryption CHUA duoc bat (truong hop mac dinh hien tai cua
repo nay, xem AUDIT_DRIVER_ESP32S3.md), file secret nay nam o dang
KHONG MA HOA tren flash.
"""

import json
import logging

logger = logging.getLogger(__name__)

try:
    import bluetooth
except ImportError:
    bluetooth = None

from micropython import const

# ---- IRQ event codes (xac nhan tu docs.micropython.org/library/bluetooth.html
# va 3 nguon doc lap khac, xem docstring dau file) ----
_IRQ_CENTRAL_CONNECT = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_IRQ_CONNECTION_UPDATE = const(27)
_IRQ_ENCRYPTION_UPDATE = const(28)
_IRQ_GET_SECRET = const(29)
_IRQ_SET_SECRET = const(30)
_IRQ_PASSKEY_ACTION = const(31)

# ---- IO capability (quyet dinh luong pairing: hien passkey, nhap passkey,
# so sanh so, hay khong co UI gi ca) ----
IO_CAPABILITY_DISPLAY_ONLY = const(0)
IO_CAPABILITY_DISPLAY_YESNO = const(1)
IO_CAPABILITY_KEYBOARD_ONLY = const(2)
IO_CAPABILITY_NO_INPUT_OUTPUT = const(3)
IO_CAPABILITY_KEYBOARD_DISPLAY = const(4)

# ---- Passkey action (data[1] cua _IRQ_PASSKEY_ACTION) ----
_PASSKEY_ACTION_NONE = const(0)
_PASSKEY_ACTION_NUMCMP = const(1)  # so sanh so hien tren 2 thiet bi, nguoi dung xac nhan Co/Khong
_PASSKEY_ACTION_INPUT = const(2)   # thiet bi nay phai NHAP passkey (hien o thiet bi kia)
_PASSKEY_ACTION_DISP = const(3)    # thiet bi nay phai HIEN passkey (nguoi dung nhap o thiet bi kia)

_SECRETS_FILE = "/ble_secrets.json"


class BLESecurityManager:
    """
    Bat pairing/bonding/MITM protection cho bluetooth.BLE(), voi secret store
    luu tren filesystem de bonding ton tai qua cac lan khoi dong lai.

    Cach dung co ban (trong app can BLE bao mat):
        from mpos.ble_security import BLESecurityManager
        ble = bluetooth.BLE()
        sec = BLESecurityManager(ble, io_capability=BLESecurityManager.IO_CAPABILITY_NO_INPUT_OUTPUT)
        sec.activate()
        # ... gap_advertise / gap_connect nhu binh thuong ...

    Neu board co man hinh + nut bam (hau het board trong OS nay), dung
    IO_CAPABILITY_DISPLAY_YESNO va override on_numeric_comparison() de hien
    so len man hinh that (hien tai chi print() ra console — xem TODO).
    """

    IO_CAPABILITY_DISPLAY_ONLY = IO_CAPABILITY_DISPLAY_ONLY
    IO_CAPABILITY_DISPLAY_YESNO = IO_CAPABILITY_DISPLAY_YESNO
    IO_CAPABILITY_KEYBOARD_ONLY = IO_CAPABILITY_KEYBOARD_ONLY
    IO_CAPABILITY_NO_INPUT_OUTPUT = IO_CAPABILITY_NO_INPUT_OUTPUT
    IO_CAPABILITY_KEYBOARD_DISPLAY = IO_CAPABILITY_KEYBOARD_DISPLAY

    def __init__(self, ble, io_capability=IO_CAPABILITY_NO_INPUT_OUTPUT,
                 bond=True, mitm=True, le_secure=True,
                 secrets_file=_SECRETS_FILE):
        if bluetooth is None:
            raise RuntimeError("module 'bluetooth' khong kha dung")
        self._ble = ble
        self._io_capability = io_capability
        self._bond = bond
        self._mitm = mitm
        self._le_secure = le_secure
        self._secrets_file = secrets_file
        self._secrets = {}
        self._user_irq = None  # IRQ handler cua app, duoc goi sau khi xu ly xong su kien bao mat
        self._load_secrets()

    def activate(self):
        """Bat BLE radio voi cau hinh bao mat da chon. Goi 1 lan luc khoi tao."""
        self._ble.irq(self._irq)
        self._ble.active(True)
        self._ble.config(bond=self._bond, mitm=self._mitm,
                          le_secure=self._le_secure, io=self._io_capability)
        if __debug__:
            logger.debug("BLESecurityManager.activate: bond=%s mitm=%s le_secure=%s io=%d",
                         self._bond, self._mitm, self._le_secure, self._io_capability)

    def set_user_irq(self, handler):
        """
        Dang ky them 1 IRQ handler cua app (vd xu ly _IRQ_GATTS_WRITE...).
        BLESecurityManager se goi handler nay SAU KHI tu xu ly xong cac su
        kien bao mat (encryption/secret/passkey), de app khong can tu lo
        phan bao mat nua.
        """
        self._user_irq = handler

    # ------------------------------------------------------------------ #
    # Diem co the override o subclass neu board co UI thuc su (man hinh +
    # nut) de hoi nguoi dung thay vi chi print() ra console.
    # ------------------------------------------------------------------ #
    def on_display_passkey(self, conn_handle, passkey):
        """Goi khi thiet bi NAY can HIEN passkey de nguoi dung nhap o thiet bi kia.
        Mac dinh chi print() — override de hien len man hinh LVGL that."""
        print("[BLESecurityManager] Hien passkey tren man hinh: %06d" % passkey)

    def on_numeric_comparison(self, conn_handle, passkey):
        """Goi khi can nguoi dung xac nhan 2 thiet bi hien cung 1 so.
        Mac dinh LUON TRA VE False (tu choi) de an toan — board khong co UI
        that KHONG NEN tu dong accept, vi do chinh la lo hong MITM. Override
        o subclass neu co nut bam/man hinh that de hoi nguoi dung."""
        print("[BLESecurityManager] Yeu cau xac nhan so: %06d — mac dinh TU CHOI vi chua co UI that" % passkey)
        return False

    def on_request_passkey_input(self, conn_handle):
        """Goi khi thiet bi NAY can NGUOI DUNG NHAP passkey (hien o thiet bi kia).
        Mac dinh tra ve None (huy pairing) — override de doc tu ban phim/input that."""
        print("[BLESecurityManager] Can nhap passkey nhung chua co UI that — huy pairing")
        return None

    # ------------------------------------------------------------------ #
    def _irq(self, event, data):
        if event == _IRQ_ENCRYPTION_UPDATE:
            conn_handle, encrypted, authenticated, bonded, key_size = data
            if __debug__:
                logger.debug("BLE encryption update: conn=%d encrypted=%s authenticated=%s bonded=%s key_size=%d",
                             conn_handle, encrypted, authenticated, bonded, key_size)

        elif event == _IRQ_GET_SECRET:
            sec_type, index, key = data
            return self._get_secret(sec_type, index, key)

        elif event == _IRQ_SET_SECRET:
            sec_type, key, value = data
            return self._set_secret(sec_type, key, value)

        elif event == _IRQ_PASSKEY_ACTION:
            conn_handle, action, passkey = data
            if action == _PASSKEY_ACTION_NUMCMP:
                accept = self.on_numeric_comparison(conn_handle, passkey)
                self._ble.gap_passkey(conn_handle, action, bool(accept))
            elif action == _PASSKEY_ACTION_DISP:
                self.on_display_passkey(conn_handle, passkey)
                self._ble.gap_passkey(conn_handle, action, passkey)
            elif action == _PASSKEY_ACTION_INPUT:
                entered = self.on_request_passkey_input(conn_handle)
                if entered is not None:
                    self._ble.gap_passkey(conn_handle, action, int(entered))
            else:
                logger.error("BLESecurityManager: passkey action khong xac dinh: %s", action)

        # Chuyen tiep moi su kien (ke ca cac su kien bao mat o tren) cho IRQ
        # handler cua app, de app van xu ly duoc _IRQ_CENTRAL_CONNECT,
        # _IRQ_GATTS_WRITE, v.v. nhu binh thuong.
        if self._user_irq is not None:
            return self._user_irq(event, data)

    # ------------------------------------------------------------------ #
    # Secret store — luu bonding key tren filesystem de ket noi lai khong
    # can passkey lan nua. Dinh dang/cach luu giong vi du chinh thuc cua
    # MicroPython (examples/bluetooth/ble_bonding_peripheral.py).
    # ------------------------------------------------------------------ #
    def _load_secrets(self):
        try:
            with open(self._secrets_file, "r") as f:
                entries = json.load(f)
                for sec_type, key, value in entries:
                    self._secrets[(sec_type, bytes.fromhex(key))] = bytes.fromhex(value)
        except Exception:
            # File chua ton tai (lan dau chay) hoac bi loi — bat dau tu secret store rong.
            if __debug__:
                logger.debug("BLESecurityManager: khong doc duoc %s, bat dau voi secret store rong",
                             self._secrets_file)
            self._secrets = {}

    def _save_secrets(self):
        try:
            entries = [
                (sec_type, key.hex(), value.hex())
                for (sec_type, key), value in self._secrets.items()
            ]
            with open(self._secrets_file, "w") as f:
                json.dump(entries, f)
        except Exception as e:
            logger.error("BLESecurityManager: loi luu %s: %s", self._secrets_file, e)

    def _get_secret(self, sec_type, index, key):
        if key is None:
            # Tra ve key thu `index` cua sec_type nay (dung khi thiet bi kia
            # khoi dong qua trinh encryption va phia ta can liet ke cac
            # secret da co cho sec_type do).
            i = 0
            for (t, k), v in self._secrets.items():
                if t == sec_type:
                    if i == index:
                        return k
                    i += 1
            return None
        else:
            return self._secrets.get((sec_type, bytes(key)), None)

    def _set_secret(self, sec_type, key, value):
        if value is None:
            self._secrets.pop((sec_type, bytes(key)), None)
            self._save_secrets()
            return True
        self._secrets[(sec_type, bytes(key))] = bytes(value)
        self._save_secrets()
        return True
