"""Fotoğraf araçları: RAW okuma, EXIF konumu, masaüstü arka planı, benzer fotoğraflar, yıldız / işaret kayıtları.

- RAW (CR2/CR3/NEF/ARW/DNG/RAF/ORF/RW2…): rawpy (LibRaw, MIT/LGPL). Görüntüleyici tam çözümler (kamera beyaz
  dengesi); küçük resim için dosyadaki gömülü JPEG önizleme kullanılır (çok hızlı).
- Benzer fotoğraflar: 9x8 gri karenin fark karması (dHash, 64 bit); Hamming uzaklığı ≤ eşik olanlar aynı grup.
- Yıldızlar / işaretler (ayıklama modu): dosyalara yazılmaz, `%LOCALAPPDATA%\\kamug\\ratings.json` içinde tutulur."""
import ctypes
import io
import os
import time

from PIL import Image, ImageOps

from .config import DATA_DIR, _JsonStore

RAW_EXT = {".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".rwl",
           ".pef", ".ptx", ".srw", ".x3f", ".3fr", ".fff", ".erf", ".kdc", ".dcr", ".mrw", ".mos", ".iiq", ".mef"}


# ---------------------------------------------------------------- RAW
def is_raw(path):
    return os.path.splitext(path)[1].lower() in RAW_EXT


def open_raw(path, half=False):
    """RAW → RGB PIL görseli (yön uygulanmış)."""
    import rawpy
    with rawpy.imread(path) as r:
        rgb = r.postprocess(use_camera_wb=True, output_bps=8, half_size=half, no_auto_bright=False)
    return Image.fromarray(rgb)


def raw_thumbnail(path):
    """Gömülü önizleme (JPEG ya da bitmap); yoksa yarım boyutta çözülür."""
    import rawpy
    try:
        with rawpy.imread(path) as r:
            th = r.extract_thumb()
            flip = r.sizes.flip
        if th.format == rawpy.ThumbFormat.JPEG:
            img = Image.open(io.BytesIO(th.data))
            img.load()
            img = ImageOps.exif_transpose(img)
            # bazı makineler önizlemeye EXIF yönü yazmaz: LibRaw'ın yönünü uygula
            if flip and not img.getexif().get(0x0112):
                img = img.rotate({3: 180, 5: 90, 6: -90}.get(flip, 0), expand=True)
            return img
        return Image.fromarray(th.data)
    except Exception:
        return open_raw(path, half=True)


# ---------------------------------------------------------------- konum
def _deg(v):
    try:
        d, m, s = (float(x) for x in v)
        return d + m / 60.0 + s / 3600.0
    except Exception:
        return None


def gps(path):
    """EXIF'teki konum → (enlem, boylam) ya da None."""
    try:
        with Image.open(path) as im:
            g = im.getexif().get_ifd(0x8825)
    except Exception:
        return None
    if not g or 2 not in g or 4 not in g:
        return None
    lat, lon = _deg(g[2]), _deg(g[4])
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return None
    if str(g.get(1, "N")).upper().startswith("S"):
        lat = -lat
    if str(g.get(3, "E")).upper().startswith("W"):
        lon = -lon
    return round(lat, 6), round(lon, 6)


def map_url(lat, lon):
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}"


# ---------------------------------------------------------------- masaüstü arka planı
WALL_DIR = os.path.join(DATA_DIR, "wallpaper")


def wallpaper_file(img: Image.Image):
    """Windows'un her biçimi okuyamaması yüzünden JPEG'e yazılır (ad her seferinde yeni: Windows önbelleği)."""
    os.makedirs(WALL_DIR, exist_ok=True)
    for f in os.listdir(WALL_DIR):
        try:
            os.remove(os.path.join(WALL_DIR, f))
        except OSError:
            pass
    path = os.path.join(WALL_DIR, f"kamug_{int(time.time())}.jpg")
    rgb = img.convert("RGBA")
    bg = Image.new("RGB", rgb.size, (0, 0, 0))
    bg.paste(rgb, mask=rgb.getchannel("A"))
    bg.save(path, "JPEG", quality=95)
    return path


def set_wallpaper(path):
    SPI_SETDESKWALLPAPER, SPIF_UPDATEINIFILE, SPIF_SENDCHANGE = 20, 1, 2
    ok = ctypes.windll.user32.SystemParametersInfoW(SPI_SETDESKWALLPAPER, 0, path,
                                                     SPIF_UPDATEINIFILE | SPIF_SENDCHANGE)
    if not ok:
        raise OSError(ctypes.FormatError())


# ---------------------------------------------------------------- benzer fotoğraflar
def dhash(path):
    """64 bitlik fark karması (int) ya da None."""
    from . import image_io
    try:
        if is_raw(path):
            img = raw_thumbnail(path)
        else:
            img = Image.open(path)
            img.draft("L", (64, 64))
            img.load()
            img = ImageOps.exif_transpose(img)
    except Exception:
        try:
            img = image_io.open_pil(path)
        except Exception:
            return None
    g = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(g.getdata())
    h = 0
    for y in range(8):
        row = px[y * 9:(y + 1) * 9]
        for x in range(8):
            h = (h << 1) | (1 if row[x] > row[x + 1] else 0)
    return h


def group_similar(hashes, threshold=6):
    """hashes: {yol: int} → [[yol, ...]] (2 ve daha kalabalık gruplar, büyük grup önce)."""
    import numpy as np
    paths = [p for p, h in hashes.items() if h is not None]
    if len(paths) < 2:
        return []
    arr = np.array([hashes[p] for p in paths], dtype=np.uint64)
    parent = list(range(len(paths)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    bits = np.unpackbits(arr.view(np.uint8).reshape(-1, 8), axis=1)
    for i in range(len(paths) - 1):
        d = (bits[i + 1:] != bits[i]).sum(axis=1)
        for j in np.nonzero(d <= threshold)[0]:
            a, b = find(i), find(i + 1 + int(j))
            if a != b:
                parent[b] = a
    groups = {}
    for i, p in enumerate(paths):
        groups.setdefault(find(i), []).append(p)
    out = [sorted(g) for g in groups.values() if len(g) > 1]
    out.sort(key=len, reverse=True)
    return out


def find_similar(paths, threshold=6, progress=None, cancelled=lambda: False):
    hashes = {}
    for n, p in enumerate(paths):
        if cancelled():
            raise InterruptedError
        hashes[p] = dhash(p)
        if progress:
            progress(n + 1, len(paths))
    return group_similar(hashes, threshold)


# ---------------------------------------------------------------- yıldız / işaret
class Ratings(_JsonStore):
    """{normcase(yol): {"stars": 0-5, "flag": "pick" | "reject"}}"""

    def __init__(self):
        super().__init__(os.path.join(DATA_DIR, "ratings.json"))

    @staticmethod
    def _k(path):
        return os.path.normcase(os.path.abspath(path))

    def get(self, path):
        return dict(self.data.get(self._k(path), {}))

    def stars(self, path):
        return int(self.data.get(self._k(path), {}).get("stars", 0))

    def flag(self, path):
        return self.data.get(self._k(path), {}).get("flag")

    def set(self, path, stars=None, flag=""):
        """stars None: değişmez; flag "": değişmez, None: kaldır."""
        k = self._k(path)
        r = dict(self.data.get(k, {}))
        if stars is not None:
            r["stars"] = max(0, min(5, int(stars)))
            if not r["stars"]:
                r.pop("stars")
        if flag != "":
            if flag:
                r["flag"] = flag
            else:
                r.pop("flag", None)
        if r:
            self.data[k] = r
        else:
            self.data.pop(k, None)
        self.save()

    def forget(self, path):
        if self.data.pop(self._k(path), None) is not None:
            self.save()


_ratings = None


def ratings():
    global _ratings
    if _ratings is None:
        _ratings = Ratings()
    return _ratings
