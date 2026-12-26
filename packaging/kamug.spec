# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tanımı.  Doğrudan değil, packaging\build.ps1 üzerinden çalıştırın.
import os
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [(os.path.join(ROOT, "kamug", "assets"), os.path.join("kamug", "assets"))]
binaries = []
hiddenimports = [
    "PyQt6.QtSvg", "PyQt6.QtNetwork", "PyQt6.QtOpenGL", "PyQt6.QtOpenGLWidgets", "PyQt6.QtPrintSupport", "vlc",
    "DracoPy", "meshopt", "texture2ddecoder", "assimp_py", "openpyxl", "xlrd", "ezdxf", "py7zr",
    "imagecodecs._jpegxl", "imagecodecs._shared", "imagecodecs._imcd",
    # İsteğe bağlı STEP motoru (gmsh.py, <exe>\step\ klasöründen yüklenir) bu standart modülleri kullanır
    "ctypes.util", "signal", "platform",
    # BiRefNet için ilk kullanımda inen onnxruntime (tools\onnxruntime) bu standart modülleri içe aktarır
    "socket", "pickle", "datetime", "textwrap", "sysconfig", "inspect", "dis", "ast", "tokenize", "annotationlib",
]
# rawpy: RAW fotoğraflar (LibRaw DLL'leri), zxingcpp: QR / barkod okuma, pxr: USD / USDZ, pypdfium2: PDF
for pkg in ("imageio_ffmpeg", "pillow_heif", "rawpy", "zxingcpp", "pxr", "pypdfium2"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# imagecodecs'in tamamı ~45 MB; yalnızca JPEG XL kodlayıcısı gerekli
binaries += [x for x in collect_dynamic_libs("imagecodecs")
             if any(k in os.path.basename(x[0]).lower() for k in ("jpegxl", "jxl", "brotli", "hwy", "shared", "imcd"))]

EXCLUDES = [
    "tkinter", "unittest", "pydoc", "test", "lib2to3", "matplotlib", "scipy", "pandas", "IPython",
    "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets", "PyQt6.QtWebChannel", "PyQt6.QtQml",
    "PyQt6.QtQuick", "PyQt6.QtQuickWidgets", "PyQt6.Qt3DCore", "PyQt6.QtBluetooth", "PyQt6.QtSql",
    "PyQt6.QtTest", "PyQt6.QtDesigner", "PyQt6.QtHelp", "PyQt6.QtPdf", "PyQt6.QtPdfWidgets",
    "PyQt6.QtMultimedia", "PyQt6.QtMultimediaWidgets", "PyQt6.QtPositioning", "PyQt6.QtSensors",
    "PyQt6.QtSerialPort", "PyQt6.QtCharts",  # QtOpenGL 3D görüntüleyici için gerekli
    "onnxruntime",   # BiRefNet: ilk kullanımda tools\onnxruntime'a iner (DirectML); gömülü olan onu gölgelerdi
    "gmsh",   # STEP motoru ana pakete girmez; build.ps1 ayrı "step" klasörüne koyar (kurulumda isteğe bağlı)
]

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

# kamug-export: pencere açmadan dışa aktaran konsol programı (kamug/export.py). Aynı _internal klasörünü kullanır.
b = Analysis(
    [os.path.join(ROOT, "packaging", "export_entry.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=1,
)
pyz_b = PYZ(b.pure)
exe_b = EXE(
    pyz_b,
    b.scripts,
    [],
    exclude_binaries=True,
    name="kamug-export",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    version=os.path.join(SPECPATH, "version_info.txt"),
    icon=[os.path.join(ROOT, "kamug", "assets", "logo.ico")],
)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="kamug",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    version=os.path.join(SPECPATH, "version_info.txt"),
    icon=[os.path.join(ROOT, "kamug", "assets", "logo.ico")],
)
coll = COLLECT(exe, a.binaries, a.datas, exe_b, b.binaries, b.datas, strip=False, upx=False, name="kamug")
