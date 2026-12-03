"""Uygulama içi güncelleme: GitHub Releases'ta yeni sürüm var mı (günde en çok bir kez, ~5 KB), kurulum dosyasını
indir (SHA-256 ile doğrula), kamug'u kapatıp sessiz kurulumu çalıştır; kurulum bitince kamug yeniden açılır
(installer.iss [Run] → /kamugrelaunch=1). Taşınabilir sürümde yalnızca sürüm sayfası açılır."""
import ctypes
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.request

from PyQt6.QtCore import QObject, pyqtSignal

from . import __version__
from .config import DATA_DIR, prefs

REPO = "yigitozsoy/kamug_oynatici"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
UPDATE_DIR = os.path.join(DATA_DIR, "updates")
CHECK_EVERY = 20 * 3600             # otomatik denetim aralığı (sn)
UA = "kamug-updater"                 # GitHub API User-Agent ister; kişisel bilgi yok


def parse_version(s):
    """"v3.4" / "3.4.1" → (3, 4, 1); okunamazsa ()."""
    nums = re.findall(r"\d+", str(s or "").split("-")[0])
    return tuple(int(n) for n in nums[:4])


def is_newer(remote, local=__version__):
    r, l_ = parse_version(remote), parse_version(local)
    if not r:
        return False
    n = max(len(r), len(l_))
    return r + (0,) * (n - len(r)) > l_ + (0,) * (n - len(l_))


def enabled():
    """Yalnızca kurulu / taşınabilir exe'de (kaynaktan çalışırken git kullanılır). KAMUG_UPDATE_TEST: deneme."""
    return bool(getattr(sys, "frozen", False) or os.environ.get("KAMUG_UPDATE_TEST"))


def app_dir():
    return os.path.dirname(os.path.abspath(sys.executable))


def can_install():
    """Kurulumla gelmiş mi (Inno'nun kaldırma programı yanında)? Taşınabilir zip'te yok."""
    return enabled() and os.path.exists(os.path.join(app_dir(), "unins000.exe"))


def due():
    return time.time() - float(prefs.get("update_checked", 0) or 0) >= CHECK_EVERY


def parse_release(data):
    """GitHub API "latest release" JSON'u → bilgi sözlüğü ya da None (taslak / ön sürüm / kurulum dosyası yok)."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name") or ""
    ver = ".".join(str(n) for n in parse_version(tag))
    if not ver:
        return None
    setup = portable = None
    for a in data.get("assets") or []:
        name = (a.get("name") or "").lower()
        if name.startswith("kamug-setup") and name.endswith(".exe"):
            setup = a
        elif name.startswith("kamug-portable") and name.endswith(".zip"):
            portable = a
    notes = (data.get("body") or "").strip()
    if re.fullmatch(r"\*\*Full Changelog\*\*:?\s*\S+", notes):      # GitHub'ın kendi eklediği tek satır
        notes = ""

    def asset(a):
        if not a:
            return None
        digest = a.get("digest") or ""
        return {"name": a.get("name"), "url": a.get("browser_download_url"), "size": int(a.get("size") or 0),
                "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else ""}

    return {"version": ver, "tag": tag, "notes": notes, "page": data.get("html_url") or RELEASES_PAGE,
            "setup": asset(setup), "portable": asset(portable)}


def fetch_latest(timeout=10):
    req = urllib.request.Request(API_LATEST, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return parse_release(json.loads(r.read(1024 * 1024).decode("utf-8")))


class Checker(QObject):
    """Arka planda denetler. found(bilgi) yeni sürüm varsa; latest() güncelse; failed(hata) olmadıysa."""
    found = pyqtSignal(dict)
    latest = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self.info = None                # bulunan son yeni sürüm

    def check(self, manual=False):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                info = fetch_latest()
                prefs.set("update_checked", time.time())
            except Exception as e:      # internet yok, GitHub erişilemiyor, sınır aşıldı...
                self.busy = False
                self.failed.emit(str(getattr(e, "reason", "") or e) or e.__class__.__name__)
                return
            self.busy = False
            if info and is_newer(info["version"]) and (manual or info["version"] != prefs.get("update_skip", "")):
                self.info = info
                self.found.emit(info)
            else:
                self.latest.emit(__version__)
        threading.Thread(target=work, daemon=True).start()


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid(path, asset):
    try:
        if asset.get("size") and os.path.getsize(path) != asset["size"]:
            return False
        return not asset.get("sha256") or _sha256(path) == asset["sha256"]
    except OSError:
        return False


class Downloader(QObject):
    """Kurulum dosyasını UPDATE_DIR'e indirir; boyut + SHA-256 doğrulanır. Daha önce inmişse tekrar inmez."""
    progress = pyqtSignal(int, int)
    verifying = pyqtSignal()
    done = pyqtSignal(str)
    failed = pyqtSignal(str)            # "bad" = doğrulama tutmadı, "cancel", ya da hata metni

    def __init__(self, asset, parent=None):
        super().__init__(parent)
        self.asset = asset
        self.cancelled = False
        self.path = os.path.join(UPDATE_DIR, os.path.basename(asset["name"]))

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()

    def cancel(self):
        self.cancelled = True

    def _work(self):
        a = self.asset
        try:
            os.makedirs(UPDATE_DIR, exist_ok=True)
            if os.path.exists(self.path):
                self.verifying.emit()
                if _valid(self.path, a):
                    self.done.emit(self.path)
                    return
                os.remove(self.path)
            part = self.path + ".part"
            req = urllib.request.Request(a["url"], headers={"User-Agent": UA})
            got, last = 0, 0.0
            with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
                total = int(r.headers.get("Content-Length") or a.get("size") or 0)
                while True:
                    if self.cancelled:
                        break
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if time.time() - last > 0.1:
                        last = time.time()
                        self.progress.emit(got, total)
            if self.cancelled:
                os.remove(part)
                self.failed.emit("cancel")
                return
            self.progress.emit(got, total)
            self.verifying.emit()
            if not _valid(part, a):
                os.remove(part)
                self.failed.emit("bad")
                return
            os.replace(part, self.path)
            self.done.emit(self.path)
        except Exception as e:
            self.failed.emit(str(getattr(e, "reason", "") or e) or e.__class__.__name__)


def install_args(setup_path):
    """Sessiz kurulum: aynı klasöre, aynı kapsamda (kullanıcı / tüm kullanıcılar), bitince kamug yeniden açılır.
    Görevler ve dosya türü seçimleri önceki kurulumdan gelir (UsePreviousTasks, AssocOff)."""
    d = app_dir()
    pf = [os.path.normcase(os.environ.get(k, "")) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
    scope = "/ALLUSERS" if any(p and os.path.normcase(d).startswith(p + os.sep) for p in pf) else "/CURRENTUSER"
    return [setup_path, "/SILENT", "/SP-", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", scope,
            f'/DIR="{d}"', "/kamugrelaunch=1"]


def run_installer(setup_path):
    """Kurulumu kamug'dan bağımsız başlatır (ShellExecute: tüm kullanıcılara kuruluysa yönetici izni ister)."""
    args = install_args(setup_path)
    params = " ".join(args[1:])
    r = ctypes.windll.shell32.ShellExecuteW(None, "open", args[0], params, os.path.dirname(args[0]), 1)
    return r > 32


def cleanup():
    """Kurulmuş (şu anki ya da daha eski) sürümlerin kurulum dosyaları ve yarım indirmeler silinir."""
    try:
        names = os.listdir(UPDATE_DIR)
    except OSError:
        return
    for n in names:
        p = os.path.join(UPDATE_DIR, n)
        m = re.search(r"(\d+(?:\.\d+)+)", n)
        if n.endswith(".part") or not m or not is_newer(m.group(1)):
            try:
                os.remove(p)
            except OSError:
                pass
