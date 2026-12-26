"""Desteklenen dosya türleri ve sınıflandırma."""
import os

VIDEO_EXT = {
    ".mp4", ".m4v", ".mkv", ".mk3d", ".webm", ".avi", ".mov", ".qt", ".wmv", ".asf", ".flv", ".f4v",
    ".ts", ".mts", ".m2ts", ".m2t", ".tp", ".trp", ".vob", ".ogv", ".ogm", ".3gp", ".3g2", ".divx",
    ".xvid", ".rm", ".rmvb", ".mpg", ".mpeg", ".mpe", ".mpv", ".m1v", ".m2v", ".mp2v", ".dv", ".mxf",
    ".nsv", ".nuv", ".amv", ".evo", ".y4m", ".h264", ".h265", ".hevc", ".264", ".265", ".gxf",
    ".bik", ".wtv", ".dvr-ms", ".ivf", ".av1", ".webm", ".swf", ".roq",
}

AUDIO_EXT = {
    ".mp3", ".m4a", ".m4b", ".aac", ".flac", ".wav", ".wave", ".ogg", ".oga", ".opus", ".wma",
    ".alac", ".aif", ".aiff", ".aifc", ".ape", ".wv", ".mka", ".ac3", ".eac3", ".dts", ".mp2",
    ".mpa", ".amr", ".awb", ".au", ".snd", ".mid", ".midi", ".kar", ".mod", ".xm", ".it", ".s3m",
    ".tta", ".tak", ".spx", ".caf", ".w64", ".dsf", ".dff", ".gsm", ".voc", ".weba", ".mpc", ".ra",
}

IMAGE_EXT = {
    ".jpg", ".jpeg", ".jpe", ".jfif", ".pjpeg", ".pjp", ".png", ".apng", ".gif", ".webp", ".bmp",
    ".dib", ".ico", ".cur", ".icns", ".tif", ".tiff", ".heic", ".heif", ".hif", ".avif", ".jxl",
    ".svg", ".svgz", ".tga", ".qoi", ".ppm", ".pgm", ".pbm", ".pnm", ".pcx", ".psd", ".dds",
    ".jp2", ".j2k", ".jpf", ".jpx", ".xbm", ".xpm", ".wbmp", ".sgi", ".rgb", ".eps", ".im",
    ".blp", ".ftex", ".msp", ".fits", ".exr", ".hdr",
    # Fotoğraf makinesi RAW dosyaları (photo_tools.RAW_EXT, rawpy ile)
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".rwl",
    ".pef", ".ptx", ".srw", ".x3f", ".3fr", ".fff", ".erf", ".kdc", ".dcr", ".mrw", ".mos", ".iiq", ".mef",
}

# 3D modeller (model_io.py okur)
MODEL_EXT = {".stl", ".obj", ".ply", ".off", ".glb", ".gltf", ".3mf",
             ".fbx", ".dae", ".usdz", ".usd", ".usda", ".usdc",
             ".step", ".stp", ".iges", ".igs",
             ".gcode", ".gco", ".gc"}   # CAD: isteğe bağlı STEP motoru; G-code: 3B takım yolu

# Belgeler (salt okunur hızlı görüntüleme — doc_viewer.py; varsayılanda klasör taramasında gizli)
PDF_EXT = {".pdf", ".ai"}
SHEET_EXT = {".xlsx", ".xlsm", ".xls", ".ods", ".csv", ".tsv", ".sqlite", ".sqlite3", ".db", ".npy", ".npz"}
COMIC_EXT = {".cbz", ".cbr"}
FONT_EXT = {".ttf", ".otf", ".woff", ".woff2"}
ARCHIVE_EXT = {".zip", ".7z", ".rar", ".tar", ".tgz", ".gz", ".bz2", ".xz", ".jar", ".apk", ".whl"}
DXF_EXT = {".dxf"}
RICH_DOC_EXT = {".docx", ".odt", ".pptx", ".odp", ".epub", ".fb2", ".rtf", ".eml", ".ics", ".vcf", ".ipynb", ".kml", ".geojson", ".gpx"}
TEXT_EXT = {".txt", ".md", ".markdown", ".json", ".xml", ".yaml", ".yml", ".ini", ".cfg", ".conf",
            ".toml", ".env", ".log", ".tex", ".pem", ".py", ".c", ".cpp", ".h", ".hpp", ".cs", ".js",
            ".jsx", ".tsx", ".css", ".scss", ".html", ".htm", ".sql", ".sh", ".ps1", ".bat",
            ".go", ".rs", ".java", ".php", ".rb", ".swift", ".kt", ".r"} | RICH_DOC_EXT
DOC_EXT = PDF_EXT | SHEET_EXT | COMIC_EXT | FONT_EXT | ARCHIVE_EXT | DXF_EXT | TEXT_EXT

SUBTITLE_EXT = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".smi", ".sami", ".txt", ".usf", ".ttml", ".dfxp", ".mpl", ".jss"}

ALL_MEDIA_EXT = VIDEO_EXT | AUDIO_EXT | IMAGE_EXT | MODEL_EXT | DOC_EXT

# kamug açabilir ama Windows'ta asıl sahibi başkası olan türler: kurulum hiç kaydetmez, eski kayıtlar açılışta
# geri verilir (shell.release_system_types). .msp = Windows Installer yaması (eski Paint resmi değil).
NO_ASSOC_EXT = {".msp"}

# Uzantısı medya gibi görünüp içeriği başka bir şey olabilen türler: kamug'a gelen dosya medya değilse
# Windows'un asıl programına geri verilir (foreign_file). .ts = TypeScript, .obj = derlenmiş nesne dosyası.
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"      # MSI / MSP / eski Office: hiçbir medya biçimi böyle başlamaz


def _looks_text(head: bytes) -> bool:
    if not head or b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as e:
        if e.start < len(head) - 4:         # yalnızca kesilen son karakter bozuksa yine metin say
            return False
    return True


def foreign_file(path: str) -> bool:
    """Dosya kamug'un açabileceği bir medya değil mi (kurulum paketi, program, kaynak kodu)? İçeriğe bakar;
    okunamazsa False (kamug kendi hata mesajını gösterir)."""
    e = ext_of(path)
    if e not in (VIDEO_EXT | AUDIO_EXT | IMAGE_EXT | MODEL_EXT):
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(1024)
    except OSError:
        return False
    if head.startswith(_OLE) or head.startswith(b"MZ"):
        return True
    if e in NO_ASSOC_EXT:
        return not (head[:4] in (b"DanM", b"LinS"))            # gerçek Paint (MSP) resmi
    if e == ".ts":                                              # MPEG-TS ikili, TypeScript metin
        return _looks_text(head)
    if e == ".obj":                                             # Wavefront OBJ metin, COFF nesnesi ikili
        return not _looks_text(head)
    return False

KIND_VIDEO = "video"
KIND_AUDIO = "audio"
KIND_IMAGE = "image"
KIND_MODEL = "model"
KIND_DOC = "doc"


def ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def kind_of(path: str):
    e = ext_of(path)
    if e in VIDEO_EXT:
        return KIND_VIDEO
    if e in AUDIO_EXT:
        return KIND_AUDIO
    if e in IMAGE_EXT:
        return KIND_IMAGE
    if e in MODEL_EXT:
        return KIND_MODEL
    if e in DOC_EXT:
        return KIND_DOC
    return None


def is_media(path: str) -> bool:
    return ext_of(path) in ALL_MEDIA_EXT


def dialog_filter(tr) -> str:
    def pat(exts):
        return " ".join("*" + e for e in sorted(exts))
    return ";;".join([
        f"{tr('all_media')} ({pat(ALL_MEDIA_EXT)})",
        f"{tr('videos')} ({pat(VIDEO_EXT)})",
        f"{tr('music')} ({pat(AUDIO_EXT)})",
        f"{tr('images')} ({pat(IMAGE_EXT)})",
        f"{tr('models')} ({pat(MODEL_EXT)})",
        f"{tr('all_files')} (*.*)",
    ])
