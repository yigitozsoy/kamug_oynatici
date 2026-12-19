"""Yapay zekâ ile arka plan kaldırma: BiRefNet (MIT, ZhengPeng7/BiRefNet) ONNX modeli onnxruntime ile çalışır.

Program (onnxruntime-directml, ~25 MB) ve model kuruluma gömülmez, ilk kullanımda bir kez iner:
çalışma zamanı `tools\\onnxruntime` içine (PyPI'deki tekerlekten yalnızca `onnxruntime/` klasörü), model `models\\`
içine. DirectML her marka ekran kartında çalışır; kart yoksa / bellek yetmezse işlemciye geçilir.
Kaynaktan çalışırken indirilmiş çalışma zamanı yoksa kurulu `onnxruntime` paketi de kullanılır.

Model 1024x1024 girdi alır, maske resmin kendi boyutuna büyütülür. Maske bir kez hesaplanıp önbellekte
tutulur (anahtar: dosya + döndürme/çevirme/kırpma), böylece önizleme ve kaydetme aynı maskeyi kullanır.
İşlemcide ~15-25 sn (en iyi model), ekran kartında birkaç saniye."""
import hashlib
import json
import os
import shutil
import sys
import threading
import urllib.request
import zipfile
from collections import OrderedDict

import numpy as np
from PIL import Image

from .config import DATA_DIR, prefs

TOOL_DIR = os.path.join(DATA_DIR, "tools", "onnxruntime")
MODEL_DIR = os.path.join(DATA_DIR, "models")
# Denenmiş sürümler sabitlenir
ORT_PKG, ORT_VER, ORT_MB = "onnxruntime-directml", "1.24.4", 25
_GH = "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/"
MODELS = {   # ad: (dosya, MB)
    "best": ("BiRefNet-general-epoch_244.onnx", 928),
    "fast": ("BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx", 214),
}
SIZE = 1024
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_STD = np.array([0.229, 0.224, 0.225], np.float32)

_lock = threading.Lock()
_sess = None          # (anahtar, InferenceSession)
_masks = OrderedDict()   # anahtar → L maskesi (SIZE x SIZE)
last_device = ""      # "gpu" | "cpu" (son çalıştırma)


def model_name():
    m = prefs.get("bg_ai_model", "best")
    return m if m in MODELS else "best"


def model_path(name=None):
    return os.path.join(MODEL_DIR, MODELS[name or model_name()][0])


def _runtime_ready():
    if os.path.isfile(os.path.join(TOOL_DIR, "onnxruntime", "__init__.py")):
        return True
    if getattr(sys, "frozen", False):
        return False
    import importlib.util
    return importlib.util.find_spec("onnxruntime") is not None


def missing_downloads(name=None):
    """[(ad, MB)]"""
    out = []
    if not _runtime_ready():
        out.append(("onnxruntime", ORT_MB))
    f, mb = MODELS[name or model_name()]
    if not os.path.isfile(os.path.join(MODEL_DIR, f)):
        out.append((f, mb))
    return out


def download_mb(name=None):
    return sum(mb for _, mb in missing_downloads(name))


def _wheel_info():
    """PyPI'den bu Python sürümüne uygun tekerleğin (url, sha256) bilgisi."""
    tag = f"cp{sys.version_info[0]}{sys.version_info[1]}"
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


def download_all(progress=None, cancelled=lambda: False, name=None):
    """progress(ad, indirilen, toplam). İptalde InterruptedError."""
    from .transcript import fetch
    for item, _mb in missing_downloads(name):
        cb = (lambda a, b, n=item: progress(n, a, b)) if progress else None
        if item == "onnxruntime":
            url, sha = _wheel_info()
            dest = os.path.join(DATA_DIR, "tools", "onnxruntime.whl")
            fetch(url, dest, cb, cancelled)
            _install_wheel(dest, sha)
        else:
            fetch(_GH + item, os.path.join(MODEL_DIR, item), cb, cancelled)


def _ort():
    if os.path.isdir(os.path.join(TOOL_DIR, "onnxruntime")) and TOOL_DIR not in sys.path:
        sys.path.insert(0, TOOL_DIR)
    import onnxruntime
    onnxruntime.set_default_logger_severity(3)
    return onnxruntime


def _session(gpu):
    """Kilit tutulurken çağrılır."""
    global _sess
    path = model_path()
    key = (path, gpu)
    if _sess and _sess[0] == key:
        return _sess[1]
    _sess = None
    ort = _ort()
    so = ort.SessionOptions()
    providers = ["CPUExecutionProvider"]
    if gpu and "DmlExecutionProvider" in ort.get_available_providers():
        providers.insert(0, "DmlExecutionProvider")
        so.enable_mem_pattern = False       # DirectML bunları istemiyor
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    s = ort.InferenceSession(path, so, providers=providers)
    _sess = (key, s)
    return s


def _infer(x):
    global _sess, last_device
    want_gpu = bool(prefs.get("bg_ai_gpu", True))
    with _lock:
        try:
            s = _session(want_gpu)
            y = s.run(None, {s.get_inputs()[0].name: x})[-1]
            last_device = "gpu" if "DmlExecutionProvider" in s.get_providers() else "cpu"
        except Exception:
            if not want_gpu:
                raise
            _sess = None            # ekran kartı belleği yetmedi vb.: işlemciyle tekrar
            s = _session(False)
            y = s.run(None, {s.get_inputs()[0].name: x})[-1]
            last_device = "cpu"
    return y


def predict(img: Image.Image) -> Image.Image:
    """SIZE x SIZE "L" maske (255 = nesne)."""
    rgb = img.convert("RGB").resize((SIZE, SIZE), Image.Resampling.BILINEAR)
    x = (np.asarray(rgb, np.float32) / 255.0 - _MEAN) / _STD
    x = np.ascontiguousarray(x.transpose(2, 0, 1)[None], dtype=np.float32)
    y = _infer(x)[0, 0].astype(np.float32)
    m = 1.0 / (1.0 + np.exp(-np.clip(y, -40, 40)))
    return Image.fromarray((m * 255.0 + 0.5).astype(np.uint8), "L")


def mask_key(src, st):
    crop = tuple(round(v, 5) for v in st["crop"]) if st.get("crop") else None
    return (src, model_name(), st["rot"] % 360, bool(st["flip_h"]), bool(st["flip_v"]), crop)


def cached(key):
    m = _masks.get(key)
    if m is not None:
        _masks.move_to_end(key)
    return m


def store(key, mask):
    _masks[key] = mask
    while len(_masks) > 8:
        _masks.popitem(last=False)


def compute(img, key):
    m = cached(key)
    if m is None:
        m = predict(img)
        store(key, m)
    return m


def apply_mask(img: Image.Image, mask: Image.Image) -> Image.Image:
    """RGBA döndürür; resimde zaten saydamlık varsa ikisinin kesişimi."""
    m = mask.resize(img.size, Image.Resampling.BILINEAR)
    out = img.convert("RGBA")
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        m = Image.fromarray(np.minimum(np.asarray(out.getchannel("A")), np.asarray(m)))
    out.putalpha(m)
    return out
