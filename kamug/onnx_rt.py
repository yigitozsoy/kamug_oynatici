"""Yapay zekâ modelleri için ortak ONNX çalıştırıcısı (BiRefNet, Real-ESRGAN, LaMa).

Çalışma zamanı (onnxruntime-directml, ~25 MB) kuruluma gömülmez, ilk kullanımda bir kez iner: PyPI'deki bu Python
sürümüne uygun tekerlekten yalnızca `onnxruntime/` klasörü `tools\\onnxruntime` içine (sha256 denetimiyle).
DirectML her marka ekran kartında çalışır; kart yoksa / bellek yetmezse işlemciye geçilir. Kaynaktan çalışırken
indirilmiş çalışma zamanı yoksa kurulu `onnxruntime` paketi de kullanılır. Modeller `models\\` içine iner."""
import hashlib
import json
import os
import shutil
import sys
import threading
import urllib.request
import zipfile

from .config import DATA_DIR, prefs

_TAG = f"cp{sys.version_info[0]}{sys.version_info[1]}"
# Python sürümüne göre ayrı klasör: GitHub'daki derleme ile yerel derleme farklı Python kullanabilir, bir sürümün
# tekerleği öbüründe yüklenmez ("DLL load failed")
TOOL_DIR = os.path.join(DATA_DIR, "tools", "onnxruntime-" + _TAG)
_OLD_DIR = os.path.join(DATA_DIR, "tools", "onnxruntime")     # 4.3: sürüm etiketsiz
MODEL_DIR = os.path.join(DATA_DIR, "models")
# Denenmiş sürüm sabitlenir
ORT_PKG, ORT_VER, ORT_MB = "onnxruntime-directml", "1.24.4", 25

last_device = ""      # "gpu" | "cpu" (son çalıştırma)


def _migrate():
    """4.3'te etiketsiz klasöre inen tekerlek bu Python'a uygunsa yeni yerine taşınır."""
    pyd = os.path.join(_OLD_DIR, "onnxruntime", "capi", "onnxruntime_pybind11_state.pyd")
    if os.path.isdir(TOOL_DIR) or not os.path.isfile(pyd):
        return
    try:
        with open(pyd, "rb") as f:
            ok = f"python{_TAG[2:]}.dll".encode() in f.read().lower()
        if ok:
            os.replace(_OLD_DIR, TOOL_DIR)
    except OSError:
        pass


def runtime_ready():
    _migrate()
    if os.path.isfile(os.path.join(TOOL_DIR, "onnxruntime", "__init__.py")):
        return True
    if getattr(sys, "frozen", False):
        return False
    import importlib.util
    return importlib.util.find_spec("onnxruntime") is not None


def missing(files):
    """files: [(dosya, MB, url)] → eksikler [(ad, MB, url | None)]; çalışma zamanı da sayılır."""
    out = []
    if not runtime_ready():
        out.append(("onnxruntime", ORT_MB, None))
    for f, mb, url in files:
        if not os.path.isfile(os.path.join(MODEL_DIR, f)):
            out.append((f, mb, url))
    return out


def _wheel_info():
    """PyPI'den bu Python sürümüne uygun tekerleğin (url, sha256) bilgisi."""
    tag = _TAG
    req = urllib.request.Request(f"https://pypi.org/pypi/{ORT_PKG}/{ORT_VER}/json", headers={"User-Agent": "kamug"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    for f in data.get("urls", []):
        if f["filename"].endswith(f"-{tag}-{tag}-win_amd64.whl"):
            return f["url"], f.get("digests", {}).get("sha256", "")
    raise OSError(f"{ORT_PKG} {ORT_VER}: {tag}")


def _install_wheel(path, sha):
    if sha:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != sha:
            raise OSError("onnxruntime: sha256")
    tmp = TOOL_DIR + ".new"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.startswith("onnxruntime/") and not n.endswith("/"):
                z.extract(n, tmp)
    os.remove(path)
    if not os.path.isfile(os.path.join(tmp, "onnxruntime", "__init__.py")):
        raise OSError("onnxruntime")
    shutil.rmtree(TOOL_DIR, ignore_errors=True)
    os.replace(tmp, TOOL_DIR)


def download(files, progress=None, cancelled=lambda: False):
    """Eksik çalışma zamanını ve modelleri indirir. progress(ad, indirilen, toplam). İptalde InterruptedError."""
    from .transcript import fetch
    for name, _mb, url in missing(files):
        cb = (lambda a, b, n=name: progress(n, a, b)) if progress else None
        if name == "onnxruntime":
            wurl, sha = _wheel_info()
            dest = TOOL_DIR + ".whl"
            fetch(wurl, dest, cb, cancelled)
            _install_wheel(dest, sha)
        else:
            fetch(url, os.path.join(MODEL_DIR, name), cb, cancelled)


def _ort():
    if os.path.isdir(os.path.join(TOOL_DIR, "onnxruntime")) and TOOL_DIR not in sys.path:
        sys.path.insert(0, TOOL_DIR)
    import onnxruntime
    onnxruntime.set_default_logger_severity(3)
    return onnxruntime


class Model:
    """Tek bir ONNX modeli: oturum ilk kullanımda açılır; ekran kartında hata olursa işlemciyle tekrar."""
    _lock = threading.Lock()      # aynı anda tek model çalışsın (ekran kartı belleği küçük)

    def __init__(self, filename):
        self.path = os.path.join(MODEL_DIR, filename)
        self._sess = None         # (gpu, InferenceSession)

    def _session(self, gpu):
        if self._sess and self._sess[0] == gpu:
            return self._sess[1]
        self._sess = None
        ort = _ort()
        so = ort.SessionOptions()
        providers = ["CPUExecutionProvider"]
        if gpu and "DmlExecutionProvider" in ort.get_available_providers():
            providers.insert(0, "DmlExecutionProvider")
            so.enable_mem_pattern = False       # DirectML bunları istemiyor
            so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        s = ort.InferenceSession(self.path, so, providers=providers)
        self._sess = (gpu, s)
        return s

    def inputs(self):
        with self._lock:
            return [i.name for i in self._session(bool(prefs.get("bg_ai_gpu", True))).get_inputs()]

    def run(self, feeds):
        """feeds: {girdi adı: numpy dizisi} ya da tek dizi (ilk girdiye). İlk çıktıyı döndürür."""
        global last_device
        want_gpu = bool(prefs.get("bg_ai_gpu", True))
        with self._lock:
            try:
                s = self._session(want_gpu)
                y = s.run(None, self._feeds(s, feeds))[0]
                last_device = "gpu" if "DmlExecutionProvider" in s.get_providers() else "cpu"
            except Exception:
                if not want_gpu:
                    raise
                self._sess = None          # ekran kartı belleği yetmedi vb.: işlemciyle tekrar
                s = self._session(False)
                y = s.run(None, self._feeds(s, feeds))[0]
                last_device = "cpu"
        return y

    @staticmethod
    def _feeds(s, feeds):
        if isinstance(feeds, dict):
            return feeds
        return {s.get_inputs()[0].name: feeds}

    def close(self):
        self._sess = None
