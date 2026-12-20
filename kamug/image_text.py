"""Görseldeki yazıyı ve QR / barkodları bulma (kelime kutularıyla).

Yazı: Windows'un kendi metin tanıması (Windows.Media.Ocr, ek kurulum yok), tek PowerShell çağrısı; her satırın
kelimeleri görsel koordinatında kutularıyla döner. QR / barkod: zxing-cpp (Apache 2.0, küçük Python paketi).
Görüntüleyicide gösterilen görüntü geçici PNG'ye yazılıp okunur; kutular o görüntünün pikselleridir."""
import json
import os
import subprocess
import tempfile

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PS_SCRIPT = r"""
param([string]$Path)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) {
    $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime] | Out-Null
$eng = $null
foreach ($tag in @('tr', 'tr-TR')) {
    if (-not $eng) { try { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($tag)) } catch {} }
}
if (-not $eng) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $eng) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US')) }
if (-not $eng) { [Console]::Error.WriteLine('no-ocr-language'); exit 3 }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
$lines = @()
foreach ($ln in $res.Lines) {
    $words = @()
    foreach ($w in $ln.Words) {
        $r = $w.BoundingRect
        $words += ,@($w.Text, [double]$r.X, [double]$r.Y, [double]$r.Width, [double]$r.Height)
    }
    $lines += ,@($words)
}
[Console]::Out.Write('kamug-ocr ' + (ConvertTo-Json -InputObject $lines -Depth 5 -Compress))
"""

# Windows OCR küçük yazıyı kaçırıyor: kısa kenarı bundan küçük görseller büyütülüp okunur
_MIN_SIDE = 900


def ocr_words(qimage, work_dir=None):
    """QImage → [[(kelime, x, y, w, h), ...] satır başına]. Koordinatlar verilen görüntünün pikselleri."""
    if work_dir is None:                 # geçici klasör iş bitince silinir
        tmp = tempfile.mkdtemp(prefix="kamug-ocr-")
        try:
            return ocr_words(qimage, tmp)
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)
    img = qimage
    f = 1.0
    short = min(img.width(), img.height())
    if 0 < short < _MIN_SIDE:
        f = min(3.0, _MIN_SIDE / short)
        from PyQt6.QtCore import Qt
        img = img.scaled(int(img.width() * f), int(img.height() * f), Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    png = os.path.join(work_dir, "page.png")
    if not img.save(png, "PNG"):
        raise OSError("png")
    script = os.path.join(work_dir, "ocr_words.ps1")
    with open(script, "w", encoding="utf-8-sig") as fh:
        fh.write(PS_SCRIPT)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        script, png], capture_output=True, stdin=subprocess.DEVNULL, timeout=120,
                       creationflags=NO_WINDOW)
    out = r.stdout.decode("utf-8", "replace")
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode == 3 or "no-ocr-language" in err:
        raise RuntimeError("no-ocr-language")
    i = out.find("kamug-ocr ")
    if i < 0:
        raise RuntimeError(err.strip().splitlines()[-1] if err.strip() else "ocr")
    return parse(out[i + len("kamug-ocr "):], f)


def parse(text, factor=1.0):
    """PowerShell'in JSON çıktısı → satırlar. Tek satır / tek kelimede ConvertTo-Json dizileri açabiliyor."""
    text = text.strip()
    if not text or text == "null":
        return []
    data = json.loads(text)

    def is_word(x):
        return isinstance(x, list) and len(x) == 5 and isinstance(x[0], str)
    if is_word(data):
        data = [[data]]
    elif isinstance(data, list) and data and is_word(data[0]):
        data = [data]
    lines = []
    for ln in data or []:
        if is_word(ln):
            ln = [ln]
        words = [(w[0], w[1] / factor, w[2] / factor, w[3] / factor, w[4] / factor) for w in ln if is_word(w)]
        if words:
            lines.append(words)
    return lines


def read_codes(qimage):
    """QR / barkodlar: [(metin, x, y, w, h)]. zxing-cpp yoksa boş liste."""
    try:
        import zxingcpp
        import numpy as np
    except Exception:
        return []
    from PyQt6.QtGui import QImage
    img = qimage.convertToFormat(QImage.Format.Format_Grayscale8)
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    arr = np.frombuffer(ptr, np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()].copy()
    out = []
    try:
        results = zxingcpp.read_barcodes(arr)
    except Exception:
        return []
    for r in results:
        if not r.text:
            continue
        p = r.position
        xs = [p.top_left.x, p.top_right.x, p.bottom_left.x, p.bottom_right.x]
        ys = [p.top_left.y, p.top_right.y, p.bottom_left.y, p.bottom_right.y]
        out.append((r.text, min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    return out


def find_all(qimage):
    """Görüntüleyici için: (satırlar, kodlar). İş parçacığında çalışır."""
    codes = read_codes(qimage)
    try:
        lines = ocr_words(qimage)
    except RuntimeError:
        if not codes:
            raise
        lines = []
    return lines, codes
