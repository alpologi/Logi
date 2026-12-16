#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Logi — Windows 10/11 Taşınabilir Optimizasyon, Performans ve Sürücü Kontrol Paneli (by Alpologi)
Backend: Python 3.10+, pywebview (frameless), winreg, subprocess, ctypes, pystray, Pillow

PyInstaller Paketleme Komutu:
    pyinstaller --onefile --noconsole --uac-admin --icon="icon.ico" --add-data "index.html;." --add-data "DDU;DDU" --name "Logi" main.py
"""

from __future__ import annotations

import ctypes
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import winreg
else:
    winreg = None  # type: ignore


def _unblock_bundled_assemblies() -> None:
    """İnternetten indirilen ZIP açıldığında Windows'un DLL'lere eklediği Zone.Identifier
    (Mark of the Web) engelini .NET/pythonnet yüklenmeden önce otomatik temizler."""
    if not IS_WINDOWS or not getattr(sys, "frozen", False):
        return
    try:
        delete_file = ctypes.windll.kernel32.DeleteFileW
        delete_file.argtypes = [ctypes.c_wchar_p]
        delete_file.restype = ctypes.c_int
        roots = set()
        if hasattr(sys, "_MEIPASS"):
            roots.add(Path(getattr(sys, "_MEIPASS")))
        exe_dir = Path(sys.executable).resolve().parent
        roots.add(exe_dir)
        internal_dir = exe_dir / "_internal"
        if internal_dir.is_dir():
            roots.add(internal_dir)
        for root in roots:
            if not root.is_dir():
                continue
            for pattern in ("*.dll", "*.pyd", "*.exe"):
                for file_path in root.rglob(pattern):
                    try:
                        delete_file(f"{file_path}:Zone.Identifier")
                    except Exception:
                        pass
    except Exception:
        pass


_unblock_bundled_assemblies()

try:
    import webview
except ImportError as exc:
    raise SystemExit("pywebview kurulu değil. Kurulum: pip install pywebview") from exc

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    pystray = None  # type: ignore
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    HAS_TRAY = False


APP_NAME = "Logi"
APP_VERSION = "1.1.0"
CREATOR_X_URL = "https://x.com/ceddstark"
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
ULTIMATE_POWER_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
BALANCED_POWER_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"


# =============================================================================
# 1. KAYNAK YOLU ÇÖZÜMLEME (PyInstaller _MEIPASS & Geliştirme Ortamı)
# =============================================================================

def get_base_dir() -> Path:
    """PyInstaller --onefile (_MEIPASS) veya yerel betik dizinini döndürür."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent


def get_exe_dir() -> Path:
    """Kullanıcının çalıştırdığı kalıcı .exe veya .py klasörünü döndürür (profiller için)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_path(*parts: str) -> Path:
    return get_base_dir().joinpath(*parts)


def find_ddu_exe() -> Path:
    """Önce EXE yanındaki DDU klasörüne, yoksa PyInstaller içine gömülü DDU'ya bakar."""
    external = get_exe_dir().joinpath("DDU", "Display Driver Uninstaller.exe")
    if external.exists():
        return external
    return resource_path("DDU", "Display Driver Uninstaller.exe")


# =============================================================================
# 2. OTOMATİK UAC YÖNETİCİ İZNİ KONTROLÜ
# =============================================================================

def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def ensure_uac_elevation() -> None:
    """Yönetici izni yoksa UAC penceresiyle kendisini yükselterek yeniden başlatır."""
    if not IS_WINDOWS or is_admin():
        return
    if "--no-uac" in sys.argv:
        return
    try:
        if getattr(sys, "frozen", False):
            executable = sys.executable
            params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        else:
            executable = sys.executable
            script = str(Path(__file__).resolve())
            args = [script, *sys.argv[1:]]
            params = " ".join(f'"{arg}"' for arg in args)

        ret = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            executable,
            params,
            str(get_exe_dir()),
            1,
        )
        if int(ret) > 32:
            sys.exit(0)
    except Exception:
        # Kullanıcı UAC iptal ederse veya hata olursa uygulama salt-okunur uyarı ile açılabilir
        pass


# =============================================================================
# 3. GÜVENLİ SUBPROCESS VE REGISTRY YARDIMCILARI
# =============================================================================

def run_cmd(args: List[str], timeout: int = 20) -> Tuple[int, str, str]:
    """Komut satırı aracını pencere açmadan (CREATE_NO_WINDOW) güvenli şekilde çalıştırır."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", f"Komut bulunamadı: {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Komut zaman aşımına uğradı ({timeout}s)"
    except Exception as exc:
        return 1, "", str(exc)


def run_gpupdate_async() -> None:
    """Policy ve servis güncellemeleri sonrası arka planda sessizce gpupdate /force çalıştırır."""
    if not IS_WINDOWS:
        return

    def _worker() -> None:
        try:
            subprocess.Popen(
                ["gpupdate", "/force"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


def reg_read(root: int, subkey: str, value_name: str) -> Tuple[bool, Any]:
    """Kayıt defteri değerini güvenli şekilde okur."""
    if not IS_WINDOWS or winreg is None:
        return False, None
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return True, val
    except FileNotFoundError:
        return False, None
    except OSError:
        return False, None


def reg_write(root: int, subkey: str, value_name: str, value: Any, reg_type: int) -> None:
    """Kayıt defteri anahtarını oluşturur ve değeri yazar."""
    if not IS_WINDOWS or winreg is None:
        raise RuntimeError("Bu işlem yalnızca Windows sistemlerinde çalışır.")
    with winreg.CreateKeyEx(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, value_name, 0, reg_type, value)


def reg_delete_value(root: int, subkey: str, value_name: str) -> None:
    """Kayıt defteri değerini (varsa) güvenli şekilde siler."""
    if not IS_WINDOWS or winreg is None:
        raise RuntimeError("Bu işlem yalnızca Windows sistemlerinde çalışır.")
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, value_name)
    except FileNotFoundError:
        pass


def reg_key_exists(root: int, subkey: str) -> bool:
    if not IS_WINDOWS or winreg is None:
        return False
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ):
            return True
    except OSError:
        return False


def reg_delete_tree(root: int, subkey: str) -> None:
    """Bir kayıt defteri anahtarını alt anahtarlarıyla birlikte güvenli şekilde siler."""
    if not IS_WINDOWS or winreg is None:
        return
    try:
        with winreg.OpenKey(root, subkey, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
            while True:
                try:
                    child = winreg.EnumKey(key, 0)
                    reg_delete_tree(root, f"{subkey}\\{child}")
                except OSError:
                    break
        winreg.DeleteKey(root, subkey)
    except FileNotFoundError:
        pass


# =============================================================================
# 4. MODÜL TANIMLARI (WHITELIST & ÇİFT YÖNLÜ KONTROL)
# =============================================================================

HKLM = winreg.HKEY_LOCAL_MACHINE if IS_WINDOWS and winreg else 0
HKCU = winreg.HKEY_CURRENT_USER if IS_WINDOWS and winreg else 0
REG_DWORD = winreg.REG_DWORD if IS_WINDOWS and winreg else 4
REG_SZ = winreg.REG_SZ if IS_WINDOWS and winreg else 1

# Modül 1: Group Policy Registry Karşılıkları
POLICY_SPECS: Dict[str, Dict[str, Any]] = {
    "qos_limit": {
        "title": "QoS Bant Genişliği Kısıtlamasını Kaldır",
        "desc": "Windows'un ayrılabilir %20 ağ bant genişliği rezervasyonunu sıfırlar.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Psched",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\Psched", "NonBestEffortLimit", 0, REG_DWORD),
        ],
    },
    "uwp_background": {
        "title": "Arka Plan UWP Uygulamalarını Engelle",
        "desc": "Microsoft Store uygulamalarının arka planda gizlice CPU ve RAM tüketmesini durdurur.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsRunInBackground", 2, REG_DWORD),
        ],
    },
    "telemetry": {
        "title": "Telemetri ve Tanılama Verisini Kapat",
        "desc": "Windows tanılama ve kullanım verisi gönderimini ilke düzeyinde kapatır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry", 0, REG_DWORD),
        ],
    },
    "wu_manual": {
        "title": "Windows Update Otomatik İndirmeyi Durdur",
        "desc": "Güncellemeleri manuel indirme ve yükleme onayına (AUOptions = 2) alır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "NoAutoUpdate", 0, REG_DWORD),
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "AUOptions", 2, REG_DWORD),
        ],
    },
    "wu_drivers": {
        "title": "Windows Update Sürücü Kurulumunu Engelle",
        "desc": "Windows Update'in ekran kartı ve yonga seti sürücülerini üzerine yazmasını önler.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate", "ExcludeWUDriversInQualityUpdate", 1, REG_DWORD),
        ],
    },
    "wer_policy": {
        "title": "Windows Hata Raporlamayı (WER) Kapat",
        "desc": "Uygulama çökme sonrası otomatik hata raporu toplama ve gönderimini kapatır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Error Reporting",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\Windows Error Reporting", "Disabled", 1, REG_DWORD),
        ],
    },
    "activity_history": {
        "title": "Etkinlik Geçmişi ve Zaman Çizelgesi İzlemeyi Kapat",
        "desc": "Windows etkinlik akışı ve kullanım geçmişinin Microsoft hesabıyla eşitlenmesini kapatır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\System",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\System", "EnableActivityFeed", 0, REG_DWORD),
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\System", "PublishUserActivities", 0, REG_DWORD),
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\System", "UploadUserActivities", 0, REG_DWORD),
        ],
    },
    "consumer_content": {
        "title": "Önerilen Uygulama ve Otomatik Reklam Kurulumunu Engelle",
        "desc": "Windows'un arka planda sponsorlu veya tanıtım amaçlı uygulama kurmasını engeller.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "DisableWindowsConsumerFeatures", 1, REG_DWORD),
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "DisableSoftLanding", 1, REG_DWORD),
        ],
    },
    "delivery_opt": {
        "title": "P2P Güncelleme Paylaşımını (Delivery Optimization) Kapat",
        "desc": "Windows güncellemelerinin bilgisayarınızdan diğer cihazlara yüklenmesini durdurur.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", 0, REG_DWORD),
        ],
    },
    "widgets_disable": {
        "title": "Görev Çubuğu Haberler ve Widget Panelini Kapat",
        "desc": "Görev çubuğundaki Widget ve canlı haber akışını arka plan yüküyle birlikte kapatır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Dsh",
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Dsh", "AllowNewsAndInterests", 0, REG_DWORD),
        ],
    },
    "location_tracking": {
        "title": "Sistem Geneli Konum Servisini Kapat",
        "desc": "Windows ve uygulamaların konum verilerine erişimini sistem düzeyinde devre dışı bırakır.",
        "path": r"HKLM\SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors",
        "advanced": True,
        "values": [
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors", "DisableLocation", 1, REG_DWORD),
            (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\LocationAndSensors", "DisableWindowsLocationProvider", 1, REG_DWORD),
        ],
    },
}

# Modül 2: Minimal Servis Optimizasyonu (Xbox ve Bluetooth servislerine DOKUNULMAZ)
SERVICE_SPECS: Dict[str, Dict[str, Any]] = {
    "DiagTrack": {
        "title": "Connected User Experiences and Telemetry",
        "desc": "Arka plan telemetri toplama ve tanılama akışını yönetir.",
        "default_start": "auto",
        "tag": "Önerilen",
        "caution": False,
    },
    "dmwappushservice": {
        "title": "WAP Push Message Routing Service",
        "desc": "Telemetri ve cihaz yönetimi push yönlendirme servisi.",
        "default_start": "demand",
        "tag": "Önerilen",
        "caution": False,
    },
    "SysMain": {
        "title": "Superfetch (SysMain)",
        "desc": "SSD/NVMe sistemlerde gereksiz arka plan disk önbelleklemesini durdurur.",
        "default_start": "auto",
        "tag": "SSD / NVMe",
        "caution": False,
    },
    "WSearch": {
        "title": "Windows Search İndeksleme",
        "desc": "Sürekli dosya indekslemeyi kapatır. Başlat menüsü dosya araması yavaşlayabilir.",
        "default_start": "delayed-auto",
        "tag": "İsteğe Bağlı · Uyarı",
        "caution": True,
    },
    "WerSvc": {
        "title": "Windows Error Reporting Service",
        "desc": "Sistem ve uygulama hata raporlarını arka planda işleyen servis.",
        "default_start": "demand",
        "tag": "Önerilen",
        "caution": False,
    },
    "RemoteRegistry": {
        "title": "Uzaktan Kayıt Defteri",
        "desc": "Ağ üzerinden uzaktan kayıt defteri erişimini kapatır (güvenlik + temizlik).",
        "default_start": "demand",
        "tag": "Önerilen",
        "caution": False,
    },
    "Spooler": {
        "title": "Print Spooler (Yazdırma Biriktiricisi)",
        "desc": "Yazıcı kullanmıyorsanız kapatılabilir. Fiziksel yazıcı / PDF yazdırma için açık bırakın.",
        "default_start": "auto",
        "tag": "Donanım Bağımlı",
        "caution": True,
    },
    "MapsBroker": {
        "title": "Downloaded Maps Manager",
        "desc": "Çevrimdışı Windows Haritalar arka plan erişim ve güncelleme servisi.",
        "default_start": "delayed-auto",
        "tag": "Önerilen",
        "caution": False,
    },
    "RetailDemo": {
        "title": "Retail Demo Service",
        "desc": "Mağaza teşhir cihazları için ayrılmış gereksiz demo servisi.",
        "default_start": "demand",
        "tag": "Önerilen",
        "caution": False,
    },
}

# Modül 3: Performans, Gecikme ve İleri Düzey Sistem Tweaks
TWEAK_IDS = [
    "gamedvr",
    "mouse_accel",
    "mmcss_resp",
    "net_throttling",
    "hibernation",
    "menu_delay",
    "win11_context",
    "bing_search",
    "taskbar_end_task",
    "folder_discovery",
    "store_suggestions",
    "device_companion",
    "wpbt_disable",
    "bitlocker_disable",
]

# İleri düzey ayarlar "Önerilenleri Uygula" butonuna dahil edilmez
ADVANCED_TWEAK_IDS = {
    "device_companion",
    "wpbt_disable",
    "bitlocker_disable",
}

# Modül 4: Zamanlanmış Görevler
TASK_SPECS: Dict[str, Dict[str, str]] = {
    "compat_appraiser": {
        "title": "Microsoft Compatibility Appraiser",
        "path": r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser",
        "desc": "Uyumluluk telemetri taramasını (yüksek disk/CPU sıçraması) devre dışı bırakır.",
    },
    "program_data_updater": {
        "title": "ProgramDataUpdater",
        "path": r"\Microsoft\Windows\Application Experience\ProgramDataUpdater",
        "desc": "Uygulama deneyimi telemetri veri güncelleme görevini kapatır.",
    },
    "ceip_consolidator": {
        "title": "CEIP Consolidator",
        "path": r"\Microsoft\Windows\Customer Experience Improvement Program\Consolidator",
        "desc": "Müşteri Deneyimi Geliştirme Programı veri birleştiricisini durdurur.",
    },
    "ceip_usb": {
        "title": "CEIP UsbCeip",
        "path": r"\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip",
        "desc": "USB cihaz kullanım telemetrisi toplama görevini devre dışı bırakır.",
    },
    "scheduled_defrag": {
        "title": "ScheduledDefrag",
        "path": r"\Microsoft\Windows\Defrag\ScheduledDefrag",
        "desc": "Otomatik arka plan disk birleştirme / TRIM zamanlayıcısını kapatır (manuel kontrol).",
    },
}

# Modül 5: Resmi Sürücü İndirme Bağlantıları (Whitelist)
DRIVER_URLS: Dict[str, Tuple[str, str]] = {
    "amd_chipset": (
        "AMD Chipset Drivers",
        "https://www.amd.com/en/support/download/drivers.html",
    ),
    "amd_gpu": (
        "AMD Radeon GPU Drivers",
        "https://www.amd.com/en/support/download/drivers.html",
    ),
    "nvidia_gpu": (
        "NVIDIA GeForce GPU Drivers",
        "https://www.nvidia.com/en-us/geforce/drivers/",
    ),
}


# =============================================================================
# 5. DONANIM, SİSTEM VE DURUM OKUMA FONKSİYONLARI
# =============================================================================

class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_cpu_name() -> str:
    ok, val = reg_read(HKLM, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
    if ok and isinstance(val, str) and val.strip():
        return re.sub(r"\s+", " ", val.strip())
    return platform.processor() or "Bilinmeyen İşlemci"


def get_gpu_names() -> str:
    if not IS_WINDOWS:
        return "Windows Dışı Ortam"
    # Windows 11 24H2 uyumlu PowerShell CIM sorgusu (WMIC bağımlılığı yok)
    code, out, _ = run_cmd(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join ' / '",
        ],
        timeout=8,
    )
    if code == 0 and out:
        return re.sub(r"\s+", " ", out.strip())
    return "Standart Görüntü Bağdaştırıcısı"


def get_ram_gb() -> float:
    if not IS_WINDOWS:
        return 0.0
    try:
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return round(stat.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        return 0.0


def get_os_info() -> str:
    if not IS_WINDOWS:
        return f"{platform.system()} {platform.release()}"
    _, prod = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "ProductName")
    _, disp = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "DisplayVersion")
    _, build = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "CurrentBuild")
    prod_str = str(prod or "Windows")
    build_int = int(build) if build and str(build).isdigit() else 0
    if build_int >= 22000 and "Windows 10" in prod_str:
        prod_str = prod_str.replace("Windows 10", "Windows 11")
    parts = [prod_str]
    if disp:
        parts.append(str(disp))
    if build:
        parts.append(f"Derleme {build}")
    return " · ".join(parts)


def get_safe_mode_info() -> Dict[str, Any]:
    """Anlık Güvenli Mod durumunu (GetSystemMetrics(67)) ve bcdedit safeboot bayrağını okur."""
    boot_mode = 0
    safeboot_flag = False
    if IS_WINDOWS:
        try:
            boot_mode = int(ctypes.windll.user32.GetSystemMetrics(67))
        except Exception:
            boot_mode = 0
        try:
            code, out, _ = run_cmd(["bcdedit", "/enum", "{current}"], timeout=8)
            if code == 0 and re.search(r"^\s*safeboot\s+", out, re.IGNORECASE | re.MULTILINE):
                safeboot_flag = True
        except Exception:
            pass

    mode_labels = {
        0: "Normal Önyükleme",
        1: "Güvenli Mod (Minimal)",
        2: "Güvenli Mod (Ağ Desteği)",
    }
    return {
        "in_safe_mode": boot_mode != 0,
        "boot_mode": boot_mode,
        "boot_label": mode_labels.get(boot_mode, "Güvenli Mod"),
        "safeboot_flag": safeboot_flag,
    }


def read_policy_state(policy_id: str) -> Dict[str, Any]:
    spec = POLICY_SPECS[policy_id]
    try:
        all_match = True
        for root, subkey, val_name, expected, _ in spec["values"]:
            ok, current = reg_read(root, subkey, val_name)
            if not ok or current != expected:
                all_match = False
                break
        return {"id": policy_id, "optimized": all_match, "error": None}
    except Exception as exc:
        return {"id": policy_id, "optimized": False, "error": str(exc)}


def apply_policy(policy_id: str, enable: bool) -> Dict[str, Any]:
    if policy_id not in POLICY_SPECS:
        return {"ok": False, "message": f"Geçersiz ilke kimliği: {policy_id}"}
    spec = POLICY_SPECS[policy_id]
    try:
        for root, subkey, val_name, target_val, reg_type in spec["values"]:
            if enable:
                reg_write(root, subkey, val_name, target_val, reg_type)
            else:
                reg_delete_value(root, subkey, val_name)
        run_gpupdate_async()
        status_txt = "optimize edildi" if enable else "varsayılan değere döndürüldü"
        return {
            "ok": True,
            "optimized": enable,
            "message": f"{spec['title']} {status_txt}. (gpupdate /force arka planda çalıştırıldı)",
        }
    except PermissionError:
        return {"ok": False, "message": "Yönetici izni gerekiyor. Uygulamayı yönetici olarak çalıştırın."}
    except Exception as exc:
        return {"ok": False, "message": f"Kayıt defteri hatası: {exc}"}


def read_service_state(svc_name: str) -> Dict[str, Any]:
    if svc_name not in SERVICE_SPECS:
        return {"id": svc_name, "exists": False, "optimized": False, "status": "Bulunamadı"}
    subkey = rf"SYSTEM\CurrentControlSet\Services\{svc_name}"
    if not reg_key_exists(HKLM, subkey):
        return {
            "id": svc_name,
            "exists": False,
            "optimized": False,
            "running": False,
            "start_type": "missing",
            "status": "Sistemde Yok",
        }
    ok, start_val = reg_read(HKLM, subkey, "Start")
    is_disabled = ok and start_val == 4
    start_map = {2: "Otomatik", 3: "Elle", 4: "Devre Dışı"}
    start_label = start_map.get(start_val, "Diğer")

    running = False
    code, out, _ = run_cmd(["sc", "query", svc_name], timeout=6)
    if code == 0 and "RUNNING" in out.upper():
        running = True

    return {
        "id": svc_name,
        "exists": True,
        "optimized": is_disabled,
        "running": running,
        "start_type": start_label,
        "status": "Optimize (Devre Dışı)" if is_disabled else f"Varsayılan ({start_label})",
    }


def apply_service(svc_name: str, disable: bool) -> Dict[str, Any]:
    if svc_name not in SERVICE_SPECS:
        return {"ok": False, "message": f"İzin verilmeyen servis: {svc_name}"}
    spec = SERVICE_SPECS[svc_name]
    subkey = rf"SYSTEM\CurrentControlSet\Services\{svc_name}"
    if not reg_key_exists(HKLM, subkey):
        return {"ok": False, "message": f"{svc_name} servisi bu Windows sürümünde bulunamadı."}

    try:
        if disable:
            c1, _, e1 = run_cmd(["sc", "config", svc_name, "start=", "disabled"], timeout=10)
            if c1 != 0:
                return {"ok": False, "message": f"{svc_name} devre dışı bırakılamadı: {e1 or 'Yetki/Koruma hatası'}"}
            # Çalışıyorsa durdur (zaten durmuşsa hata kodu 1062 normaldir)
            run_cmd(["sc", "stop", svc_name], timeout=10)
            run_gpupdate_async()
            return {"ok": True, "optimized": True, "message": f"{svc_name} devre dışı bırakıldı ve durduruldu."}
        else:
            default_mode = spec["default_start"]
            c1, _, e1 = run_cmd(["sc", "config", svc_name, "start=", default_mode], timeout=10)
            if c1 != 0:
                return {"ok": False, "message": f"{svc_name} varsayılana döndürülemedi: {e1 or 'Hata'}"}
            if default_mode in ("auto", "delayed-auto"):
                run_cmd(["sc", "start", svc_name], timeout=10)
            run_gpupdate_async()
            return {"ok": True, "optimized": False, "message": f"{svc_name} varsayılan ({default_mode}) durumuna döndürüldü."}
    except Exception as exc:
        return {"ok": False, "message": f"Servis kontrol hatası ({svc_name}): {exc}"}


def read_tweak_state(tweak_id: str) -> Dict[str, Any]:
    try:
        if tweak_id == "gamedvr":
            ok1, v1 = reg_read(HKCU, r"System\GameConfigStore", "GameDVR_Enabled")
            ok2, v2 = reg_read(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR")
            opt = (ok1 and v1 == 0) and (ok2 and v2 == 0)
        elif tweak_id == "mouse_accel":
            ok, v = reg_read(HKCU, r"Control Panel\Mouse", "MouseSpeed")
            opt = ok and str(v).strip() == "0"
        elif tweak_id == "mmcss_resp":
            ok, v = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "SystemResponsiveness")
            opt = ok and v == 0
        elif tweak_id == "net_throttling":
            ok, v = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "NetworkThrottlingIndex")
            opt = ok and (v == 0xFFFFFFFF or v == -1)
        elif tweak_id == "hibernation":
            ok, v = reg_read(HKLM, r"SYSTEM\CurrentControlSet\Control\Power", "HibernateEnabled")
            opt = ok and v == 0
        elif tweak_id == "menu_delay":
            ok, v = reg_read(HKCU, r"Control Panel\Desktop", "MenuShowDelay")
            opt = ok and str(v).strip() == "0"
        elif tweak_id == "win11_context":
            ok, v = reg_read(HKCU, r"Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32", "")
            opt = ok and v == ""
        elif tweak_id == "bing_search":
            ok, v = reg_read(HKCU, r"SOFTWARE\Policies\Microsoft\Windows\Explorer", "DisableSearchBoxSuggestions")
            opt = ok and v == 1
        elif tweak_id == "taskbar_end_task":
            ok, v = reg_read(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings", "TaskbarEndTask")
            opt = ok and v == 1
        elif tweak_id == "folder_discovery":
            ok, v = reg_read(HKCU, r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\Bags\AllFolders\Shell", "FolderType")
            opt = ok and str(v) == "NotSpecified"
        elif tweak_id == "store_suggestions":
            cdm = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
            ok1, v1 = reg_read(HKCU, cdm, "SystemPaneSuggestionsEnabled")
            ok2, v2 = reg_read(HKCU, cdm, "SubscribedContent-338389Enabled")
            opt = (ok1 and v1 == 0) and (ok2 and v2 == 0)
        elif tweak_id == "device_companion":
            ok, v = reg_read(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Device Metadata", "PreventDeviceMetadataFromNetwork")
            opt = ok and v == 1
        elif tweak_id == "wpbt_disable":
            ok, v = reg_read(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager", "DisableWpbtExecution")
            opt = ok and v == 1
        elif tweak_id == "bitlocker_disable":
            ok, v = reg_read(HKLM, r"SYSTEM\CurrentControlSet\Control\BitLocker", "PreventDeviceEncryption")
            opt = ok and v == 1
        else:
            return {"id": tweak_id, "optimized": False, "error": "Bilinmeyen ayar"}
        return {"id": tweak_id, "optimized": bool(opt), "error": None}
    except Exception as exc:
        return {"id": tweak_id, "optimized": False, "error": str(exc)}


def apply_tweak(tweak_id: str, enable: bool) -> Dict[str, Any]:
    try:
        if tweak_id == "gamedvr":
            if enable:
                reg_write(HKCU, r"System\GameConfigStore", "GameDVR_Enabled", 0, REG_DWORD)
                reg_write(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0, REG_DWORD)
            else:
                reg_write(HKCU, r"System\GameConfigStore", "GameDVR_Enabled", 1, REG_DWORD)
                reg_delete_value(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR")
            run_gpupdate_async()
            return {"ok": True, "optimized": enable, "message": "GameDVR ve arka plan kaydı " + ("kapatıldı (Game Bar açık)." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "mouse_accel":
            mouse_key = r"Control Panel\Mouse"
            if enable:
                reg_write(HKCU, mouse_key, "MouseSpeed", "0", REG_SZ)
                reg_write(HKCU, mouse_key, "MouseThreshold1", "0", REG_SZ)
                reg_write(HKCU, mouse_key, "MouseThreshold2", "0", REG_SZ)
                spi_params = (ctypes.c_int * 3)(0, 0, 0)
            else:
                reg_write(HKCU, mouse_key, "MouseSpeed", "1", REG_SZ)
                reg_write(HKCU, mouse_key, "MouseThreshold1", "6", REG_SZ)
                reg_write(HKCU, mouse_key, "MouseThreshold2", "10", REG_SZ)
                spi_params = (ctypes.c_int * 3)(6, 10, 1)
            # Oturumu kapatmaya gerek kalmadan SPI_SETMOUSE (0x0004) ile canlı uygula
            if IS_WINDOWS:
                try:
                    ctypes.windll.user32.SystemParametersInfoW(0x0004, 0, spi_params, 0x03)
                except Exception:
                    pass
            return {
                "ok": True,
                "optimized": enable,
                "message": "Windows fare ivmesi (Enhance Pointer Precision) "
                + ("kapatıldı — saf 1:1 girdi anında etkin." if enable else "Windows varsayılanına (açık) döndürüldü."),
            }

        elif tweak_id == "mmcss_resp":
            path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
            reg_write(HKLM, path, "SystemResponsiveness", 0 if enable else 20, REG_DWORD)
            return {"ok": True, "optimized": enable, "message": "MMCSS SystemResponsiveness = " + ("0 (Optimize)" if enable else "20 (Varsayılan)")}

        elif tweak_id == "net_throttling":
            path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
            reg_write(HKLM, path, "NetworkThrottlingIndex", 0xFFFFFFFF if enable else 10, REG_DWORD)
            return {"ok": True, "optimized": enable, "message": "Ağ kısıtlaması (NetworkThrottlingIndex) " + ("kaldırıldı (0xFFFFFFFF)." if enable else "varsayılana (10) döndürüldü.")}

        elif tweak_id == "hibernation":
            arg = "off" if enable else "on"
            code, _, err = run_cmd(["powercfg", "-h", arg], timeout=12)
            if code != 0:
                return {"ok": False, "message": f"Hibernation ayarı başarısız: {err or 'Yetki hatası'}"}
            return {"ok": True, "optimized": enable, "message": "Hazırda Bekletme (Hibernation) " + ("kapatıldı (hiberfil.sys temizlendi)." if enable else "yeniden açıldı.")}

        elif tweak_id == "menu_delay":
            reg_write(HKCU, r"Control Panel\Desktop", "MenuShowDelay", "0" if enable else "400", REG_SZ)
            return {"ok": True, "optimized": enable, "message": "Menü açılış gecikmesi " + ("0 ms olarak sıfırlandı." if enable else "400 ms varsayılana döndürüldü.")}

        elif tweak_id == "win11_context":
            clsid_base = r"Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}"
            clsid_inproc = clsid_base + r"\InprocServer32"
            if enable:
                reg_write(HKCU, clsid_inproc, "", "", REG_SZ)
                return {"ok": True, "optimized": True, "message": "Windows 11 klasik sağ tık menüsü etkinleştirildi (Explorer yeniden başlatıldığında görünür)."}
            else:
                reg_delete_tree(HKCU, clsid_base)
                return {"ok": True, "optimized": False, "message": "Windows 11 modern sağ tık menüsüne geri dönüldü."}

        elif tweak_id == "bing_search":
            path = r"SOFTWARE\Policies\Microsoft\Windows\Explorer"
            if enable:
                reg_write(HKCU, path, "DisableSearchBoxSuggestions", 1, REG_DWORD)
            else:
                reg_delete_value(HKCU, path, "DisableSearchBoxSuggestions")
            run_gpupdate_async()
            return {"ok": True, "optimized": enable, "message": "Başlat Menüsü Web/Bing araması " + ("kapatıldı." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "taskbar_end_task":
            path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced\TaskbarDeveloperSettings"
            if enable:
                reg_write(HKCU, path, "TaskbarEndTask", 1, REG_DWORD)
            else:
                reg_write(HKCU, path, "TaskbarEndTask", 0, REG_DWORD)
            return {"ok": True, "optimized": enable, "message": "Görev çubuğu sağ tıkla hızlı görev sonlandırma " + ("etkinleştirildi." if enable else "kapatıldı.")}

        elif tweak_id == "folder_discovery":
            path = r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\Bags\AllFolders\Shell"
            if enable:
                reg_write(HKCU, path, "FolderType", "NotSpecified", REG_SZ)
            else:
                reg_delete_value(HKCU, path, "FolderType")
            return {"ok": True, "optimized": enable, "message": "Otomatik klasör tipi taraması " + ("kapatıldı." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "store_suggestions":
            cdm = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
            keys = (
                "SystemPaneSuggestionsEnabled",
                "SubscribedContent-338389Enabled",
                "SubscribedContent-338393Enabled",
                "SubscribedContent-353694Enabled",
                "SubscribedContent-353696Enabled",
            )
            val = 0 if enable else 1
            for k in keys:
                reg_write(HKCU, cdm, k, val, REG_DWORD)
            return {"ok": True, "optimized": enable, "message": "Başlat ve Ayarlar tanıtım önerileri " + ("kapatıldı." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "device_companion":
            path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Device Metadata"
            if enable:
                reg_write(HKLM, path, "PreventDeviceMetadataFromNetwork", 1, REG_DWORD)
            else:
                reg_delete_value(HKLM, path, "PreventDeviceMetadataFromNetwork")
            return {"ok": True, "optimized": enable, "message": "Otomatik donanım eşlikçi uygulama indirmesi " + ("engellendi." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "wpbt_disable":
            path = r"SYSTEM\CurrentControlSet\Control\Session Manager"
            if enable:
                reg_write(HKLM, path, "DisableWpbtExecution", 1, REG_DWORD)
            else:
                reg_delete_value(HKLM, path, "DisableWpbtExecution")
            return {"ok": True, "optimized": enable, "message": "Anakart WPBT otomatik yazılım enjeksiyonu " + ("engellendi (yeniden başlatmada geçerli)." if enable else "varsayılana döndürüldü.")}

        elif tweak_id == "bitlocker_disable":
            path = r"SYSTEM\CurrentControlSet\Control\BitLocker"
            if enable:
                reg_write(HKLM, path, "PreventDeviceEncryption", 1, REG_DWORD)
            else:
                reg_delete_value(HKLM, path, "PreventDeviceEncryption")
            return {"ok": True, "optimized": enable, "message": "Otomatik BitLocker cihaz şifrelemesi " + ("engellendi." if enable else "varsayılana döndürüldü.")}

        return {"ok": False, "message": f"Bilinmeyen ayar: {tweak_id}"}
    except PermissionError:
        return {"ok": False, "message": "Bu değişiklik için Yönetici izni gerekiyor."}
    except Exception as exc:
        return {"ok": False, "message": f"Ayar uygulama hatası: {exc}"}


def read_power_plan_state() -> Dict[str, Any]:
    """Aktif güç planını ve Ultimate Performance durumunu okur."""
    if not IS_WINDOWS:
        return {"active_guid": "", "active_name": "Bilinmiyor", "ultimate_active": False}
    code, out, _ = run_cmd(["powercfg", "/getactivescheme"], timeout=8)
    if code != 0 or not out:
        return {"active_guid": "", "active_name": "Okunamadı", "ultimate_active": False}

    guid_match = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", out)
    name_match = re.search(r"\(([^)]+)\)", out)
    guid = guid_match.group(1).lower() if guid_match else ""
    name = name_match.group(1).strip() if name_match else "Özel Güç Planı"
    is_ult = (
        guid == ULTIMATE_POWER_GUID
        or "ultimate" in name.lower()
        or "nihai" in name.lower()
    )
    return {"active_guid": guid, "active_name": name, "ultimate_active": is_ult}


def apply_power_plan(enable_ultimate: bool) -> Dict[str, Any]:
    if not IS_WINDOWS:
        return {"ok": False, "message": "Yalnızca Windows üzerinde çalışır."}
    try:
        if not enable_ultimate:
            code, _, err = run_cmd(["powercfg", "/setactive", BALANCED_POWER_GUID], timeout=10)
            if code != 0:
                return {"ok": False, "message": f"Dengeli güç planı aktifleştirilemedi: {err}"}
            return {"ok": True, "ultimate_active": False, "message": "Dengeli (Balanced) güç planına geri dönüldü."}

        # Zaten Ultimate / Nihai Performans şeması mevcut mu kontrol et (çift kopya oluşturmamak için)
        code_l, list_out, _ = run_cmd(["powercfg", "/list"], timeout=10)
        target_guid: Optional[str] = None
        if code_l == 0 and list_out:
            for line in list_out.splitlines():
                if "ultimate" in line.lower() or "nihai" in line.lower() or ULTIMATE_POWER_GUID in line.lower():
                    m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", line)
                    if m:
                        target_guid = m.group(1).lower()
                        break

        if not target_guid:
            code_d, dup_out, dup_err = run_cmd(["powercfg", "-duplicatescheme", ULTIMATE_POWER_GUID], timeout=10)
            if code_d != 0:
                return {"ok": False, "message": f"Ultimate Performance şeması oluşturulamadı: {dup_err or dup_out}"}
            m = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", dup_out)
            target_guid = m.group(1).lower() if m else ULTIMATE_POWER_GUID

        code_a, _, err_a = run_cmd(["powercfg", "/setactive", target_guid], timeout=10)
        if code_a != 0:
            return {"ok": False, "message": f"Ultimate Performance aktifleştirilemedi: {err_a}"}
        return {"ok": True, "ultimate_active": True, "message": "Ultimate Performance güç planı aktif edildi."}
    except Exception as exc:
        return {"ok": False, "message": f"Güç planı hatası: {exc}"}


def read_all_tasks_state() -> Dict[str, Dict[str, Any]]:
    """Tüm zamanlanmış görevlerin durumunu tek PowerShell çağrısıyla (dil bağımsız) okur."""
    results: Dict[str, Dict[str, Any]] = {}
    if not IS_WINDOWS:
        for tid in TASK_SPECS:
            results[tid] = {"id": tid, "exists": False, "optimized": False, "status": "Bilinmiyor"}
        return results

    # PowerShell Get-ScheduledTask dil bağımsız State enum döndürür (Disabled / Ready / Running)
    ps_items = []
    for tid, spec in TASK_SPECS.items():
        full_path = spec["path"]
        idx = full_path.rfind("\\")
        t_path = full_path[: idx + 1]
        t_name = full_path[idx + 1 :]
        ps_items.append(
            f"$t = Get-ScheduledTask -TaskPath '{t_path}' -TaskName '{t_name}' -ErrorAction SilentlyContinue; "
            f"$r['{tid}'] = if ($null -eq $t) {{ 'MISSING' }} else {{ $t.State.ToString() }}"
        )
    ps_script = "$r = @{}; " + "; ".join(ps_items) + "; $r | ConvertTo-Json -Compress"
    code, out, _ = run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script], timeout=12)

    parsed: Dict[str, str] = {}
    if code == 0 and out:
        try:
            parsed = json.loads(out)
        except Exception:
            parsed = {}

    for tid, spec in TASK_SPECS.items():
        state_str = str(parsed.get(tid, "")).strip()
        if not state_str:
            # Fallback: schtasks /Query
            c2, o2, _ = run_cmd(["schtasks", "/Query", "/TN", spec["path"], "/FO", "LIST"], timeout=6)
            if c2 != 0:
                state_str = "MISSING"
            elif "disabled" in o2.lower() or "devre d" in o2.lower():
                state_str = "Disabled"
            else:
                state_str = "Ready"

        if state_str == "MISSING":
            results[tid] = {"id": tid, "exists": False, "optimized": False, "status": "Sistemde Yok"}
        else:
            is_dis = state_str.lower() == "disabled"
            results[tid] = {
                "id": tid,
                "exists": True,
                "optimized": is_dis,
                "status": "Devre Dışı (Optimize)" if is_dis else "Aktif (Varsayılan)",
            }
    return results


def apply_task(task_id: str, disable: bool) -> Dict[str, Any]:
    if task_id not in TASK_SPECS:
        return {"ok": False, "message": f"Geçersiz görev kimliği: {task_id}"}
    spec = TASK_SPECS[task_id]
    flag = "/DISABLE" if disable else "/ENABLE"
    code, out, err = run_cmd(["schtasks", "/Change", "/TN", spec["path"], flag], timeout=12)
    if code != 0:
        msg = err or out or "Görev sistemde bulunamadı veya yetki reddedildi."
        return {"ok": False, "message": f"{spec['title']} güncellenemedi: {msg}"}
    return {
        "ok": True,
        "optimized": disable,
        "message": f"{spec['title']} " + ("devre dışı bırakıldı." if disable else "yeniden etkinleştirildi."),
    }


def format_byte_size(num_bytes: int) -> str:
    """Bayt cinsinden boyutu okunabilir MB / GB formatına çevirir."""
    mb = num_bytes / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.1f} MB"


def clean_temp_and_shader_cache(include_shader_cache: bool = False) -> Dict[str, Any]:
    """Kullanıcı Temp, Sistem Temp, Prefetch ve isteğe bağlı DirectX Shader Cache dizinlerini güvenli şekilde temizler."""
    raw_dirs: List[Optional[str]] = [
        os.environ.get("TEMP"),
        r"C:\Windows\Temp",
        r"C:\Windows\Prefetch",
    ]
    if include_shader_cache and os.environ.get("LOCALAPPDATA"):
        raw_dirs.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "D3DSCache"))
    # Tekrar eden yolları eler
    target_dirs: List[Path] = []
    seen: set[str] = set()
    for d in raw_dirs:
        if not d:
            continue
        p = Path(d)
        key = str(p).lower()
        if key not in seen and p.exists() and p.is_dir():
            seen.add(key)
            target_dirs.append(p)

    freed_bytes = 0
    deleted_files = 0
    skipped_files = 0

    for root_dir in target_dirs:
        try:
            entries = list(root_dir.iterdir())
        except (PermissionError, OSError):
            skipped_files += 1
            continue

        for entry in entries:
            try:
                if entry.is_symlink() or entry.is_file():
                    try:
                        fsize = entry.stat().st_size
                    except OSError:
                        fsize = 0
                    entry.unlink()
                    freed_bytes += fsize
                    deleted_files += 1
                elif entry.is_dir():
                    # Alt dizini dosya bazlı temizle ki kilitli tek bir dosya tüm klasörü durdurmasın
                    for dirpath, dirnames, filenames in os.walk(entry, topdown=False):
                        for fname in filenames:
                            fpath = os.path.join(dirpath, fname)
                            try:
                                try:
                                    fsize = os.path.getsize(fpath)
                                except OSError:
                                    fsize = 0
                                os.unlink(fpath)
                                freed_bytes += fsize
                                deleted_files += 1
                            except (PermissionError, OSError):
                                skipped_files += 1
                        for dname in dirnames:
                            dpath = os.path.join(dirpath, dname)
                            try:
                                os.rmdir(dpath)
                            except (PermissionError, OSError):
                                pass
                    try:
                        shutil.rmtree(entry, ignore_errors=False)
                    except (PermissionError, OSError):
                        pass
            except (PermissionError, OSError):
                skipped_files += 1

    formatted = format_byte_size(freed_bytes)
    cleaned_at = datetime.datetime.now().strftime("%H:%M")
    msg = (
        f"Temizlik tamamlandı: {formatted} geçici dosya ve DirectX Shader Cache temizlendi."
        if include_shader_cache
        else f"Temizlik tamamlandı: {formatted} geçici dosya temizlendi (Shader Cache korundu)."
    )
    return {
        "ok": True,
        "freed_bytes": freed_bytes,
        "formatted_size": formatted,
        "deleted_files": deleted_files,
        "skipped_files": skipped_files,
        "include_shader_cache": include_shader_cache,
        "cleaned_at": cleaned_at,
        "message": msg,
    }


# =============================================================================
# 6. PYWEBVIEW JAVASCRIPT API KÖPRÜSÜ (window.pywebview.api)
# =============================================================================

class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.c_ulong),
    ]


def _settings_file() -> Path:
    return get_exe_dir() / "logi_settings.json"


def _load_app_settings() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {"background_mode": True}
    try:
        sf = _settings_file()
        if sf.exists():
            data = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
    except Exception:
        pass
    return defaults


def _save_app_settings(data: Dict[str, Any]) -> None:
    try:
        _settings_file().write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


class SystemOptimizerAPI:
    def __init__(self) -> None:
        self._window: Optional[webview.Window] = None
        self._tray_icon: Any = None
        self._hw_cache: Optional[Dict[str, Any]] = None
        self._last_cleanup: Optional[Dict[str, Any]] = None
        self._last_restore_point: Optional[str] = None
        self._hwnd: int = 0
        self._is_maximized: bool = False
        self._normal_rect: Optional[Tuple[int, int, int, int]] = None
        self._resize_token: int = 0
        self._settings: Dict[str, Any] = _load_app_settings()
        self._background_mode: bool = bool(self._settings.get("background_mode", True))

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def attach_tray(self, tray_icon: Any) -> None:
        self._tray_icon = tray_icon

    def is_background_mode(self) -> bool:
        return self._background_mode

    def _get_hwnd(self) -> int:
        """Çerçevesiz pywebview penceresinin gerçek Win32 HWND tutamacını döndürür."""
        if not IS_WINDOWS:
            return 0
        user32 = ctypes.windll.user32
        if self._hwnd and user32.IsWindow(self._hwnd):
            return self._hwnd

        # 1) pywebview WinForms native Form.Handle üzerinden doğrudan al
        try:
            native = getattr(self._window, "native", None)
            if native is not None and hasattr(native, "Handle"):
                handle = int(native.Handle.ToInt64())
                if handle and user32.IsWindow(handle):
                    self._hwnd = handle
                    return handle
        except Exception:
            pass

        # 2) Aktif pencere bizim süreçteyse üst kök HWND'yi al
        try:
            fg = user32.GetForegroundWindow()
            if fg:
                root = user32.GetAncestor(fg, 2) or fg  # GA_ROOT = 2
                pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
                if pid.value == os.getpid():
                    self._hwnd = int(root)
                    return self._hwnd
        except Exception:
            pass

        # 3) Pencere başlığı ile bul
        try:
            found = int(user32.FindWindowW(None, APP_NAME) or 0)
            if found:
                self._hwnd = found
                return found
        except Exception:
            pass

        return 0

    # --- Pencere ve Sistem Tepsisi Kontrolleri ---
    def minimize_window(self) -> Dict[str, Any]:
        try:
            if self._window:
                self._window.minimize()
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def toggle_maximize(self) -> Dict[str, Any]:
        """Görev çubuğunu kapatmadan pencereyi mevcut monitörün çalışma alanına büyütür veya eski boyutuna döndürür."""
        if not IS_WINDOWS:
            return {"ok": False}
        try:
            hwnd = self._get_hwnd()
            if not hwnd:
                return {"ok": False}
            user32 = ctypes.windll.user32
            swp_flags = 0x0004  # SWP_NOZORDER

            if not self._is_maximized:
                rect = _RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    self._normal_rect = (
                        rect.left,
                        rect.top,
                        max(820, rect.right - rect.left),
                        max(560, rect.bottom - rect.top),
                    )
                monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
                mi = _MONITORINFO()
                mi.cbSize = ctypes.sizeof(_MONITORINFO)
                if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
                    work = mi.rcWork
                    user32.SetWindowPos(
                        hwnd,
                        0,
                        work.left,
                        work.top,
                        work.right - work.left,
                        work.bottom - work.top,
                        swp_flags,
                    )
                else:
                    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
                self._is_maximized = True
                return {"ok": True, "maximized": True}
            else:
                if self._normal_rect:
                    nx, ny, nw, nh = self._normal_rect
                    user32.SetWindowPos(hwnd, 0, nx, ny, nw, nh, swp_flags)
                else:
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                self._is_maximized = False
                return {"ok": True, "maximized": False}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def start_resize(self, edge: str) -> Dict[str, Any]:
        """Çerçevesiz pencerede 8 kenar/köşeden sıfır gecikmeli yerel Win32 boyutlandırma başlatır."""
        if not IS_WINDOWS or edge not in ("n", "s", "e", "w", "ne", "nw", "se", "sw"):
            return {"ok": False}
        hwnd = self._get_hwnd()
        if not hwnd:
            return {"ok": False}

        user32 = ctypes.windll.user32
        rect = _RECT()
        pt = _POINT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)) or not user32.GetCursorPos(ctypes.byref(pt)):
            return {"ok": False}

        self._is_maximized = False
        self._resize_token += 1
        token = self._resize_token

        try:
            dpi = int(user32.GetDpiForWindow(hwnd)) or 96
        except Exception:
            dpi = 96
        min_w = max(720, int(820 * dpi / 96))
        min_h = max(480, int(560 * dpi / 96))

        orig_l, orig_t, orig_r, orig_b = rect.left, rect.top, rect.right, rect.bottom
        start_x, start_y = pt.x, pt.y

        def _drag_loop() -> None:
            cur = _POINT()
            last_bounds = (orig_l, orig_t, orig_r - orig_l, orig_b - orig_t)
            t0 = time.monotonic()
            swp_flags = 0x0004 | 0x0010  # SWP_NOZORDER | SWP_NOACTIVATE
            while self._resize_token == token:
                pressed = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
                if not pressed and (time.monotonic() - t0) > 0.04:
                    break
                if user32.GetCursorPos(ctypes.byref(cur)):
                    dx = cur.x - start_x
                    dy = cur.y - start_y
                    nl, nt, nr, nb = orig_l, orig_t, orig_r, orig_b
                    if "e" in edge:
                        nr = max(orig_l + min_w, orig_r + dx)
                    if "w" in edge:
                        nl = min(orig_r - min_w, orig_l + dx)
                    if "s" in edge:
                        nb = max(orig_t + min_h, orig_b + dy)
                    if "n" in edge:
                        nt = min(orig_b - min_h, orig_t + dy)
                    bounds = (nl, nt, nr - nl, nb - nt)
                    if bounds != last_bounds:
                        user32.SetWindowPos(hwnd, 0, bounds[0], bounds[1], bounds[2], bounds[3], swp_flags)
                        last_bounds = bounds
                time.sleep(0.008)

        threading.Thread(target=_drag_loop, daemon=True).start()
        return {"ok": True}

    def set_background_mode(self, enabled: bool) -> Dict[str, Any]:
        """Arka planda sistem tepsisinde çalışma modunu aktif veya deaktif eder."""
        val = bool(enabled)
        self._background_mode = val
        self._settings["background_mode"] = val
        _save_app_settings(self._settings)
        try:
            if val:
                if HAS_TRAY and self._window is not None and self._tray_icon is None:
                    start_system_tray(self._window, self)
            else:
                if self._tray_icon is not None:
                    try:
                        self._tray_icon.stop()
                    except Exception:
                        pass
                    self._tray_icon = None
        except Exception:
            pass
        msg = (
            "Arka planda çalışma aktif: Kapat (X) tuşu Logi'yi sistem tepsisine gizler."
            if val
            else "Arka planda çalışma kapatıldı: Kapat (X) tuşu uygulamadan tamamen çıkar."
        )
        return {"ok": True, "background_mode": val, "message": msg}

    def close_window_action(self) -> Dict[str, Any]:
        """Arka plan modu aktifse tepsiye gizler, kapalıysa uygulamayı tamamen kapatır."""
        if self._background_mode and HAS_TRAY:
            return self.hide_to_tray()
        return self.quit_app()

    def hide_to_tray(self) -> Dict[str, Any]:
        try:
            if HAS_TRAY and self._window is not None and self._tray_icon is None:
                start_system_tray(self._window, self)
            if self._window:
                self._window.hide()
            return {"ok": True, "message": "Uygulama sistem tepsisine küçültüldü."}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def quit_app(self) -> Dict[str, Any]:
        try:
            if self._tray_icon:
                try:
                    self._tray_icon.stop()
                except Exception:
                    pass
                self._tray_icon = None
            if self._window:
                self._window.destroy()
        finally:
            os._exit(0)
        return {"ok": True}

    def create_restore_point(self) -> Dict[str, Any]:
        """Windows Sistem Geri Yükleme Noktası oluşturur (24 saatlik bekleme sınırını aşar)."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Sistem geri yükleme noktası yalnızca Windows'ta oluşturulabilir."}
        try:
            # Windows'un 24 saatte 1 nokta sınırlamasını geçici kaldır
            reg_write(
                HKLM,
                r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore",
                "SystemRestorePointCreationFrequency",
                0,
                REG_DWORD,
            )
            stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            desc = f"Logi Backup ({stamp})"
            ps_cmd = (
                "$ErrorActionPreference = 'Stop'; "
                "Enable-ComputerRestore -Drive ($env:SystemDrive + '\\'); "
                f"Checkpoint-Computer -Description '{desc}' -RestorePointType 'MODIFY_SETTINGS'"
            )
            code, out, err = run_cmd(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                timeout=45,
            )
            if code != 0:
                detail = (err or out or "Sistem Koruması (Volume Shadow Copy) devre dışı olabilir.").strip()
                return {"ok": False, "message": f"Geri yükleme noktası oluşturulamadı: {detail[:180]}"}
            self._last_restore_point = stamp
            return {
                "ok": True,
                "created_at": stamp,
                "message": f"Sistem Geri Yükleme Noktası oluşturuldu: {desc}",
            }
        except PermissionError:
            return {"ok": False, "message": "Geri yükleme noktası için Yönetici izni gerekiyor."}
        except Exception as exc:
            return {"ok": False, "message": f"Geri yükleme noktası hatası: {exc}"}

    def launch_disk_cleanup(self) -> Dict[str, Any]:
        """Windows yerleşik Disk Temizleme aracını (cleanmgr.exe) başlatır."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Disk Temizleme yalnızca Windows'ta çalışır."}
        try:
            subprocess.Popen(["cleanmgr.exe"], creationflags=CREATE_NO_WINDOW)
            return {"ok": True, "message": "Windows Disk Temizleme (cleanmgr.exe) başlatıldı."}
        except Exception as exc:
            return {"ok": False, "message": f"Disk Temizleme başlatılamadı: {exc}"}

    def create_desktop_shortcut(self) -> Dict[str, Any]:
        """Tek tıkla Windows Masaüstüne uygulama kısayolu (.lnk) oluşturur."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Kısayol yalnızca Windows'ta oluşturulabilir."}
        try:
            desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
            if not desktop.exists():
                code_d, out_d, _ = run_cmd(
                    ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                    timeout=6,
                )
                if code_d == 0 and out_d:
                    desktop = Path(out_d.strip())
            lnk_path = desktop / f"{APP_NAME}.lnk"

            if getattr(sys, "frozen", False):
                target = str(Path(sys.executable).resolve())
                arguments = ""
                workdir = str(Path(sys.executable).resolve().parent)
            else:
                python_exe = Path(sys.executable).resolve()
                pythonw = python_exe.with_name("pythonw.exe")
                target = str(pythonw if pythonw.exists() else python_exe)
                arguments = f'"{Path(__file__).resolve()}"'
                workdir = str(Path(__file__).resolve().parent)

            ps_cmd = (
                f"$ws = New-Object -ComObject WScript.Shell; "
                f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
                f"$s.TargetPath = '{target.replace(chr(39), chr(39)*2)}'; "
                f"$s.Arguments = '{arguments.replace(chr(39), chr(39)*2)}'; "
                f"$s.WorkingDirectory = '{workdir.replace(chr(39), chr(39)*2)}'; "
                f"$s.Description = 'Alpologi Sistem Optimizasyon ve Sürücü Kontrol Paneli'; "
                f"$s.Save()"
            )
            code, _, err = run_cmd(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd], timeout=10)
            if code != 0:
                return {"ok": False, "message": f"Kısayol oluşturulamadı: {err}"}
            return {"ok": True, "message": f"Masaüstü kısayolu oluşturuldu: {lnk_path.name}"}
        except Exception as exc:
            return {"ok": False, "message": f"Kısayol hatası: {exc}"}

    # --- Canlı Donanım ve Sistem Durumu ---
    def get_initial_state(self) -> Dict[str, Any]:
        """Tüm donanım, Safe Mode, DDU ve 4 modülün canlı durumlarını tek seferde döndürür."""
        if self._hw_cache is None:
            self._hw_cache = {
                "cpu": get_cpu_name(),
                "gpu": get_gpu_names(),
                "ram_gb": get_ram_gb(),
                "os": get_os_info(),
                "hostname": platform.node(),
            }

        ddu_exe = find_ddu_exe()
        policies = {pid: read_policy_state(pid) for pid in POLICY_SPECS}
        services = {sid: read_service_state(sid) for sid in SERVICE_SPECS}
        tweaks = {tid: read_tweak_state(tid) for tid in TWEAK_IDS}
        power_plan = read_power_plan_state()
        tasks = read_all_tasks_state()
        safe_mode = get_safe_mode_info()

        return {
            "ok": True,
            "is_admin": is_admin(),
            "app_version": APP_VERSION,
            "hardware": self._hw_cache,
            "safe_mode": safe_mode,
            "ddu_available": ddu_exe.exists(),
            "ddu_path": str(ddu_exe),
            "policies": policies,
            "services": services,
            "tweaks": tweaks,
            "power_plan": power_plan,
            "tasks": tasks,
            "last_cleanup": self._last_cleanup,
            "last_restore_point": self._last_restore_point,
            "background_mode": self._background_mode,
        }

    # --- Modül 1: Group Policy ---
    def toggle_policy(self, policy_id: str, enable: bool) -> Dict[str, Any]:
        return apply_policy(policy_id, bool(enable))

    # --- Modül 2: Servisler ---
    def toggle_service(self, svc_name: str, disable: bool) -> Dict[str, Any]:
        res = apply_service(svc_name, bool(disable))
        res["service_state"] = read_service_state(svc_name)
        return res

    # --- Modül 3: WinUtil Performans Tweaks ---
    def toggle_tweak(self, tweak_id: str, enable: bool) -> Dict[str, Any]:
        return apply_tweak(tweak_id, bool(enable))

    def restart_explorer(self) -> Dict[str, Any]:
        """Klasik sağ tık menüsü veya Explorer ilkesi sonrası Explorer'ı yeniler."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Yalnızca Windows'ta çalışır."}
        try:
            run_cmd(["taskkill", "/f", "/im", "explorer.exe"], timeout=8)
            subprocess.Popen(["explorer.exe"], creationflags=CREATE_NO_WINDOW)
            return {"ok": True, "message": "Windows Gezgini (explorer.exe) yeniden başlatıldı."}
        except Exception as exc:
            return {"ok": False, "message": f"Explorer yenilenemedi: {exc}"}

    # --- Modül 4: Güç Planı ve Zamanlanmış Görevler ---
    def toggle_ultimate_power(self, enable: bool) -> Dict[str, Any]:
        res = apply_power_plan(bool(enable))
        res["power_plan"] = read_power_plan_state()
        return res

    def toggle_task(self, task_id: str, disable: bool) -> Dict[str, Any]:
        res = apply_task(task_id, bool(disable))
        res["tasks"] = read_all_tasks_state()
        return res

    def run_gpupdate(self) -> Dict[str, Any]:
        run_gpupdate_async()
        return {"ok": True, "message": "Grup İlkesi yenilemesi (gpupdate /force) arka planda başlatıldı."}

    # --- Toplu İşlemler (3 Kademeli Profil: Mini / Tavsiye / Gelişmiş & Varsayılana Döndür) ---
    def apply_recommended(self, tier: str = "recommended") -> Dict[str, Any]:
        """Seçilen kademeye (mini | recommended | advanced) göre matematiksel optimizasyon paketini uygular."""
        tier_key = str(tier or "recommended").strip().lower()
        if tier_key not in ("mini", "recommended", "advanced"):
            tier_key = "recommended"

        mini_policies = {"telemetry", "wer_policy", "activity_history", "consumer_content", "delivery_opt"}
        mini_services = {"DiagTrack", "dmwappushservice"}
        mini_tweaks = {"gamedvr", "bing_search", "store_suggestions"}
        mini_tasks = {"compat_appraiser", "ceip_consolidator"}

        if tier_key == "mini":
            target_policies = [pid for pid in POLICY_SPECS if pid in mini_policies]
            target_services = [sid for sid in SERVICE_SPECS if sid in mini_services]
            target_tweaks = [tid for tid in TWEAK_IDS if tid in mini_tweaks]
            target_power = False
            target_tasks = [tid for tid in TASK_SPECS if tid in mini_tasks]
            tier_label = "Mini"
            kept_note = "Güç planı, servislerin çoğu ve İleri Düzey ayarlar korundu"
        elif tier_key == "advanced":
            target_policies = list(POLICY_SPECS.keys())
            target_services = [sid for sid in SERVICE_SPECS if sid != "Spooler"]
            target_tweaks = [tid for tid in TWEAK_IDS if tid != "win11_context"]
            target_power = True
            target_tasks = list(TASK_SPECS.keys())
            tier_label = "Gelişmiş"
            kept_note = "İleri Düzey ayarlar ve Arama dahil uygulandı · yalnızca Yazıcı ve sağ tık tercihi korundu"
        else:
            target_policies = [pid for pid, spec in POLICY_SPECS.items() if not spec.get("advanced")]
            target_services = [sid for sid, spec in SERVICE_SPECS.items() if not spec["caution"]]
            target_tweaks = [
                tid for tid in TWEAK_IDS if tid != "win11_context" and tid not in ADVANCED_TWEAK_IDS
            ]
            target_power = True
            target_tasks = list(TASK_SPECS.keys())
            tier_label = "Tavsiye"
            kept_note = "İleri Düzey ayarlar, Yazıcı ve Windows Search korundu"

        errors: List[str] = []
        applied = 0

        for pid in target_policies:
            r = apply_policy(pid, True)
            if r.get("ok"):
                applied += 1
            else:
                errors.append(f"{pid}: {r.get('message')}")

        for sid in target_services:
            st = read_service_state(sid)
            if not st.get("exists"):
                continue
            r = apply_service(sid, True)
            if r.get("ok"):
                applied += 1
            else:
                errors.append(f"{sid}: {r.get('message')}")

        for tid in target_tweaks:
            r = apply_tweak(tid, True)
            if r.get("ok"):
                applied += 1
            else:
                errors.append(f"{tid}: {r.get('message')}")

        if target_power:
            r_pwr = apply_power_plan(True)
            if r_pwr.get("ok"):
                applied += 1
            else:
                errors.append(f"power: {r_pwr.get('message')}")

        for task_id in target_tasks:
            r = apply_task(task_id, True)
            if r.get("ok"):
                applied += 1

        run_gpupdate_async()
        return {
            "ok": True,
            "tier": tier_key,
            "applied": applied,
            "errors": errors,
            "message": f"{tier_label} profili uygulandı ({applied} ayar). ({kept_note})",
            "state": self.get_initial_state(),
        }

    def reset_all_defaults(self) -> Dict[str, Any]:
        """Tüm modüllerdeki ayarları Windows varsayılan değerlerine geri döndürür."""
        reverted = 0
        for pid in POLICY_SPECS:
            if apply_policy(pid, False).get("ok"):
                reverted += 1
        for sid in SERVICE_SPECS:
            st = read_service_state(sid)
            if st.get("exists") and apply_service(sid, False).get("ok"):
                reverted += 1
        for tid in TWEAK_IDS:
            if apply_tweak(tid, False).get("ok"):
                reverted += 1
        if apply_power_plan(False).get("ok"):
            reverted += 1
        for task_id in TASK_SPECS:
            if apply_task(task_id, False).get("ok"):
                reverted += 1
        run_gpupdate_async()
        return {
            "ok": True,
            "reverted": reverted,
            "message": f"{reverted} ayar Windows varsayılan değerine geri döndürüldü.",
            "state": self.get_initial_state(),
        }

    # --- Modül 5: Gömülü DDU, Safe Mode ve Sürücü Merkezi ---
    def launch_ddu(self) -> Dict[str, Any]:
        """Gömülü veya EXE yanındaki DDU\\Display Driver Uninstaller.exe dosyasını yönetici olarak başlatır."""
        ddu_exe = find_ddu_exe()
        if not ddu_exe.exists():
            return {
                "ok": False,
                "missing": True,
                "message": (
                    "Gömülü DDU dosyası bulunamadı. Lütfen 'DDU\\Display Driver Uninstaller.exe' "
                    "dosyasını uygulama dizinine yerleştirin veya PyInstaller ile '--add-data \"DDU;DDU\"' olarak paketleyin."
                ),
            }
        if not IS_WINDOWS:
            return {"ok": False, "message": "DDU yalnızca Windows üzerinde çalıştırılabilir."}
        try:
            ret = ctypes.windll.shell32.ShellExecuteW(
                None,
                "runas",
                str(ddu_exe),
                None,
                str(ddu_exe.parent),
                1,
            )
            if int(ret) <= 32:
                return {"ok": False, "message": f"DDU başlatılamadı (ShellExecute kodu: {ret})."}
            return {"ok": True, "message": "Display Driver Uninstaller (DDU) yönetici izniyle başlatıldı."}
        except Exception as exc:
            return {"ok": False, "message": f"DDU başlatma hatası: {exc}"}

    def enter_safe_mode(self, reboot_now: bool = True) -> Dict[str, Any]:
        """Güvenli Mod önyükleme bayrağını ayarlar ve isteğe bağlı sistemi 3 sn içinde yeniden başlatır."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Yalnızca Windows üzerinde çalışır."}
        code, _, err = run_cmd(["bcdedit", "/set", "{current}", "safeboot", "minimal"], timeout=10)
        if code != 0:
            return {"ok": False, "message": f"bcdedit hatası (Yönetici izni gerekli): {err}"}
        if reboot_now:
            c2, _, e2 = run_cmd(
                ["shutdown", "/r", "/t", "3", "/c", "Alpologi Sistem: Güvenli Mod başlatılıyor..."],
                timeout=8,
            )
            if c2 != 0:
                return {"ok": False, "message": f"Safeboot ayarlandı fakat yeniden başlatma başarısız: {e2}"}
            return {
                "ok": True,
                "message": "Güvenli Mod (Minimal) ayarlandı. Sistem 3 saniye içinde yeniden başlatılıyor...",
                "safe_mode": get_safe_mode_info(),
            }
        return {
            "ok": True,
            "message": "Güvenli Mod bayrağı ayarlandı. Bir sonraki yeniden başlatmada Güvenli Mod açılacak.",
            "safe_mode": get_safe_mode_info(),
        }

    def exit_safe_mode(self, reboot_now: bool = False) -> Dict[str, Any]:
        """bcdedit /deletevalue {current} safeboot komutuyla Normal Moda dönüş sağlar."""
        if not IS_WINDOWS:
            return {"ok": False, "message": "Yalnızca Windows üzerinde çalışır."}
        code, out, err = run_cmd(["bcdedit", "/deletevalue", "{current}", "safeboot"], timeout=10)
        # Eğer bayrak zaten yoksa bcdedit element not found dönebilir — bunu temiz kabul et
        if code != 0 and "not found" not in (out + err).lower() and "bulunamad" not in (out + err).lower():
            return {"ok": False, "message": f"Safeboot bayrağı temizlenemedi: {err or out}"}
        if reboot_now:
            run_cmd(["shutdown", "/r", "/t", "3", "/c", "Alpologi Sistem: Normal Moda dönülüyor..."], timeout=8)
            return {
                "ok": True,
                "message": "Normal Mod bayrağı temizlendi. Sistem 3 saniye içinde yeniden başlatılıyor...",
                "safe_mode": get_safe_mode_info(),
            }
        return {
            "ok": True,
            "message": "Güvenli Mod önyükleme bayrağı temizlendi. Sistem bir sonraki açılışta Normal Modda başlayacak.",
            "safe_mode": get_safe_mode_info(),
        }

    def open_driver_url(self, vendor_key: str) -> Dict[str, Any]:
        if vendor_key not in DRIVER_URLS:
            return {"ok": False, "message": "Geçersiz sürücü bağlantısı."}
        label, url = DRIVER_URLS[vendor_key]
        try:
            webbrowser.open(url)
            return {"ok": True, "message": f"{label} resmi sayfası tarayıcıda açıldı."}
        except Exception as exc:
            return {"ok": False, "message": f"Tarayıcı açılamadı: {exc}"}

    def open_creator_url(self) -> Dict[str, Any]:
        """Creator Alpologi X (Twitter) profilini varsayılan tarayıcıda açar."""
        try:
            webbrowser.open(CREATOR_X_URL)
            return {"ok": True, "message": "Creator Alpologi (@ceddstark) X profili tarayıcıda açıldı."}
        except Exception as exc:
            return {"ok": False, "message": f"Tarayıcı açılamadı: {exc}"}

    def clean_temp_cache(self, include_shader_cache: bool = False) -> Dict[str, Any]:
        """Geçici dosyaları ve seçiliyse DirectX Shader Cache klasörünü temizler."""
        try:
            res = clean_temp_and_shader_cache(bool(include_shader_cache))
            self._last_cleanup = {
                "formatted_size": res["formatted_size"],
                "deleted_files": res["deleted_files"],
                "skipped_files": res["skipped_files"],
                "include_shader_cache": res["include_shader_cache"],
                "cleaned_at": res["cleaned_at"],
            }
            res["last_cleanup"] = self._last_cleanup
            return res
        except Exception as exc:
            return {"ok": False, "message": f"Temizlik sırasında beklenmeyen hata: {exc}"}

    # --- Yedekleme ve Profil Sistemi (export_profile.json / import_profile.json) ---
    def export_profile(self) -> Dict[str, Any]:
        try:
            state = self.get_initial_state()
            profile = {
                "app": APP_NAME,
                "version": APP_VERSION,
                "exported_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "hardware": state["hardware"],
                "policies": {k: bool(v["optimized"]) for k, v in state["policies"].items()},
                "services": {k: bool(v["optimized"]) for k, v in state["services"].items() if v.get("exists")},
                "tweaks": {k: bool(v["optimized"]) for k, v in state["tweaks"].items()},
                "power_plan_ultimate": bool(state["power_plan"]["ultimate_active"]),
                "tasks": {k: bool(v["optimized"]) for k, v in state["tasks"].items() if v.get("exists")},
            }

            target_path = get_exe_dir() / "export_profile.json"
            if self._window is not None:
                try:
                    dlg = self._window.create_file_dialog(
                        webview.SAVE_DIALOG,
                        directory=str(get_exe_dir()),
                        save_filename="export_profile.json",
                        file_types=("JSON Profili (*.json)",),
                    )
                    if dlg:
                        chosen = dlg[0] if isinstance(dlg, (list, tuple)) else dlg
                        if chosen:
                            target_path = Path(str(chosen))
                    else:
                        return {"ok": False, "cancelled": True, "message": "Dışa aktarma iptal edildi."}
                except Exception:
                    pass

            target_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")
            return {
                "ok": True,
                "path": str(target_path),
                "message": f"Profil kaydedildi: {target_path.name}",
            }
        except Exception as exc:
            return {"ok": False, "message": f"Profil dışa aktarma hatası: {exc}"}

    def import_profile(self) -> Dict[str, Any]:
        try:
            source_path = get_exe_dir() / "import_profile.json"
            if self._window is not None:
                try:
                    dlg = self._window.create_file_dialog(
                        webview.OPEN_DIALOG,
                        directory=str(get_exe_dir()),
                        allow_multiple=False,
                        file_types=("JSON Profili (*.json)",),
                    )
                    if not dlg:
                        return {"ok": False, "cancelled": True, "message": "Profil seçimi iptal edildi."}
                    chosen = dlg[0] if isinstance(dlg, (list, tuple)) else dlg
                    source_path = Path(str(chosen))
                except Exception:
                    pass

            if not source_path.exists():
                return {"ok": False, "message": f"Profil dosyası bulunamadı: {source_path.name}"}

            raw = json.loads(source_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {"ok": False, "message": "Geçersiz JSON profil formatı."}

            applied = 0
            errors: List[str] = []

            for pid, val in (raw.get("policies") or {}).items():
                if pid in POLICY_SPECS:
                    r = apply_policy(pid, bool(val))
                    if r.get("ok"):
                        applied += 1
                    else:
                        errors.append(f"{pid}: {r.get('message')}")

            for sid, val in (raw.get("services") or {}).items():
                if sid in SERVICE_SPECS:
                    r = apply_service(sid, bool(val))
                    if r.get("ok"):
                        applied += 1
                    else:
                        errors.append(f"{sid}: {r.get('message')}")

            for tid, val in (raw.get("tweaks") or {}).items():
                if tid in TWEAK_IDS:
                    r = apply_tweak(tid, bool(val))
                    if r.get("ok"):
                        applied += 1
                    else:
                        errors.append(f"{tid}: {r.get('message')}")

            if "power_plan_ultimate" in raw:
                r = apply_power_plan(bool(raw["power_plan_ultimate"]))
                if r.get("ok"):
                    applied += 1
                else:
                    errors.append(f"power: {r.get('message')}")

            for task_id, val in (raw.get("tasks") or {}).items():
                if task_id in TASK_SPECS:
                    r = apply_task(task_id, bool(val))
                    if r.get("ok"):
                        applied += 1
                    else:
                        errors.append(f"{task_id}: {r.get('message')}")

            run_gpupdate_async()
            return {
                "ok": True,
                "applied": applied,
                "errors": errors,
                "message": f"Profil geri yüklendi ({applied} ayar uygulandı, {len(errors)} uyarı).",
                "state": self.get_initial_state(),
            }
        except json.JSONDecodeError:
            return {"ok": False, "message": "JSON dosyası bozuk veya okunamadı."}
        except Exception as exc:
            return {"ok": False, "message": f"Profil geri yükleme hatası: {exc}"}


# =============================================================================
# 7. SİSTEM TEPSİSİ (PYSTRAY + PILLOW) VE UYGULAMA BAŞLATMA
# =============================================================================

def create_tray_image() -> Any:
    """Özel icon.ico varsa yükler; yoksa Pillow ile keskin OLED tepsi ikonu çizer."""
    for candidate in (resource_path("icon.ico"), get_exe_dir() / "icon.ico"):
        if candidate.exists():
            try:
                return Image.open(candidate).convert("RGBA")
            except Exception:
                pass
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Saf siyah yuvarlatılmış zemin + ince beyaz kenarlık
    draw.rounded_rectangle([2, 2, 62, 62], radius=16, fill=(8, 8, 10, 255), outline=(65, 65, 72, 255), width=2)
    # Yeşil performans halkası
    draw.arc([12, 12, 52, 52], start=135, end=45, fill=(48, 209, 88, 255), width=5)
    # Minimalist merkez noktası ve ibre
    draw.line([32, 34, 44, 21], fill=(244, 244, 246, 255), width=4)
    draw.ellipse([27, 29, 37, 39], fill=(244, 244, 246, 255))
    return img


def start_system_tray(window: webview.Window, api: SystemOptimizerAPI) -> None:
    if not HAS_TRAY:
        return

    def on_open(icon: Any, item: Any = None) -> None:
        try:
            window.show()
            window.restore()
        except Exception:
            pass

    def on_quit(icon: Any, item: Any = None) -> None:
        api.quit_app()

    menu = pystray.Menu(
        pystray.MenuItem("Aç", on_open, default=True),
        pystray.MenuItem("Tamamen Çıkış Yap", on_quit),
    )
    tray = pystray.Icon(
        name="Logi",
        icon=create_tray_image(),
        title="Logi — Optimizasyon & Sürücü Paneli",
        menu=menu,
    )
    api.attach_tray(tray)
    threading.Thread(target=tray.run, daemon=True).start()


def main() -> None:
    ensure_uac_elevation()

    index_file = resource_path("index.html")
    if not index_file.exists():
        raise SystemExit(f"Arayüz dosyası bulunamadı: {index_file}")

    api = SystemOptimizerAPI()
    window = webview.create_window(
        title=APP_NAME,
        url=index_file.as_uri(),
        js_api=api,
        width=1180,
        height=800,
        min_size=(820, 560),
        resizable=True,
        frameless=True,
        easy_drag=False,
        background_color="#000000",
    )
    api.attach_window(window)

    def on_closing() -> bool:
        # Arka planda çalışma aktifse sistem tepsisine gizle; kapalıysa tamamen çık
        if api.is_background_mode() and HAS_TRAY:
            try:
                window.hide()
                return False
            except Exception:
                return True
        if api._tray_icon:
            try:
                api._tray_icon.stop()
            except Exception:
                pass
        return True

    window.events.closing += on_closing

    def on_started() -> None:
        if api.is_background_mode():
            start_system_tray(window, api)

    webview.start(on_started, gui="edgechromium" if IS_WINDOWS else None, debug=False)


if __name__ == "__main__":
    main()
