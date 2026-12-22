"""Karanlık / aydınlık tema: renk paletleri, Qt stil sayfası ve temaya duyarlı ikonlar."""
import re
import weakref

from PyQt6.QtCore import QObject, pyqtSignal, QSize
from PyQt6.QtWidgets import QApplication

from . import icons
from .config import prefs

# Arayüz yazı tipinde olmayan harfler için yedek yazı tipleri (hepsi Windows 10/11 ile gelir).
# Qt kendi başına Japonca için eski "MS UI Gothic"i seçiyor, Göktürk (Orhun) yazısını hiç bulamıyordu.
FALLBACK_FONTS = [
    "Segoe UI", "Yu Gothic UI", "Microsoft YaHei UI", "Microsoft JhengHei UI", "Malgun Gothic",
    "Nirmala UI", "Leelawadee UI", "Ebrima", "Gadugi", "Segoe UI Historic", "Mongolian Baiti",
    "Microsoft Himalaya", "Myanmar Text", "Javanese Text", "Sylfaen", "Segoe UI Symbol", "Segoe UI Emoji",
]


# Yazı türü → yedek yazı tipi. Geri kalanını (emoji, Moğolca, Etiyopya…) Windows'un kendi yedeği doğru buluyor.
SCRIPT_FALLBACKS = [
    ("Han", "Yu Gothic UI"), ("Hiragana", "Yu Gothic UI"), ("Katakana", "Yu Gothic UI"), ("Hangul", "Malgun Gothic"),
    ("Arabic", "Segoe UI"), ("Hebrew", "Segoe UI"), ("Georgian", "Segoe UI"), ("Armenian", "Segoe UI"),
    ("Devanagari", "Nirmala UI"), ("Bengali", "Nirmala UI"), ("Gurmukhi", "Nirmala UI"), ("Gujarati", "Nirmala UI"),
    ("Tamil", "Nirmala UI"), ("Telugu", "Nirmala UI"), ("Kannada", "Nirmala UI"), ("Malayalam", "Nirmala UI"),
    ("Thai", "Leelawadee UI"), ("Lao", "Leelawadee UI"), ("Khmer", "Leelawadee UI"), ("Tibetan", "Microsoft Himalaya"),
    ("OldTurkic", "Segoe UI Historic"), ("Runic", "Segoe UI Historic"),
]


def install_font_fallbacks(families=()):
    """Arayüz yazı tipinde olmayan harfler için yedekler.

    Yazı türü başına yedek (addApplicationFallbackFontFamily) kullanılır: QFont.insertSubstitutions tek bir yedek
    için bile ilk yazı çiziminde bütün yazı tiplerini taratıyordu (765 yazı tipli bilgisayarda açılışa 0,4-0,8 sn).
    Bu yolla tarama yalnızca o harfler ilk kez göründüğünde olur."""
    from PyQt6.QtGui import QFont, QFontDatabase
    from PyQt6.QtCore import QChar
    add = getattr(QFontDatabase, "addApplicationFallbackFontFamily", None)     # Qt 6.8+
    if add is None:
        for fam in set(families) | {"Segoe UI Variable Text", "Segoe UI Semibold", "Segoe UI Variable Display"}:
            QFont.insertSubstitutions(fam, [f for f in FALLBACK_FONTS if f != fam])
        return
    for name, fam in SCRIPT_FALLBACKS:
        script = getattr(QChar.Script, "Script_" + name, None)
        if script is not None:
            add(script, fam)


ACCENTS = {
    "gray": "#c4c4c4",
    "red": "#ff0033",
    "blue": "#3ea6ff",
    "green": "#2ecc71",
    "purple": "#a970ff",
    "orange": "#ff8a1f",
    "pink": "#ff4fa3",
    "teal": "#1fc7b6",
}


def accent() -> str:
    """Tema rengi: hazır ad (gray, red…) veya kullanıcı tanımlı #RRGGBB."""
    v = str(prefs.get("accent", "gray") or "gray")
    if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return v.lower()
    return ACCENTS.get(v, ACCENTS["gray"])


ACCENT = ACCENTS["gray"]  # geriye dönük uyumluluk

PALETTES = {
    "dark": {
        "bg": "#000000",        # AMOLED siyah
        "bg2": "#000000",
        "surface": "#272727",
        "surface_hover": "#3f3f3f",
        "card": "#212121",
        "text": "#f1f1f1",
        "text2": "#aaaaaa",
        "text3": "#717171",
        "divider": "rgba(255,255,255,0.10)",
        "hover": "rgba(255,255,255,0.10)",
        "pressed": "rgba(255,255,255,0.18)",
        "selected": "rgba(255,255,255,0.14)",
        "chip_active_bg": "#f1f1f1",
        "chip_active_fg": "#0f0f0f",
        "input_bg": "#121212",
        "input_border": "#303030",
        "button_bg": "#f1f1f1",
        "button_fg": "#0f0f0f",
        "scroll": "rgba(255,255,255,0.22)",
        "video_bg": "#000000",
    },
    "light": {
        "bg": "#ffffff",
        "bg2": "#f9f9f9",
        "surface": "#f2f2f2",
        "surface_hover": "#e5e5e5",
        "card": "#ffffff",
        "text": "#0f0f0f",
        "text2": "#606060",
        "text3": "#909090",
        "divider": "rgba(0,0,0,0.10)",
        "hover": "rgba(0,0,0,0.05)",
        "pressed": "rgba(0,0,0,0.10)",
        "selected": "rgba(0,0,0,0.07)",
        "chip_active_bg": "#0f0f0f",
        "chip_active_fg": "#ffffff",
        "input_bg": "#ffffff",
        "input_border": "#d3d3d3",
        "button_bg": "#0f0f0f",
        "button_fg": "#ffffff",
        "scroll": "rgba(0,0,0,0.25)",
        "video_bg": "#000000",
    },
}


# Tema çeşitleri: kimlik -> (Türkçe ad, İngilizce ad, aile, temel paletin üzerine yazılan renkler)
VARIANTS = {
    "amoled": ("AMOLED siyah", "AMOLED black", "dark", {}),
    "dark_gray": ("Koyu gri", "Dark gray", "dark", {"bg": "#0f0f0f", "bg2": "#181818"}),
    "graphite": ("Grafit", "Graphite", "dark", {
        "bg": "#1c1c1e", "bg2": "#232326", "surface": "#2f2f33", "surface_hover": "#45454a", "card": "#2a2a2e",
        "input_bg": "#18181a", "input_border": "#3a3a3e"}),
    "midnight": ("Gece mavisi", "Midnight blue", "dark", {
        "bg": "#0d1117", "bg2": "#111723", "surface": "#1f2733", "surface_hover": "#2d3846", "card": "#161d29",
        "input_bg": "#0b0f16", "input_border": "#2a3442", "text2": "#9aa6b4"}),
    "mica": ("Mica koyu", "Mica dark", "dark", {
        "bg": "#202020", "bg2": "#202020", "surface": "#2b2b2b", "surface_hover": "#363636", "card": "#2b2b2b",
        "text": "#f3f3f3", "text2": "#a8a8a8", "text3": "#7c7c7c", "divider": "rgba(255,255,255,0.07)",
        "input_bg": "#1d1d1d", "input_border": "#3a3a3a", "selected": "rgba(255,255,255,0.09)",
        "hover": "rgba(255,255,255,0.06)", "pressed": "rgba(255,255,255,0.04)"}),
    "mocha": ("Sıcak koyu", "Mocha", "dark", {
        "bg": "#17130f", "bg2": "#1e1914", "surface": "#2c251e", "surface_hover": "#3d342a", "card": "#241e18",
        "input_bg": "#120f0c", "input_border": "#3a3128", "text2": "#b0a594"}),
    "white": ("Beyaz", "White", "light", {}),
    "light_gray": ("Açık gri", "Light gray", "light", {
        "bg": "#f1f1f3", "bg2": "#e9e9ec", "surface": "#e2e2e6", "surface_hover": "#d5d5da", "card": "#fafafa"}),
    "mica_light": ("Mica açık", "Mica light", "light", {
        "bg": "#f3f3f3", "bg2": "#f3f3f3", "surface": "#fbfbfb", "surface_hover": "#eaeaea", "card": "#fbfbfb",
        "text": "#1b1b1b", "text2": "#5d5d5d", "text3": "#8a8a8a", "divider": "rgba(0,0,0,0.07)",
        "input_bg": "#ffffff", "input_border": "#e1e1e1", "hover": "rgba(0,0,0,0.045)",
        "pressed": "rgba(0,0,0,0.025)", "selected": "rgba(0,0,0,0.06)"}),
    "cream": ("Krem", "Cream", "light", {
        "bg": "#faf6ef", "bg2": "#f3eee4", "surface": "#ece5d8", "surface_hover": "#e0d7c6", "card": "#fffdf8",
        "input_bg": "#fffdf8", "text2": "#6b6258"}),
    "ice": ("Buz mavisi", "Ice blue", "light", {
        "bg": "#f3f7fb", "bg2": "#e9f0f7", "surface": "#e1e9f2", "surface_hover": "#d3deea", "text2": "#56657a"}),
    "mint": ("Nane", "Mint", "light", {
        "bg": "#f2f8f4", "bg2": "#e7f2eb", "surface": "#dcebe2", "surface_hover": "#cde0d4", "text2": "#56695e"}),
}
_LEGACY = {"dark": "mica", "light": "mica_light"}


def current_variant() -> str:
    v = prefs.get("theme", "mica")
    v = _LEGACY.get(v, v)
    return v if v in VARIANTS else "mica"


def current_name() -> str:
    """Tema ailesi: "dark" veya "light"."""
    return VARIANTS[current_variant()][2]


def variant_label(v):
    name = VARIANTS[v]
    return name[0] if prefs.get("language", "tr") == "tr" else name[1]


def pal() -> dict:
    v = VARIANTS[current_variant()]
    d = dict(PALETTES[v[2]])
    d.update(v[3])
    return d


def color(role: str) -> str:
    if role == "accent":
        return accent()
    if role == "white":
        return "#ffffff"
    return pal().get(role, role)


def media_bg() -> str:
    """Görsel / 3D görüntüleyicinin zemini: Fluent stilde pencereyle çizgisiz tek parça zemin,
    diğer koyu temalarda video gibi siyah, açık temalarda temanın ikinci zemini."""
    if fluent_style():
        return color("bg")          # Fotoğraflar uygulaması gibi: pencereyle birebir aynı zemin, çizgisiz
    return "#000000" if is_dark() else color("bg2")


def dock_bg() -> str:
    """Videonun altına sabitlenen kontrol çubuğunun zemini (simgeleri beyaz: açık temada da koyu kalır)."""
    return color("bg") if is_dark() else "#202020"


def is_dark() -> bool:
    return qcolor("bg").lightness() < 128


def qcolor(role: str):
    """Rol adını (veya #hex / rgba(...) metnini) QColor'a çevirir."""
    from PyQt6.QtGui import QColor
    c = color(role)
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+))?\s*\)", c)
    if m:
        r, g, b = (int(m.group(i)) for i in (1, 2, 3))
        a = float(m.group(4)) if m.group(4) is not None else 1.0
        return QColor(r, g, b, int(round(a * 255 if a <= 1 else a)))
    return QColor(c)


def tinted_logo(height: int, dpr: float = 1.0):
    """Logoyu tema metin rengine boyar (aydınlık temada görünür olsun diye)."""
    from PyQt6.QtGui import QPixmap, QPainter
    from PyQt6.QtCore import Qt
    from .config import asset
    pm = QPixmap(asset("logo.png"))
    if pm.isNull():
        return pm
    pm = pm.scaledToHeight(int(height * dpr), Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(pm.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pm)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), qcolor("text"))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


def mac_style() -> bool:
    """Mac görünümü (Tercihler › Görünüm › Arayüz stili)."""
    return prefs.get("ui_style", "fluent") == "mac"


def fluent_style() -> bool:
    """Windows 11 görünümü (Microsoft Fotoğraflar / Medya Oynatıcısı gibi; varsayılan)."""
    return prefs.get("ui_style", "fluent") == "fluent"


def compact_style() -> bool:
    """Mac ve Windows 11 görünümlerinin ortak düzeni: ince üst çubuk, kenara yaslı yan panel, durum çubuğu."""
    return prefs.get("ui_style", "fluent") in ("mac", "fluent")


def _shade(hex_color, amount):
    """#rrggbb rengini açar (amount > 0) ya da koyulaştırır (amount < 0); amount 0..1."""
    from PyQt6.QtGui import QColor
    c = QColor(hex_color)
    if not c.isValid():
        return hex_color
    t_ = 255 if amount > 0 else 0
    a = abs(amount)
    return "#%02x%02x%02x" % tuple(int(v + (t_ - v) * a) for v in (c.red(), c.green(), c.blue()))


def side_bg() -> str:
    """Mac görünümünde yan panelin (kenar çubuğu) zemini: pencereden bir ton farklı."""
    c = pal()
    if fluent_style():          # Windows 11 "katman" rengi: Mica zeminden bir tık açık
        return _shade(c["bg"], 0.03) if current_name() == "dark" else _shade(c["bg"], 0.6)
    return _shade(c["bg"], 0.07) if current_name() == "dark" else _shade(c["bg"], -0.035)


def mac_stylesheet(c) -> str:
    dark = current_name() == "dark"
    side = side_bg()
    return f"""
#TitleBar {{ background: {c['bg']}; border-bottom: 1px solid {c['divider']}; }}
#Wordmark {{ font-size: 15px; font-weight: 600; letter-spacing: -0.2px; }}
QToolButton#IconBtn, QPushButton#IconBtn {{ border-radius: 7px; }}
#Sidebar {{ background: {side}; border-left: 1px solid {c['divider']}; }}
#SectionTitle {{ font-size: 13px; font-weight: 600; }}
#VideoTitle {{ font-size: 17px; font-weight: 600; }}
#DescBox {{ border-radius: 10px; }}
#SearchBox {{
    border-radius: 8px; border: 1px solid {c['input_border']}; padding: 0px 10px; font-size: 13px;
    background: {c['surface'] if dark else _shade(c['bg'], -0.05)};
}}
#SearchBox:focus {{ border: 1px solid {accent()}; }}
QPushButton#Chip {{ border-radius: 6px; padding: 4px 10px; font-size: 12px; }}
#ChipRow {{ background: {c['surface'] if dark else _shade(side, -0.06)}; border-radius: 8px; }}
#ChipRow QPushButton#Chip {{ background: transparent; color: {c['text']}; padding: 3px 11px; font-weight: 500; }}
#ChipRow QPushButton#Chip:hover {{ background: {c['hover']}; }}
#ChipRow QPushButton#Chip:checked {{
    background: {_shade(c['surface'], 0.16) if dark else '#ffffff'}; color: {c['text']};
    border: 1px solid {c['divider']};
}}
#StatusBar {{ background: {side}; border-top: 1px solid {c['divider']}; }}
QLabel#StatusText {{ color: {c['text2']}; font-size: 11px; }}
#InfoBar QPushButton#Pill {{ background: transparent; }}
#InfoBar QPushButton#Pill:hover {{ background: {c['hover']}; }}
#InfoBar QPushButton#Pill:pressed {{ background: {c['pressed']}; }}
QPushButton#Pill {{ border-radius: 7px; padding: 0px 12px; height: 30px; }}
QPushButton#Primary, QPushButton#Accent {{ border-radius: 7px; padding: 0px 14px; height: 30px; font-size: 13px; }}
QPushButton#Flat {{ border-radius: 7px; height: 30px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ border-radius: 6px; padding: 4px 8px; }}
QCheckBox::indicator {{ border-radius: 4px; border: 1px solid {c['text3']}; width: 14px; height: 14px; }}
QMenu {{ border-radius: 9px; padding: 5px 0px; }}
QMenu::item {{ padding: 4px 30px 4px 10px; margin: 0px 5px; border-radius: 5px; }}
QMenu::item:selected {{ background: {c['selected']}; }}
QMenu::separator {{ margin: 5px 10px; }}
QScrollBar:vertical {{ width: 8px; }}
QScrollBar::handle:vertical {{ border-radius: 3px; }}
QScrollBar:horizontal {{ height: 8px; }}
QTabBar::tab {{ padding: 5px 12px; border-radius: 6px; border: none; margin: 2px; font-weight: 500; }}
QTabBar::tab:selected {{ background: {c['surface']}; border: none; }}
"""


def fluent_stylesheet(c) -> str:
    """Windows 11 (Fluent): 4 px köşeler, çizgisiz tek parça zemin, dolgusuz minimal komut düğmeleri."""
    dark = current_name() == "dark"
    side = side_bg()
    stroke = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.06)"
    ctrl = "rgba(255,255,255,0.055)" if dark else "rgba(255,255,255,0.72)"
    ctrl_hover = "rgba(255,255,255,0.095)" if dark else "rgba(249,249,249,0.55)"
    ctrl_border = "rgba(255,255,255,0.08)" if dark else "rgba(0,0,0,0.08)"
    return f"""
* {{ font-size: 12px; }}
#TitleBar {{ background: {c['bg']}; border: none; }}
#Wordmark {{ font-size: 13px; font-weight: 600; letter-spacing: 0px; }}
#TitleFilename {{ font-size: 12px; font-weight: 400; color: {c['text']}; background: transparent; }}
QPushButton#FluentEditBtn {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: 4px; padding: 0px 10px; height: 28px; font-size: 12px; font-weight: 400;
}}
QPushButton#FluentEditBtn:hover {{ background: {ctrl_hover}; }}
QPushButton#FluentEditBtn:pressed {{ background: {c['pressed']}; }}
QPushButton#FluentSaveBtn {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: 5px; padding: 0px 12px; height: 30px; font-size: 12px; font-weight: 500;
}}
QPushButton#FluentSaveBtn:hover {{ background: {ctrl_hover}; }}
QPushButton#FluentSaveBtn:pressed {{ background: {c['pressed']}; }}
QPushButton#FluentSaveBtn:disabled {{ color: {c['text3']}; }}
QPushButton#FluentRevertBtn {{
    background: transparent; color: {c['text2']}; border: none;
    border-radius: 4px; padding: 0px 10px; height: 30px; font-size: 12px;
}}
QPushButton#FluentRevertBtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#FluentRevertBtn:disabled {{ color: {c['text3']}; background: transparent; }}
#EditCard {{
    background: {'#272727' if dark else '#fafafa'};
    border: 1px solid {stroke};
    border-radius: 10px;
}}
#ToolCard {{
    background: {'#2e2e2e' if dark else '#ffffff'};
    border: 1px solid {stroke};
    border-radius: 8px;
}}
QPushButton#ToolCardHead {{
    background: transparent; color: {c['text']}; border: none;
    border-radius: 6px; padding: 8px 10px; font-size: 12px; font-weight: 500; text-align: left;
}}
QPushButton#ToolCardHead:hover {{ background: {c['hover']}; }}
QPushButton#FilterTile {{
    background: transparent; color: {c['text2']}; border: none; border-radius: 6px; padding: 4px;
}}
QPushButton#FilterTile:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#FilterTile:checked {{ color: {c['text']}; font-weight: 600; }}
QPushButton#EditTabBtn {{
    background: transparent; color: {c['text2']}; border: none;
    border-radius: 6px; padding: 6px 4px; font-size: 11px; font-weight: 400;
}}
QPushButton#EditTabBtn:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#EditTabBtn:checked {{ color: {c['text']}; font-weight: 600; background: transparent; }}
QPushButton#RatioTile {{
    background: transparent; color: {c['text2']}; border: 1px solid transparent;
    border-radius: 6px; padding: 6px 2px; font-size: 11px; font-weight: 400;
}}
QPushButton#RatioTile:hover {{ background: {c['hover']}; color: {c['text']}; }}
QPushButton#RatioTile:checked {{
    background: {ctrl_hover}; color: {c['text']}; border: 1px solid {ctrl_border}; font-weight: 500;
}}
QToolButton#IconBtn, QPushButton#IconBtn {{ border-radius: 4px; }}
QToolButton#IconBtn:pressed, QPushButton#IconBtn:pressed {{ background: {c['pressed']}; }}
#Sidebar {{ background: {side}; border-left: 1px solid {stroke}; }}
#SectionTitle {{ font-size: 14px; font-weight: 600; }}
#VideoTitle {{ font-size: 16px; font-weight: 600; }}
#Secondary {{ font-size: 12px; }}
#DescBox {{ background: {c['card'] if dark else c['surface']}; border: 1px solid {stroke}; border-radius: 8px; }}
#SearchBox {{
    border-radius: 4px; border: 1px solid {ctrl_border}; border-bottom: 1px solid {c['text3']};
    padding: 0px 10px; font-size: 12px; background: {ctrl};
}}
#SearchBox:focus {{ border-bottom: 2px solid {accent()}; background: {c['input_bg']}; }}
QToolButton#SearchBtn {{ border-radius: 4px; background: transparent; border: none; }}
QPushButton#Chip {{
    border-radius: 4px; padding: 4px 11px; font-size: 12px; font-weight: 400;
    background: {ctrl}; border: 1px solid {ctrl_border};
}}
QPushButton#Chip:hover {{ background: {ctrl_hover}; }}
QPushButton#Chip:checked {{ background: {c['selected']}; color: {c['text']}; font-weight: 600; }}
#StatusBar {{ background: {c['bg']}; border: none; }}
QLabel#StatusText {{ color: {c['text2']}; font-size: 12px; }}
QPushButton#StatusZoomBtn {{
    background: {ctrl}; color: {c['text']}; border: 1px solid {ctrl_border};
    border-radius: 4px; padding: 0px 8px; height: 26px; font-size: 12px; font-weight: 400;
}}
QPushButton#StatusZoomBtn:hover {{ background: {ctrl_hover}; }}
QPushButton#StatusZoomBtn:pressed {{ background: {c['pressed']}; }}
QToolButton#StatusIconBtn, QPushButton#StatusIconBtn {{
    background: transparent; border: none; border-radius: 4px; padding: 0px;
}}
QToolButton#StatusIconBtn:hover, QPushButton#StatusIconBtn:hover {{ background: {c['hover']}; }}
QToolButton#StatusIconBtn:pressed, QPushButton#StatusIconBtn:pressed {{ background: {c['pressed']}; }}
QToolButton#StatusIconBtn:checked, QPushButton#StatusIconBtn:checked {{ background: {c['selected']}; }}
#InfoBar QPushButton#Pill {{ background: transparent; border: none; }}
#InfoBar QPushButton#Pill:hover {{ background: {c['hover']}; }}
#InfoBar QPushButton#Pill:pressed {{ background: {c['pressed']}; }}
QPushButton#Pill {{
    border-radius: 4px; padding: 0px 11px; height: 32px; font-size: 12px; font-weight: 400;
    background: {ctrl}; border: 1px solid {ctrl_border};
}}
QPushButton#Pill:hover {{ background: {ctrl_hover}; }}
QPushButton#Primary, QPushButton#Accent {{
    border-radius: 4px; padding: 0px 14px; height: 32px; font-size: 12px; font-weight: 600;
    background: {c['button_bg']}; color: {c['button_fg']};
}}
QPushButton#Primary:hover, QPushButton#Accent:hover {{
    background: {'#d9d9d9' if dark else '#272727'};
}}
QPushButton#Flat {{ border-radius: 4px; height: 32px; font-weight: 400; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    border-radius: 4px; padding: 4px 9px; background: {ctrl}; border: 1px solid {ctrl_border};
    border-bottom: 1px solid {c['text3']};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-bottom: 2px solid {accent()}; background: {c['input_bg']};
}}
QComboBox:hover {{ background: {ctrl_hover}; }}
QComboBox QAbstractItemView {{ border-radius: 8px; }}
QCheckBox::indicator {{ border-radius: 4px; border: 1px solid {c['text3']}; width: 16px; height: 16px; }}
QCheckBox::indicator:checked {{ background: {accent()}; border-color: {accent()}; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['text3']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent()}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {accent()}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
    border: none;
}}
QMenu {{ border-radius: 8px; padding: 4px 0px; border: 1px solid {stroke}; }}
QMenu::item {{ padding: 6px 30px 6px 10px; margin: 0px 4px; border-radius: 4px; font-size: 12px; }}
QMenu::item:selected {{ background: {c['selected']}; }}
QMenu::separator {{ margin: 4px 0px; }}
QScrollBar:vertical {{ width: 6px; }}
QScrollBar::handle:vertical {{ border-radius: 3px; margin: 1px; }}
QScrollBar:horizontal {{ height: 6px; }}
QTabBar::tab {{ padding: 6px 12px; font-weight: 400; color: {c['text2']}; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ color: {c['text']}; font-weight: 600; border-bottom: 3px solid {accent()}; }}
QProgressBar {{ border-radius: 2px; height: 4px; }}
QProgressBar::chunk {{ border-radius: 2px; }}
"""


def stylesheet() -> str:
    c = pal()
    extra = mac_stylesheet(c) if mac_style() else fluent_stylesheet(c) if fluent_style() else ""
    return _base_stylesheet(c) + extra


def _base_stylesheet(c) -> str:
    return f"""
* {{
    font-family: "Segoe UI Variable Text";
    font-size: 13px;
    outline: none;
}}
QMainWindow, #Root, #MainArea, #HomeView, #InfoBar, QDialog#ThemedDialog {{
    background: {c['bg']};
    color: {c['text']};
}}
QWidget {{ color: {c['text']}; }}
QToolTip {{
    background: rgba(97,97,97,0.92);
    color: #ffffff;
    border: none;
    padding: 5px 8px;
    border-radius: 4px;
    font-size: 12px;
}}
#TitleBar {{ background: {c['bg']}; }}
#Wordmark {{ font-size: 19px; font-weight: 700; letter-spacing: -0.6px; color: {c['text']}; }}

QToolButton#IconBtn, QPushButton#IconBtn {{
    background: transparent; border: none; border-radius: 18px; padding: 0px;
}}
QToolButton#IconBtn:hover, QPushButton#IconBtn:hover {{ background: {c['hover']}; }}
QToolButton#IconBtn:pressed, QPushButton#IconBtn:pressed {{ background: {c['pressed']}; }}
QToolButton#IconBtn:checked {{ background: {c['selected']}; }}
QToolButton#WinBtn {{ background: transparent; border: none; border-radius: 0px; }}
QToolButton#WinBtn:hover {{ background: {c['hover']}; }}
QToolButton#WinClose {{ background: transparent; border: none; border-radius: 0px; }}
QToolButton#WinClose:hover {{ background: #e81123; }}

/* YouTube arama kutusu */
#SearchBox {{
    background: {c['input_bg']};
    border: 1px solid {c['input_border']};
    border-right: none;
    border-top-left-radius: 20px; border-bottom-left-radius: 20px;
    padding: 0px 16px; font-size: 14px; color: {c['text']};
    selection-background-color: #3ea6ff;
}}
#SearchBox:focus {{ border: 1px solid #1c62b9; border-right: none; }}
QToolButton#SearchBtn {{
    background: {c['surface']};
    border: 1px solid {c['input_border']};
    border-top-right-radius: 20px; border-bottom-right-radius: 20px;
}}
QToolButton#SearchBtn:hover {{ background: {c['surface_hover']}; }}

/* Çipler (YouTube filtre butonları) */
QPushButton#Chip {{
    background: {c['surface']}; color: {c['text']}; border: none;
    border-radius: 8px; padding: 6px 12px; font-size: 13px; font-weight: 500;
}}
QPushButton#Chip:hover {{ background: {c['surface_hover']}; }}
QPushButton#Chip:checked {{ background: {c['chip_active_bg']}; color: {c['chip_active_fg']}; }}

/* Hap butonlar (Beğen / Paylaş satırı gibi) */
QPushButton#Pill {{
    background: {c['surface']}; color: {c['text']}; border: none;
    border-radius: 18px; padding: 0px 14px; height: 36px; font-size: 13px; font-weight: 500;
    text-align: left;
}}
QPushButton#Pill:hover {{ background: {c['surface_hover']}; }}
QPushButton#Pill:checked {{ background: rgba(62,166,255,0.22); color: {c['text']}; }}
QPushButton#Primary {{
    background: {c['button_bg']}; color: {c['button_fg']}; border: none;
    border-radius: 18px; padding: 0px 18px; height: 36px; font-size: 14px; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {'#d9d9d9' if current_name() == 'dark' else '#272727'}; }}
QPushButton#Primary:disabled {{ background: {c['surface']}; color: {c['text3']}; }}
QPushButton#Accent {{
    background: #3ea6ff; color: #0f0f0f; border: none; border-radius: 18px;
    padding: 0px 18px; height: 36px; font-size: 14px; font-weight: 600;
}}
QPushButton#Accent:hover {{ background: #65b8ff; }}
QPushButton#Flat {{
    background: transparent; color: {c['text']}; border: none; border-radius: 18px;
    padding: 0px 14px; height: 36px; font-weight: 500;
}}
QPushButton#Flat:hover {{ background: {c['hover']}; }}

#VideoTitle {{ font-size: 19px; font-weight: 700; color: {c['text']}; }}
#Secondary {{ color: {c['text2']}; font-size: 12px; }}
#SectionTitle {{ font-size: 16px; font-weight: 700; color: {c['text']}; }}
#DescBox {{ background: {c['surface']}; border-radius: 12px; }}
#DescText {{ color: {c['text']}; font-size: 13px; }}
#Divider {{ background: {c['divider']}; }}

/* Yan panel */
#Sidebar {{ background: {c['bg']}; }}
QListView#UpNext {{ background: transparent; border: none; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {c['input_bg']}; color: {c['text']};
    border: 1px solid {c['input_border']}; border-radius: 8px; padding: 5px 8px;
    selection-background-color: #3ea6ff;
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {c['card']}; color: {c['text']}; border: 1px solid {c['divider']};
    selection-background-color: {c['surface_hover']}; selection-color: {c['text']}; padding: 4px;
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 2px solid {c['text2']}; }}
QCheckBox::indicator:checked {{ background: #3ea6ff; border-color: #3ea6ff; }}

QSlider::groove:horizontal {{ height: 4px; background: {c['surface_hover']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['text']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['text']}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}

QProgressBar {{ background: {c['surface']}; border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent()}; border-radius: 3px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['scroll']}; border-radius: 4px; min-height: 30px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {c['text3']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {c['scroll']}; border-radius: 4px; min-width: 30px; margin: 2px; }}

QMenu {{
    background: {c['card']}; color: {c['text']}; border: 1px solid {c['divider']};
    border-radius: 12px; padding: 8px 0px;
}}
QMenu::item {{ padding: 8px 36px 8px 16px; font-size: 13px; }}
QMenu::item:selected {{ background: {c['hover']}; }}
QMenu::item:disabled {{ color: {c['text3']}; }}
QMenu::separator {{ height: 1px; background: {c['divider']}; margin: 6px 0px; }}
QMenu::icon {{ padding-left: 12px; }}

QTabBar::tab {{
    background: transparent; color: {c['text2']}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; font-weight: 600;
}}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['text']}; }}
QTabWidget::pane {{ border: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QPlainTextEdit, QTextEdit {{
    background: {c['bg2']}; color: {c['text']}; border: 1px solid {c['divider']}; border-radius: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px;
}}
"""


class ThemeManager(QObject):
    changed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._bindings = []  # (weakref(widget), callable)

    def apply(self, name: str = None):
        """name: tema çeşidi kimliği ya da "dark"/"light" (o ailenin son seçilen çeşidi)."""
        if name in ("dark", "light"):
            name = prefs.get(name + "_variant") or ("mica" if name == "dark" else "mica_light")
        if name in VARIANTS:
            prefs.set("theme", name)
            prefs.set(VARIANTS[name][2] + "_variant", name)
        app = QApplication.instance()
        if app:
            app.setStyleSheet(stylesheet())
        alive = []
        for ref, fn in self._bindings:
            w = ref()
            if w is None:
                continue
            try:
                fn(w)
                alive.append((ref, fn))
            except RuntimeError:
                pass
        self._bindings = alive
        self.changed.emit(current_name())

    def bind(self, widget, fn):
        """Tema her değiştiğinde fn(widget) çağrılır (ilk çağrı hemen yapılır)."""
        self._bindings.append((weakref.ref(widget), fn))
        fn(widget)

    def icon(self, button, name: str, role: str = "text", size: int = 20):
        """Butona temaya duyarlı ikon atar; tekrar çağrılırsa ikonu günceller."""
        button._ticon = (name, role, size)

        def _apply(b):
            n, r, s = b._ticon
            b.setIcon(icons.icon(n, color(r), s))
            b.setIconSize(QSize(s, s))

        if getattr(button, "_tbound", False):
            _apply(button)
        else:
            button._tbound = True
            self.bind(button, _apply)


theme = ThemeManager()
