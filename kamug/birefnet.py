"""Yapay zekâ ile arka plan kaldırma: BiRefNet (MIT, ZhengPeng7/BiRefNet) ONNX modeli (onnx_rt ile).

Model kuruluma gömülmez, ilk kullanımda bir kez iner (çalışma zamanıyla birlikte, onnx_rt).
Model 1024x1024 girdi alır, maske resmin kendi boyutuna büyütülür. Maske bir kez hesaplanıp önbellekte
tutulur (anahtar: dosya + döndürme/çevirme/kırpma), böylece önizleme ve kaydetme aynı maskeyi kullanır.
İşlemcide ~15-25 sn (en iyi model), ekran kartında birkaç saniye."""
from collections import OrderedDict

from PIL import Image

from . import onnx_rt
from .config import prefs

MODEL_DIR = onnx_rt.MODEL_DIR
_GH = "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/"
MODELS = {   # ad: (dosya, MB)
    "best": ("BiRefNet-general-epoch_244.onnx", 928),
    "fast": ("BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx", 214),
}
SIZE = 1024
_MEAN = (0.485, 0.456, 0.406)
_STD = (0.229, 0.224, 0.225)

_models = {}             # ad → onnx_rt.Model
_masks = OrderedDict()   # anahtar → L maskesi (SIZE x SIZE)


def model_name():
    m = prefs.get("bg_ai_model", "best")
    return m if m in MODELS else "best"


def _files(name=None):
    f, mb = MODELS[name or model_name()]
    return [(f, mb, _GH + f)]


def missing_downloads(name=None):
    """[(ad, MB, url)]"""
    return onnx_rt.missing(_files(name))


def download_mb(name=None):
    return sum(x[1] for x in missing_downloads(name))


def download_all(progress=None, cancelled=lambda: False, name=None):
    onnx_rt.download(_files(name), progress, cancelled)


def __getattr__(attr):          # eski adla okunanlar: birefnet.last_device
    if attr == "last_device":
        return onnx_rt.last_device
    raise AttributeError(attr)


def _model():
    name = model_name()
    if name not in _models:
        _models[name] = onnx_rt.Model(MODELS[name][0])
    return _models[name]


def predict(img: Image.Image) -> Image.Image:
    """SIZE x SIZE "L" maske (255 = nesne)."""
    import numpy as np      # Tercihler bu modülü içe aktarıyor; numpy yalnızca işlerken yüklensin
    rgb = img.convert("RGB").resize((SIZE, SIZE), Image.Resampling.BILINEAR)
    x = (np.asarray(rgb, np.float32) / 255.0 - np.array(_MEAN, np.float32)) / np.array(_STD, np.float32)
    x = np.ascontiguousarray(x.transpose(2, 0, 1)[None], dtype=np.float32)
    y = _model().run(x)[0, 0].astype(np.float32)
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
    import numpy as np
    m = mask.resize(img.size, Image.Resampling.BILINEAR)
    out = img.convert("RGBA")
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        m = Image.fromarray(np.minimum(np.asarray(out.getchannel("A")), np.asarray(m)))
    out.putalpha(m)
    return out
