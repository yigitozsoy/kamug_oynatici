"""Derleme öncesi üretilen dosyalar: exe sürüm bilgisi ve kurulumdaki dosya ilişkilendirme listesi.

Kullanım: python packaging/make_meta.py   (build.ps1 otomatik çalıştırır)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from kamug import __version__  # noqa: E402
from kamug.formats import VIDEO_EXT, AUDIO_EXT, IMAGE_EXT, MODEL_EXT, DOC_EXT, ARCHIVE_EXT, NO_ASSOC_EXT  # noqa: E402

parts = [int(p) for p in __version__.split(".")[:3]] + [0]
ver4 = tuple((parts + [0, 0, 0, 0])[:4])
ver_str = ".".join(map(str, ver4))

VERSION_INFO = f"""# UTF-8 — make_meta.py tarafından üretildi
VSVersionInfo(
  ffi=FixedFileInfo(filevers={ver4}, prodvers={ver4}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041F04B0', [
      StringStruct('CompanyName', 'Yiğit Özsoy'),
      StringStruct('FileDescription', 'kamug'),
      StringStruct('FileVersion', '{ver_str}'),
      StringStruct('InternalName', 'kamug'),
      StringStruct('LegalCopyright', '© Yiğit Özsoy — GPL-3.0'),
      StringStruct('OriginalFilename', 'kamug.exe'),
      StringStruct('ProductName', 'kamug'),
      StringStruct('ProductVersion', '{__version__}')])]),
    VarFileInfo([VarStruct('Translation', [1055, 1200])])
  ]
)
"""


GROUPS = (
    ("video", "gamma.video", "CatVideo", VIDEO_EXT),
    ("audio", "gamma.audio", "CatAudio", AUDIO_EXT),
    ("image", "gamma.image", "CatImage", IMAGE_EXT),
    ("model", "gamma.model", "CatModel", MODEL_EXT),
    ("doc", "gamma.doc", "CatDoc", DOC_EXT - ARCHIVE_EXT),
    ("archive", "gamma.doc", "CatArchive", ARCHIVE_EXT),
)

# Kurulumdaki listede en üstte görünecek yaygın türler; gerisi alfabetik
COMMON = [".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v", ".ts", ".mpg", ".mpeg", ".3gp",
          ".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".wma",
          ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".heif", ".avif", ".tif", ".tiff",
          ".svg", ".ico", ".jxl", ".psd",
          ".stl", ".obj", ".glb", ".gltf", ".3mf", ".step", ".stp", ".ply", ".off", ".iges", ".igs", ".gcode",
          ".pdf", ".ai", ".docx", ".xlsx", ".xls", ".pptx", ".epub", ".fb2", ".cbz", ".cbr", ".odt", ".ods", ".odp",
          ".rtf", ".csv", ".md", ".eml", ".ics", ".vcf", ".ttf", ".otf", ".dxf",
          ".zip", ".7z", ".rar", ".tar", ".gz", ".sqlite", ".db", ".ipynb", ".kml", ".geojson", ".gpx", ".npy"]


# Bu türler isteğe bağlı STEP motoruna bağlı: kurulumda "step" görevi seçilmediyse hiç kaydedilmez
CAD_EXT = {".step", ".stp", ".iges", ".igs"}


def ordered(exts):
    exts = [e for e in exts if e not in (".txt",) and e not in NO_ASSOC_EXT]   # Windows'un kendi türleri kaydedilmez
    return sorted(exts, key=lambda e: (COMMON.index(e) if e in COMMON else len(COMMON), e))


def iss_code():
    """Geriye uyumluluk için boş/kısa şablon — yeni kurulum kategori bazlıdır."""
    return "// make_meta.py tarafından üretildi — kategori bazlı kurulum (installer.iss)\n"


def iss_extensions():
    lines = ["; make_meta.py tarafından üretildi — elle düzenlemeyin",
             # Önceki kurulumda seçilip bu kez seçilmeyen türler kalmasın
             'Root: HKA; Subkey: "Software\\kamug\\Capabilities\\FileAssociations"; Flags: deletekey']
    for cat, prog, _msg, exts in GROUPS:
        for e in ordered(exts):
            cad = e in CAD_EXT
            only = "; Check: SelStep" if cad else ""
            also = " and SelStep" if cad else ""
            lines.append(f'Root: HKA; Subkey: "Software\\Classes\\{e}\\OpenWithProgids"; '
                         f'ValueType: string; ValueName: "{prog}"; ValueData: ""; Flags: uninsdeletevalue{only}')
            lines.append(f'Root: HKA; Subkey: "Software\\Classes\\Applications\\kamug.exe\\SupportedTypes"; '
                         f'ValueType: string; ValueName: "{e}"; ValueData: ""{only}')
            lines.append(f'Root: HKA; Subkey: "Software\\kamug\\Capabilities\\FileAssociations"; '
                         f"ValueType: string; ValueName: \"{e}\"; ValueData: \"{prog}\"; Check: CatSel('{cat}'){also}")
            lines.append(f'Root: HKA; Subkey: "Software\\Classes\\{e}"; ValueType: string; ValueData: "{prog}"; '
                         f"Check: CatSel('{cat}'){also}")
            if cat == "model":
                old = f"Software\\Classes\\SystemFileAssociations\\{e}\\shell\\GammaPlayer"   # eski ad
                lines.append(f'Root: HKA; Subkey: "{old}"; Flags: deletekey')
                key = f"Software\\Classes\\SystemFileAssociations\\{e}\\shell\\Kamug"
                lines.append(f'Root: HKA; Subkey: "{key}"; ValueType: string; ValueData: "{{cm:OpenWith}}"; '
                             f'Check: SelContextMenu{also}; Flags: uninsdeletekey')
                lines.append(f'Root: HKA; Subkey: "{key}"; ValueType: string; ValueName: "Icon"; '
                             f'ValueData: "{{app}}\\{{#AppExe}}"; Check: SelContextMenu{also}')
                lines.append(f'Root: HKA; Subkey: "{key}\\command"; ValueType: string; '
                             f'ValueData: """{{app}}\\{{#AppExe}}"" ""%1"""; Check: SelContextMenu{also}')
    return "\n".join(lines) + "\n"


# Kurulum sihirbazı görselleri (Inno Setup, %100 - %200 DPI). Logo beyaz Göktürk k harfi; açık temada koyu boyanır.
WIZ_SCALES = (100, 125, 150, 175, 200)


def make_wizard_images():
    """build/wizard/ içine görselleri yazar; installer.iss için #define satırlarını döndürür."""
    from PIL import Image
    out = os.path.join(ROOT, "build", "wizard")
    os.makedirs(out, exist_ok=True)
    logo = Image.open(os.path.join(ROOT, "kamug", "assets", "logo.png")).convert("RGBA")
    logo = logo.crop(logo.getbbox())
    names = {}
    for mode, color in (("light", (15, 15, 15)), ("dark", (255, 255, 255))):
        tinted = Image.new("RGBA", logo.size, color + (0,))
        tinted.putalpha(logo.getchannel("A"))
        # (tür, %100 boyutu, logo yüksekliği / kısa kenar, logonun dikey yeri (None = ortada))
        for kind, (W, H), frac, top in (("small", (58, 58), 0.62, None), ("large", (202, 386), 0.36, 0.30)):
            files = []
            for sc in WIZ_SCALES:
                w, h = W * sc // 100, H * sc // 100
                lh = int(min(w, h) * frac)
                lw = int(logo.width * lh / logo.height)
                img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                y = (h - lh) // 2 if top is None else int(h * top - lh / 2)
                img.alpha_composite(tinted.resize((lw, lh), Image.LANCZOS), ((w - lw) // 2, y))
                fn = f"{kind}_{mode}_{sc}.png"
                img.save(os.path.join(out, fn))
                files.append(os.path.join("..", "build", "wizard", fn))
            names[(kind, mode)] = ",".join(files)
    return "".join(f'#define {k} "{names[v]}"\n' for k, v in (
        ("WizSmall", ("small", "light")), ("WizSmallDark", ("small", "dark")),
        ("WizLarge", ("large", "light")), ("WizLargeDark", ("large", "dark"))))


if __name__ == "__main__":
    with open(os.path.join(HERE, "version_info.txt"), "w", encoding="utf-8") as f:
        f.write(VERSION_INFO)
    with open(os.path.join(HERE, "version.iss"), "w", encoding="utf-8-sig") as f:
        f.write(f'#define AppVersion "{__version__}"\n')
        f.write(make_wizard_images())
    with open(os.path.join(HERE, "extensions_registry.iss"), "w", encoding="utf-8-sig") as f:
        f.write(iss_extensions())
    with open(os.path.join(HERE, "extensions_code.iss"), "w", encoding="utf-8-sig") as f:
        f.write(iss_code())
    print(__version__)
