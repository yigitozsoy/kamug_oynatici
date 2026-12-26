"""Görselle arama: gösterilen görseli kullanıcının kendi tarayıcısında Google Lens ya da Bing'de aratır.

Resmî bir Lens API'si yok. Görsel, küçültülüp yeniden JPEG yapılarak (EXIF / konum bilgisi taşınmaz) tek seferlik bir
yerel HTML sayfasına gömülür; sayfa açılınca formunu arama sitesine kendisi gönderir ve sonuçlar o sekmede açılır.
Google ve Bing denendi (2026-12-26); Yandex görseli almadı, TinEye robot sanıp engelledi. Adresler belgelenmemiş
olduğundan site değiştirirse yalnızca ENGINES güncellenir."""
import base64
import ctypes
import os
import subprocess
import time
import uuid

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QImage, QPainter

from . import config

MAX_SIDE = 1000         # arama için yeter; Bing büyük görseli geri çeviriyor
KEEP_SEC = 60           # sayfa (içinde görsel var) tarayıcı okuduktan sonra silinir

# ad, form adresi, alan adı, gönderim biçimi (file: dosya alanı | b64: gizli metin)
ENGINES = {
    "google": ("Google", "https://lens.google.com/v3/upload", "encoded_image", "file"),
    "bing": ("Bing", "https://www.bing.com/images/search?view=detailv2&iss=sbiupload&FORM=SBIHMP&sbisrc=ImgPicker",
             "imageBin", "b64"),
}

_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="referrer" content="no-referrer"><title>kamug</title>
<style>body{background:#0f0f0f;color:#aaa;font:15px "Segoe UI",sans-serif;display:grid;place-items:center;height:90vh}
form{display:none}</style></head><body><p>%(text)s</p>
<form method="post" enctype="multipart/form-data" action="%(url)s"></form><script>
const B="%(data)s",F=document.forms[0],i=document.createElement("input");i.name="%(field)s";
if(%(file)s){i.type="file";const d=new DataTransfer();
d.items.add(new File([Uint8Array.from(atob(B),c=>c.charCodeAt(0))],"image.jpg",{type:"image/jpeg"}));i.files=d.files;}
else{i.type="hidden";i.value=B;}
F.append(i);F.submit();</script></body></html>"""


def engine():
    e = config.prefs.get("vs_engine", "google")
    return e if e in ENGINES else "google"


def engine_name():
    return ENGINES[engine()][0]


def crop(img: QImage, region) -> QImage:
    """region: 0-1 arası (x, y, w, h) ya da None (hepsi)."""
    if region is None:
        return img
    x, y, w, h = region
    W, H = img.width(), img.height()
    r = QRect(int(x * W), int(y * H), max(1, round(w * W)), max(1, round(h * H)))
    return img.copy(r.intersected(img.rect()))


def jpeg(img: QImage) -> bytes:
    """Küçültülmüş, saydamlığı beyaza oturtulmuş, üst bilgisiz JPEG."""
    if max(img.width(), img.height()) > MAX_SIDE:
        img = img.scaled(MAX_SIDE, MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    out = QImage(img.size(), QImage.Format.Format_RGB32)    # yeni görüntü: metin etiketleri kopyalanmaz
    out.fill(QColor("white"))
    p = QPainter(out)
    p.drawImage(out.rect(), img)
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not out.save(buf, "JPG", 88):
        raise OSError("jpeg")
    return bytes(data)


def page(name, data: bytes, text="") -> str:
    import html
    _n, url, field, kind = ENGINES[name]
    return _PAGE % {"text": html.escape(text), "url": html.escape(url), "field": field,
                    "data": base64.b64encode(data).decode("ascii"), "file": "true" if kind == "file" else "false"}


def folder():
    return os.path.join(config.DATA_DIR, "visual_search")


def cleanup(max_age=KEEP_SEC):
    """Eski arama sayfalarını siler (içlerinde aranan görsel var)."""
    try:
        names = os.listdir(folder())
    except OSError:
        return
    for n in names:
        f = os.path.join(folder(), n)
        try:
            if time.time() - os.path.getmtime(f) >= max_age:
                os.remove(f)
        except OSError:
            pass


def write_page(img: QImage, text="") -> str:
    cleanup()
    os.makedirs(folder(), exist_ok=True)
    path = os.path.join(folder(), uuid.uuid4().hex + ".html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page(engine(), jpeg(img), text))
    return path


def browser_exe():
    """https bağlantılarını açan program (.html başka bir programa, örneğin düzenleyiciye bağlı olabilir)."""
    try:
        n = ctypes.c_ulong(1024)
        buf = ctypes.create_unicode_buffer(n.value)
        if ctypes.windll.shlwapi.AssocQueryStringW(0, 2, "https", "open", buf, ctypes.byref(n)) == 0 \
                and os.path.isfile(buf.value):
            return buf.value
    except (OSError, AttributeError):
        pass
    return None


def open_page(path) -> bool:
    url = QUrl.fromLocalFile(path)
    exe = browser_exe()
    if exe:
        try:
            subprocess.Popen([exe, url.toString(QUrl.ComponentFormattingOption.FullyEncoded)])
            return True
        except OSError:
            pass
    return QDesktopServices.openUrl(url)
