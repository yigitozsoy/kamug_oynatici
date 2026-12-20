"""Yapay zekâ ile büyütme: Real-ESRGAN genel model (BSD-3, ~5 MB, 4x) onnx_rt ile, parça parça.

Model 128x128 girdi alır (sabit), 512x512 verir. Görsel kenarlarından 8 piksel taşan parçalara bölünür, taşan
kısımlar atılarak birleştirilir (dikiş izi kalmaz). 2x istenirse 4x yapılıp yarıya küçültülür. Saydamlık kanalı
ayrıca LANCZOS ile büyütülür. İşlemcide 1000 piksellik fotoğraf ~8 sn."""
import os

from PIL import Image

from . import onnx_rt

_HF = "https://huggingface.co/TheGuy444/Real-ESRGAN-ONNX/resolve/main/onnx/"
FILES = [("realesr-general/model.onnx", 1, _HF + "model.onnx"), ("realesr-general/model.data", 5, _HF + "model.data")]
TILE, PAD, SCALE = 128, 8, 4
MAX_OUT = 16000          # çıktının en uzun kenarı; daha büyük girdi önce küçültülür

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
        _model = onnx_rt.Model(os.path.join("realesr-general", "model.onnx"))
    return _model


def upscale(img: Image.Image, factor=4, progress=None, cancelled=lambda: False) -> Image.Image:
    """factor 2 | 4. progress(bitti, toplam). İptalde InterruptedError."""
    import numpy as np
    alpha = img.getchannel("A") if img.mode in ("RGBA", "LA") else None
    rgb = img.convert("RGB")
    lim = MAX_OUT // factor
    if max(rgb.size) > lim:
        rgb.thumbnail((lim, lim), Image.Resampling.LANCZOS)
        if alpha is not None:
            alpha = alpha.resize(rgb.size, Image.Resampling.LANCZOS)
    W, H = rgb.size
    src = np.asarray(rgb, np.float32) / 255.0
    # kenarları yansıtarak doldur: her parçanın PAD kadar bağlamı olsun
    core = TILE - 2 * PAD
    nx, ny = -(-W // core), -(-H // core)
    padded = np.pad(src, ((PAD, ny * core - H + PAD), (PAD, nx * core - W + PAD), (0, 0)), mode="reflect")
    cs = core * factor                     # bir parçanın çıktıdaki boyu (2x'te parça hemen küçültülür)
    out = np.zeros((ny * cs, nx * cs, 3), np.uint8)
    model = _get_model()
    total, done = nx * ny, 0
    for j in range(ny):
        for i in range(nx):
            if cancelled():
                raise InterruptedError
            tile = padded[j * core:j * core + TILE, i * core:i * core + TILE]
            x = np.ascontiguousarray(tile.transpose(2, 0, 1)[None])
            y = model.run(x)[0].transpose(1, 2, 0)
            y = y[PAD * SCALE:(PAD + core) * SCALE, PAD * SCALE:(PAD + core) * SCALE]
            y = (np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8)
            if factor != SCALE:
                y = np.asarray(Image.fromarray(y).resize((cs, cs), Image.Resampling.LANCZOS))
            out[j * cs:(j + 1) * cs, i * cs:(i + 1) * cs] = y
            done += 1
            if progress:
                progress(done, total)
    res = Image.fromarray(out[:H * factor, :W * factor], "RGB")
    if alpha is not None:
        res = res.convert("RGBA")
        res.putalpha(alpha.resize(res.size, Image.Resampling.LANCZOS))
    return res
