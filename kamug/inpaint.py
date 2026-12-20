"""Nesne silme: LaMa (Apache 2.0, Carve/LaMa-ONNX, ~208 MB) onnx_rt ile.

Fırçayla boyanan bölgenin çevresi (bölgenin yarısı kadar pay, en az 48 piksel) kırpılır, 512x512'ye
ölçeklenip modele verilir; sonuç eski boyuta döndürülüp yalnızca boyanan (biraz genişletilip yumuşatılmış) yere
yapıştırılır. Görselin geri kalanına dokunulmaz. İşlemcide ~2,5 sn."""
from PIL import Image, ImageFilter

from . import onnx_rt

_HF = "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/"
FILES = [("lama_fp32.onnx", 208, _HF + "lama_fp32.onnx")]
SIZE = 512

_model = None


def missing_downloads():
    return onnx_rt.missing(FILES)


def download_mb():
    return sum(x[1] for x in missing_downloads())


def download_all(progress=None, cancelled=lambda: False):
    onnx_rt.download(FILES, progress, cancelled)


def _get_model():
    global _model
    if _model is None:
        _model = onnx_rt.Model(FILES[0][0])
    return _model


def erase(img: Image.Image, mask: Image.Image) -> Image.Image:
    """mask: görselle aynı boyutta "L" (255 = sil). Aynı kipte yeni görsel döndürür."""
    import numpy as np
    m = mask.convert("L").point(lambda v: 255 if v > 20 else 0)
    box = m.getbbox()
    if not box:
        return img
    W, H = img.size
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    pad = max(48, int(max(bw, bh) * 0.5))
    side = max(bw, bh) + 2 * pad            # kare bölge: ölçeklenince bozulmasın
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    X0, Y0 = max(0, cx - side // 2), max(0, cy - side // 2)
    X1, Y1 = min(W, X0 + side), min(H, Y0 + side)
    X0, Y0 = max(0, X1 - side), max(0, Y1 - side)
    region = (X0, Y0, X1, Y1)
    rgb = img.convert("RGB").crop(region)
    rm = m.crop(region).filter(ImageFilter.MaxFilter(7))     # kenardaki yarım pikseller de silinsin
    x = np.asarray(rgb.resize((SIZE, SIZE), Image.Resampling.BICUBIC), np.float32) / 255.0
    mk = (np.asarray(rm.resize((SIZE, SIZE), Image.Resampling.BILINEAR), np.float32) > 127).astype(np.float32)
    y = _get_model().run({"image": np.ascontiguousarray(x.transpose(2, 0, 1)[None]),
                          "mask": np.ascontiguousarray(mk[None, None])})[0]
    y = np.clip(y.transpose(1, 2, 0), 0, 255)
    if y.max() <= 1.5:                        # bazı dışa aktarımlar 0..1 verir
        y = y * 255.0
    fill = Image.fromarray((y + 0.5).astype(np.uint8), "RGB").resize(rgb.size, Image.Resampling.BICUBIC)
    soft = rm.filter(ImageFilter.GaussianBlur(2))
    patched = Image.composite(fill, rgb, soft)
    out = img.copy()
    if out.mode == "RGBA":
        a = out.getchannel("A").crop(region)
        patched = patched.convert("RGBA")
        patched.putalpha(a)
    elif out.mode != "RGB":
        out = out.convert("RGB")
    out.paste(patched, region[:2])
    return out
