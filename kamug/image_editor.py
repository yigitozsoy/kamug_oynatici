"""Görsel düzenleyici paneli (sağ tarafta açılır, önizleme ana alanda canlı görünür)."""
import copy
import os

from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QRectF, QThread, QSize
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QPixmap, QPainterPath
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QPushButton, QScrollArea,
                             QSpinBox, QFileDialog, QMessageBox, QGridLayout, QComboBox, QButtonGroup,
                             QStackedWidget, QApplication)

from . import icons, image_io, thumbs
from .config import prefs
from .i18n import t
from .theme import theme, color, qcolor, accent, fluent_style
from .widgets import IconButton, Chip, Pill, Divider, SwitchCheckBox

DEFAULT_STATE = dict(rot=0, flip_h=False, flip_v=False, crop=None, brightness=0, contrast=0, saturation=0,
                     sharpness=0, warmth=0, blur=0, vignette=0, filter="none", resize=None, bg=None, base=0,
                     strokes=[])
# base: düzenleyicinin temel görsel listesindeki sıra (0 = dosyanın kendisi). Büyütme ve nesne silme yeni bir temel
# görsel üretir, durum yalnızca sırasını tutar; böylece geri al / yinele bu işlemleri de kapsar.

FILTERS = ["none", "bw", "sepia", "vivid", "warm", "cool", "vintage", "dramatic", "invert", "fade"]
RATIOS = [("free", None), ("original", "orig"), ("1:1", 1.0), ("4:3", 4 / 3), ("3:2", 3 / 2), ("16:9", 16 / 9),
          ("9:16", 9 / 16), ("4:5", 4 / 5), ("21:9", 21 / 9)]


def render(img: Image.Image, st: dict, skip_crop=False, final=False, skip_strokes=False) -> Image.Image:
    """Düzenleme adımlarını sırayla uygular."""
    rot = st["rot"] % 360
    if rot == 90:
        img = img.transpose(Image.Transpose.ROTATE_270)
    elif rot == 180:
        img = img.transpose(Image.Transpose.ROTATE_180)
    elif rot == 270:
        img = img.transpose(Image.Transpose.ROTATE_90)
    if st["flip_h"]:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if st["flip_v"]:
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if st["crop"] and not skip_crop:
        x0, y0, x1, y1 = st["crop"]
        w, h = img.size
        box = (int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h)))
        if box[2] - box[0] >= 2 and box[3] - box[1] >= 2:
            img = img.crop(box)

    if st.get("bg"):
        b = st["bg"]
        if b.get("mode") == "ai" and not skip_crop:
            # BiRefNet: maske önizlemede arka planda hesaplanır (hazır değilse resim olduğu gibi kalır),
            # kaydederken hazır değilse burada hesaplanır
            from . import birefnet
            key = birefnet.mask_key(f'{b.get("src")}#{st.get("base", 0)}', st)
            m = birefnet.cached(key)
            if m is None and final:
                m = birefnet.compute(img, key)
            if m is not None:
                img = birefnet.apply_mask(img, m)
        elif b.get("mode") != "ai":
            from .bgremove import remove_background
            img = remove_background(img, b.get("color"), b.get("tol", 20), b.get("edge", True), b.get("feather", 6))

    alpha = None
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        alpha = img.getchannel("A")
    rgb = img.convert("RGB")

    if st["brightness"]:
        rgb = ImageEnhance.Brightness(rgb).enhance(1 + st["brightness"] / 100.0)
    if st["contrast"]:
        rgb = ImageEnhance.Contrast(rgb).enhance(1 + st["contrast"] / 100.0)
    if st["saturation"]:
        rgb = ImageEnhance.Color(rgb).enhance(1 + st["saturation"] / 100.0)
    if st["warmth"]:
        wv = st["warmth"] / 100.0
        r, g, b = rgb.split()
        r = r.point(lambda v: min(255, int(v * (1 + 0.18 * wv))))
        b = b.point(lambda v: min(255, int(v * (1 - 0.18 * wv))))
        rgb = Image.merge("RGB", (r, g, b))
    if st["sharpness"]:
        rgb = ImageEnhance.Sharpness(rgb).enhance(1 + st["sharpness"] / 40.0)
    if st["blur"]:
        radius = st["blur"] / 100.0 * max(rgb.size) / 120.0
        if radius > 0.2:
            rgb = rgb.filter(ImageFilter.GaussianBlur(radius))
    rgb = _apply_filter(rgb, st["filter"])
    if st["vignette"]:
        rgb = _vignette(rgb, st["vignette"] / 100.0)

    if alpha is not None:
        rgb = rgb.convert("RGBA")
        rgb.putalpha(alpha)
    if st.get("strokes") and not skip_strokes and not skip_crop:
        from PyQt6.QtGui import QImage
        from .markup import paint_strokes
        qi = image_io.pil_to_qimage(rgb).convertToFormat(QImage.Format.Format_RGBA8888)
        p = QPainter(qi)
        paint_strokes(p, st["strokes"], QRectF(0, 0, qi.width(), qi.height()))
        p.end()
        ptr = qi.constBits()
        ptr.setsize(qi.sizeInBytes())
        out_rgba = Image.frombytes("RGBA", (qi.width(), qi.height()), bytes(ptr), "raw", "RGBA", qi.bytesPerLine())
        rgb = out_rgba if alpha is not None else out_rgba.convert("RGB")
    if final and st["resize"]:
        tw, th = st["resize"]
        if tw > 0 and th > 0 and (tw, th) != rgb.size:
            rgb = rgb.resize((int(tw), int(th)), Image.Resampling.LANCZOS)
    return rgb


def _apply_filter(rgb, name):
    if name == "none":
        return rgb
    if name == "bw":
        return ImageOps.grayscale(rgb).convert("RGB")
    if name == "sepia":
        g = ImageOps.grayscale(rgb)
        return ImageOps.colorize(g, "#2b1d0e", "#f3e3c3", mid="#a67c52")
    if name == "vivid":
        rgb = ImageEnhance.Color(rgb).enhance(1.45)
        return ImageEnhance.Contrast(rgb).enhance(1.12)
    if name == "warm":
        r, g, b = rgb.split()
        return Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.1 + 8))), g, b.point(lambda v: int(v * 0.88))))
    if name == "cool":
        r, g, b = rgb.split()
        return Image.merge("RGB", (r.point(lambda v: int(v * 0.9)), g, b.point(lambda v: min(255, int(v * 1.1 + 8)))))
    if name == "vintage":
        rgb = ImageEnhance.Color(rgb).enhance(0.65)
        rgb = ImageEnhance.Contrast(rgb).enhance(0.88)
        r, g, b = rgb.split()
        rgb = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.06 + 14))), g.point(lambda v: min(255, v + 6)),
                                  b.point(lambda v: int(v * 0.85 + 10))))
        return _vignette(rgb, 0.35)
    if name == "dramatic":
        rgb = ImageEnhance.Contrast(rgb).enhance(1.4)
        rgb = ImageEnhance.Color(rgb).enhance(0.75)
        return _vignette(rgb, 0.4)
    if name == "invert":
        return ImageOps.invert(rgb)
    if name == "fade":
        rgb = ImageEnhance.Contrast(rgb).enhance(0.75)
        return rgb.point(lambda v: int(30 + v * 0.85))
    return rgb


def _vignette(rgb, strength):
    w, h = rgb.size
    small = Image.radial_gradient("L").resize((w, h), Image.Resampling.BILINEAR)
    mask = small.point(lambda v: int(255 - min(255, v * strength * 1.2)))
    black = Image.new("RGB", (w, h), (0, 0, 0))
    return Image.composite(rgb, black, mask)


_jobs = set()   # düzenleyici kapansa da iş bitene kadar QThread silinmesin


class _MaskJob(QThread):
    """BiRefNet maskesi (gerekirse önce indirme) arka planda."""
    progress = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, img, key, parent=None):
        super().__init__(parent)
        self.img, self.key = img, key
        self.cancel = False

    def run(self):
        from . import birefnet
        try:
            if birefnet.missing_downloads():
                def dl(name, a, b):
                    self.progress.emit(t("tr_downloading", name=name, a=f"{a / 1048576:.0f}",
                                         b=f"{b / 1048576:.0f}" if b else "?"))
                birefnet.download_all(dl, lambda: self.cancel)
                self.progress.emit(t("bg_ai_working"))
            birefnet.compute(self.img, self.key)
        except InterruptedError:
            self.failed.emit("cancelled")
            return
        except Exception as e:      # noqa: BLE001
            self.failed.emit(str(e) or e.__class__.__name__)
            return
        self.done.emit(self.key)


class _AiJob(QThread):
    """Önce eksik model / çalışma zamanını indirir, sonra fn(progress, cancelled) çalıştırır."""
    progress = pyqtSignal(str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, module, fn, parent=None):
        super().__init__(parent)
        self.module, self.fn, self.cancel = module, fn, False

    def run(self):
        try:
            if self.module.download_mb():
                def dl(name, a, b):
                    self.progress.emit(t("tr_downloading", name=name, a=f"{a / 1048576:.0f}",
                                         b=f"{b / 1048576:.0f}" if b else "?"))
                self.module.download_all(dl, lambda: self.cancel)
            res = self.fn(self.progress.emit, lambda: self.cancel)
            if self.cancel:
                self.failed.emit("cancelled")
            else:
                self.done.emit(res)
        except InterruptedError:
            self.failed.emit("cancelled")
        except Exception as e:      # noqa: BLE001
            self.failed.emit(str(e) or e.__class__.__name__)


class _Slider(QWidget):
    def __init__(self, label, lo, hi, on_change, on_press):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.lbl = QLabel(label)
        self.val = QLabel("0")
        self.val.setObjectName("Secondary")
        top.addWidget(self.lbl, 1)
        top.addWidget(self.val)
        lay.addLayout(top)
        self.s = QSlider(Qt.Orientation.Horizontal)
        self.s.setRange(lo, hi)
        self.s.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.s.valueChanged.connect(lambda v: (self.val.setText(f"{v:+d}" if lo < 0 else str(v)), on_change(v)))
        self.s.sliderPressed.connect(on_press)
        lay.addWidget(self.s)

    def set(self, v):
        self.s.blockSignals(True)
        self.s.setValue(int(v))
        self.s.blockSignals(False)
        self.val.setText(f"{int(v):+d}" if self.s.minimum() < 0 else str(int(v)))

    def mouseDoubleClickEvent(self, e):
        self.s.setValue(0)


class _EditTabBtn(QPushButton):
    """Fotoğraflar tarzı üst kategori sekmesi: üstte simge, altta ad, seçiliyken altta ince vurgu çizgisi."""

    def __init__(self, icon_name: str, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("EditTabBtn")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(58)
        self._icon_name = icon_name
        self._label = label
        theme.bind(self, lambda w: w.update())

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.isChecked()
        fg = color("text" if active else "text2")
        pm = icons.pixmap(self._icon_name, fg, 20)
        p.drawPixmap(int((self.width() - 20) / 2), 10, pm)
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(qcolor("text" if active else "text2"))
        p.drawText(QRectF(2, 33, self.width() - 4, 16), Qt.AlignmentFlag.AlignCenter, self._label)
        if active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent()))
            iw = 20
            p.drawRoundedRect(QRectF((self.width() - iw) / 2, self.height() - 4, iw, 2.5), 1.25, 1.25)
        p.end()


class _RatioTile(QPushButton):
    """En-boy oranı kutucuğu: orana göre çizilmiş ince dikdörtgen + altında ad."""

    def __init__(self, label: str, ratio, parent=None):
        super().__init__(parent)
        self.setObjectName("RatioTile")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(54)
        self._label = label
        self._ratio = ratio
        theme.bind(self, lambda w: w.update())

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.isChecked()
        fg = qcolor("text" if active else "text2")
        # Üstte oranı gösteren küçük dikdörtgen / simge
        cx, cy = self.width() / 2.0, 18.0
        if self._ratio is None:
            # Serbest: köşeli çerçeve
            p.setPen(QPen(fg, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = QRectF(cx - 8, cy - 8, 16, 16)
            p.drawRoundedRect(r, 2.5, 2.5)
            p.drawLine(int(cx - 4), int(cy), int(cx + 4), int(cy))
            p.drawLine(int(cx), int(cy - 4), int(cx), int(cy + 4))
        elif self._ratio == "orig":
            pm = icons.pixmap("image", color("text" if active else "text2"), 18)
            p.drawPixmap(int(cx - 9), int(cy - 9), pm)
        else:
            rval = float(self._ratio)
            if rval >= 1.0:
                rw = 18.0
                rh = max(7.0, rw / rval)
            else:
                rh = 18.0
                rw = max(7.0, rh * rval)
            p.setPen(QPen(fg, 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(cx - rw / 2, cy - rh / 2, rw, rh), 2.0, 2.0)
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QRectF(2, 32, self.width() - 4, 18), Qt.AlignmentFlag.AlignCenter, self._label)
        p.end()


class _ToolCard(QWidget):
    """Fotoğraflar tarzı açılır-kapanır yuvarlak kart: üstte simge + başlık + (i) + ok, altta kontroller."""
    toggled = pyqtSignal(bool)

    def __init__(self, icon_name: str, title: str, info_tip: str = "", expanded: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("ToolCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._expanded = expanded
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QWidget(self)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(2, 2, 6, 2)
        hl.setSpacing(4)
        self.btn_head = QPushButton("  " + title, head)
        self.btn_head.setObjectName("ToolCardHead")
        self.btn_head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_head.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.icon(self.btn_head, icon_name, "text", 17)
        self.btn_head.clicked.connect(self.toggle)
        hl.addWidget(self.btn_head, 1)
        if info_tip:
            bi = IconButton("info", info_tip, 26, 15)
            bi.setFixedSize(26, 26)
            hl.addWidget(bi)
        self.btn_chev = IconButton("expand_more", "", 26, 16)
        self.btn_chev.setFixedSize(26, 26)
        self.btn_chev.clicked.connect(self.toggle)
        hl.addWidget(self.btn_chev)
        outer.addWidget(head)

        self.sep = Divider()
        outer.addWidget(self.sep)
        self.content = QWidget(self)
        self.body_lay = QVBoxLayout(self.content)
        self.body_lay.setContentsMargins(10, 8, 10, 10)
        self.body_lay.setSpacing(8)
        outer.addWidget(self.content)
        self.set_expanded(expanded)

    def toggle(self):
        self.set_expanded(not self._expanded)
        self.toggled.emit(self._expanded)

    def set_expanded(self, on: bool):
        self._expanded = bool(on)
        self.sep.setVisible(self._expanded)
        self.content.setVisible(self._expanded)
        self.btn_chev.set_icon_name("expand_more" if not self._expanded else "chevron_right")


class _FilterTile(QPushButton):
    """Canlı küçük resim önizlemeli filtre kutucuğu (Fotoğraflar Stylize › Filters gibi)."""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("FilterTile")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(86)
        self._label = label
        self._pm = None
        theme.bind(self, lambda w: w.update())

    def set_preview(self, pm: QPixmap):
        self._pm = pm
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        active = self.isChecked()
        tw = min(self.width() - 10, 78)
        th = 54
        rx = (self.width() - tw) / 2.0
        ry = 4.0
        rect = QRectF(rx, ry, tw, th)
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        p.save()
        p.setClipPath(path)
        if self._pm is not None and not self._pm.isNull():
            p.drawPixmap(rect, self._pm, QRectF(self._pm.rect()))
        else:
            p.fillRect(rect, qcolor("surface"))
        p.restore()
        if active:
            p.setPen(QPen(QColor(accent()), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), 7, 7)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, 6, 6)
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.Weight.DemiBold if active else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(qcolor("text" if active else "text2"))
        p.drawText(QRectF(2, ry + th + 4, self.width() - 4, 20), Qt.AlignmentFlag.AlignCenter, self._label)
        p.end()


class ImageEditPanel(QWidget):
    closed = pyqtSignal()
    saved = pyqtSignal(str)
    state_changed = pyqtSignal()

    def __init__(self, win, item, viewer):
        super().__init__()
        self.setObjectName("MainArea" if fluent_style() else "Sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.win = win
        self.item = item
        self.viewer = viewer
        self.state = copy.deepcopy(DEFAULT_STATE)
        self.history = []
        self.redo_stack = []
        self.bases = []              # [(tam görsel, önizleme görseli)]; state["base"] sırası
        self.cropping = False
        self.comparing = False
        self._ai_job = None
        self._saving = False
        self._build()
        # Düzenleyici hangi yoldan kapanırsa kapansın (kaydet, kapat, hata) kırpma çerçevesi görüntüleyicide kalmasın
        self.closed.connect(self._leave_crop)
        self.viewer.stroke_committed.connect(self._on_stroke_committed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._render_preview)
        self._set_enabled(False)
        thumbs.run_async(image_io.open_pil, item.path, on_done=self._loaded, on_fail=self._load_failed)

    # ---------------------------------------------------------------- arayüz
    def _build(self):
        fluent = fluent_style()
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 12, 8) if fluent else root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        card = QWidget(self)
        card.setObjectName("EditCard" if fluent else "Sidebar")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root.addWidget(card, 1)

        outer = QVBoxLayout(card)
        outer.setContentsMargins(12, 8, 12, 10) if fluent else outer.setContentsMargins(8, 4, 8, 8)
        outer.setSpacing(6)

        # YouTube/Mac üst başlığı (Fluent'te bunlar doğrudan pencere üst çubuğunda)
        self._head_widget = QWidget(card)
        head = QHBoxLayout(self._head_widget)
        head.setContentsMargins(0, 0, 0, 0)
        title = QLabel(t("edit_image_title"))
        title.setObjectName("SectionTitle")
        head.addWidget(title, 1)
        self.btn_undo = IconButton("undo", t("undo") + " (Ctrl+Z)", 36, 20)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo = IconButton("redo", t("redo") + " (Ctrl+Y)", 36, 20)
        self.btn_redo.clicked.connect(self.redo)
        btn_close = IconButton("close", t("close"), 36, 20)
        btn_close.clicked.connect(self.request_close)
        self.btn_compare = IconButton("compare", t("compare_tip"), 36, 20, checkable=True)
        self.btn_compare.clicked.connect(self._toggle_compare)
        for b in (self.btn_compare, self.btn_undo, self.btn_redo, btn_close):
            head.addWidget(b)
        self._head_widget.setVisible(not fluent)
        outer.addWidget(self._head_widget)

        # 4 kategori sekmesi: Kırp | Ayarla | Yapay zekâ | Filtreler
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(2)
        self._tab_group = QButtonGroup(self)
        self._tab_btns = []
        for idx, (ic, lbl) in enumerate((
            ("crop", t("crop")),
            ("brightness", t("adjustments")),
            ("auto_fix", t("ai_tools")),
            ("palette", t("filters")),
        )):
            tb = _EditTabBtn(ic, lbl, card)
            self._tab_group.addButton(tb, idx)
            tb.clicked.connect(lambda _=False, i=idx: self._switch_tab(i))
            tab_row.addWidget(tb, 1)
            self._tab_btns.append(tb)
        self._tab_btns[0].setChecked(True)
        outer.addLayout(tab_row)
        outer.addWidget(Divider())

        self.tabs = QStackedWidget(card)
        self.body = self.tabs
        outer.addWidget(self.tabs, 1)

        def _make_page():
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            w = QWidget()
            l = QVBoxLayout(w)
            l.setContentsMargins(2, 8, 6, 8)
            l.setSpacing(10)
            sc.setWidget(w)
            self.tabs.addWidget(sc)
            return l

        # ---------------- Sekme 0: Kırp, Döndür, En-boy oranı, Boyutlandır
        lay0 = _make_page()
        lay0.addWidget(self._title(t("rotate")))
        row = QHBoxLayout()
        row.setSpacing(8)
        for name, tip, fn in (("rotate_left", t("rotate_left"), lambda: self._rotate(-90)),
                              ("rotate_fluent", t("rotate_right"), lambda: self._rotate(90)),
                              ("flip_h", t("flip_h"), lambda: self._flip("flip_h")),
                              ("flip_v", t("flip_v"), lambda: self._flip("flip_v"))):
            b = IconButton(name, tip, 42, 20)
            b.clicked.connect(fn)
            row.addWidget(b, 1)
        lay0.addLayout(row)

        # En-boy oranı (Fotoğraflar 3 sütunlu oran kutucukları)
        ar_head = QHBoxLayout()
        ar_head.addWidget(self._title(t("crop")), 1)
        self.btn_compare_inline = IconButton("compare", t("compare_tip"), 30, 17, checkable=True)
        self.btn_compare_inline.setFixedSize(30, 28)
        self.btn_compare_inline.clicked.connect(self._toggle_compare)
        self.btn_compare_inline.setVisible(fluent)
        ar_head.addWidget(self.btn_compare_inline)
        self.btn_crop = Pill("  " + t("crop"), "crop", checkable=True)
        self.btn_crop.setFixedHeight(28)
        self.btn_crop.clicked.connect(self._toggle_crop)
        ar_head.addWidget(self.btn_crop)
        lay0.addLayout(ar_head)

        grid = QGridLayout()
        grid.setSpacing(6)
        self.ratio_group = QButtonGroup(self)
        for n, (key, val) in enumerate(RATIOS):
            lbl = t("ratio_" + key) if key in ("free", "original") else key
            c = _RatioTile(lbl, val)
            self.ratio_group.addButton(c)
            c.clicked.connect(lambda _=False, v=val: self._set_ratio(v))
            if key == "free":
                c.setChecked(True)
            grid.addWidget(c, n // 3, n % 3)
        lay0.addLayout(grid)

        self.crop_box = QWidget()
        cb = QHBoxLayout(self.crop_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        cb.addStretch(1)
        b_cancel = QPushButton(t("cancel"))
        b_cancel.setObjectName("Flat")
        b_cancel.clicked.connect(lambda: self._end_crop(False))
        b_apply = QPushButton(t("apply"))
        b_apply.setObjectName("Accent")
        b_apply.clicked.connect(lambda: self._end_crop(True))
        cb.addWidget(b_cancel)
        cb.addWidget(b_apply)
        self.crop_box.hide()
        lay0.addWidget(self.crop_box)
        lay0.addWidget(Divider())

        # Boyutlandır
        lay0.addWidget(self._title(t("resize")))
        rrow = QHBoxLayout()
        self.sp_w = QSpinBox()
        self.sp_h = QSpinBox()
        for sp in (self.sp_w, self.sp_h):
            sp.setRange(1, 30000)
            sp.setFixedWidth(92)
        self.chk_lock = SwitchCheckBox(t("keep_ratio"))
        self.chk_lock.setChecked(True)
        rrow.addWidget(self.sp_w)
        rrow.addWidget(QLabel("×"))
        rrow.addWidget(self.sp_h)
        rrow.addStretch(1)
        lay0.addLayout(rrow)
        lay0.addWidget(self.chk_lock)
        prow = QHBoxLayout()
        prow.setSpacing(6)
        for pct in (25, 50, 75, 100):
            c = Chip(f"%{pct}", checkable=False)
            c.clicked.connect(lambda _=False, p=pct: self._resize_pct(p))
            prow.addWidget(c)
        prow.addStretch(1)
        lay0.addLayout(prow)
        self.sp_w.valueChanged.connect(lambda v: self._resize_changed("w", v))
        self.sp_h.valueChanged.connect(lambda v: self._resize_changed("h", v))
        lay0.addStretch(1)

        # ---------------- Sekme 1: Ayarlar (Parlaklık, Kontrast, ...)
        lay1 = _make_page()
        self.sliders = {}
        for key, lo, hi in (("brightness", -100, 100), ("contrast", -100, 100), ("saturation", -100, 100),
                            ("warmth", -100, 100), ("sharpness", -100, 100), ("blur", 0, 100), ("vignette", 0, 100)):
            s = _Slider(t(key), lo, hi, lambda v, k=key: self._set(k, v), self._push)
            self.sliders[key] = s
            lay1.addWidget(s)
        lay1.addStretch(1)

        # ---------------- Sekme 2: Yapay zekâ / Onar (Fotoğraflar tarzı açılır kartlar)
        lay2 = _make_page()

        # Kart 1: Nesne sil (fırça boyutu sürgüsü her zaman görünür, Fotoğraflar gibi)
        card_erase = _ToolCard("brush", t("erase_obj"), t("erase_tip"), expanded=True, parent=self)
        el = card_erase.body_lay
        self.sl_brush = _Slider(t("brush_size"), 6, 200, self._brush_size, lambda: None)
        self.sl_brush.set(int(prefs.get("erase_brush", 40)))
        el.addWidget(self.sl_brush)
        self.btn_erase = Pill("  " + t("erase_obj"), "brush", checkable=True)
        self.btn_erase.setToolTip(t("erase_tip"))
        self.btn_erase.clicked.connect(self._erase_toggle)
        el.addWidget(self.btn_erase)
        self.erase_box = QWidget()
        eb = QVBoxLayout(self.erase_box)
        eb.setContentsMargins(0, 0, 0, 0)
        eb.setSpacing(6)
        hint = QLabel(t("erase_hint"))
        hint.setObjectName("Secondary")
        hint.setWordWrap(True)
        eb.addWidget(hint)
        erow = QHBoxLayout()
        b_clear = QPushButton(t("erase_clear"))
        b_clear.setObjectName("Flat")
        b_clear.clicked.connect(lambda: self.viewer.clear_brush())
        b_done = QPushButton(t("close"))
        b_done.setObjectName("Flat")
        b_done.clicked.connect(lambda: self._erase_toggle(False))
        self.b_erase_apply = QPushButton(t("erase_apply"))
        self.b_erase_apply.setObjectName("Accent")
        self.b_erase_apply.clicked.connect(self._erase_apply)
        erow.addWidget(b_clear)
        erow.addStretch(1)
        erow.addWidget(b_done)
        erow.addWidget(self.b_erase_apply)
        eb.addLayout(erow)
        self.erase_box.hide()
        el.addWidget(self.erase_box)
        lay2.addWidget(card_erase)

        # Kart 2: Arka planı kaldır
        card_bg = _ToolCard("auto_fix", t("bg_remove"), t("bg_ai_note"), expanded=True, parent=self)
        bl = card_bg.body_lay
        self.chk_bg = SwitchCheckBox(t("bg_remove_on"))
        self.chk_bg.toggled.connect(self._bg_toggled)
        bl.addWidget(self.chk_bg)
        mrow = QHBoxLayout()
        mrow.setSpacing(6)
        self.bg_mode_group = QButtonGroup(self)
        self.bg_mode_btns = {}
        for m, key in (("ai", "bg_mode_ai"), ("color", "bg_mode_color")):
            c = Chip(t(key))
            c.setToolTip(t(key + "_tip"))
            self.bg_mode_group.addButton(c)
            c.clicked.connect(lambda _=False, m=m: self._bg_mode(m))
            self.bg_mode_btns[m] = c
            mrow.addWidget(c)
        mrow.addStretch(1)
        bl.addLayout(mrow)

        self.bg_ai_box = QWidget()
        ab = QVBoxLayout(self.bg_ai_box)
        ab.setContentsMargins(0, 0, 0, 0)
        ab.setSpacing(6)
        self.lbl_bgai = QLabel()
        self.lbl_bgai.setObjectName("Secondary")
        self.lbl_bgai.setWordWrap(True)
        ab.addWidget(self.lbl_bgai)
        bl.addWidget(self.bg_ai_box)

        self.bg_color_box = QWidget()
        lay_c = QVBoxLayout(self.bg_color_box)
        lay_c.setContentsMargins(0, 0, 0, 0)
        lay_c.setSpacing(8)
        brow = QHBoxLayout()
        self.lbl_bgcol = QLabel()
        self.lbl_bgcol.setFixedSize(26, 26)
        self.lbl_bgcol.setToolTip(t("bg_color"))
        b_auto = QPushButton(t("automatic"))
        b_auto.setObjectName("Pill")
        b_auto.setFixedHeight(30)
        b_auto.clicked.connect(lambda: self._bg_set(color=None))
        b_pick = IconButton("colorize", t("bg_pick"), 34, 20)
        b_pick.setToolTip(t("bg_pick"))
        b_pick.clicked.connect(self._bg_pick)
        brow.addWidget(self.lbl_bgcol)
        brow.addWidget(b_auto)
        brow.addWidget(b_pick)
        brow.addStretch(1)
        lay_c.addLayout(brow)
        self.sl_bgtol = _Slider(t("bg_tolerance"), 1, 60, lambda v: self._bg_set(tol=v), self._push)
        self.sl_bgtol.set(20)
        lay_c.addWidget(self.sl_bgtol)
        self.sl_bgfe = _Slider(t("bg_feather"), 0, 30, lambda v: self._bg_set(feather=v), self._push)
        self.sl_bgfe.set(6)
        lay_c.addWidget(self.sl_bgfe)
        self.chk_bgedge = SwitchCheckBox(t("bg_edge_only"))
        self.chk_bgedge.setChecked(True)
        self.chk_bgedge.setToolTip(t("bg_edge_only_tip"))
        self.chk_bgedge.toggled.connect(lambda v: self._bg_set(edge=v))
        lay_c.addWidget(self.chk_bgedge)
        note = QLabel(t("bg_note"))
        note.setObjectName("Secondary")
        note.setWordWrap(True)
        lay_c.addWidget(note)
        bl.addWidget(self.bg_color_box)
        self._bg_color_ui(None)
        self._bg_mode_ui(self._bg_default_mode())
        lay2.addWidget(card_bg)

        # Kart 3: Büyütme (Real-ESRGAN)
        card_up = _ToolCard("hd", t("ai_tools"), t("upscale_tip"), expanded=True, parent=self)
        ul = card_up.body_lay
        arow = QHBoxLayout()
        arow.setSpacing(6)
        self.btn_up2 = Pill("  " + t("upscale_n", n=2), "auto_fix")
        self.btn_up4 = Pill(t("upscale_n", n=4))
        self.btn_up2.setToolTip(t("upscale_tip"))
        self.btn_up4.setToolTip(t("upscale_tip"))
        self.btn_up2.clicked.connect(lambda: self._upscale(2))
        self.btn_up4.clicked.connect(lambda: self._upscale(4))
        arow.addWidget(self.btn_up2)
        arow.addWidget(self.btn_up4)
        arow.addStretch(1)
        ul.addLayout(arow)
        arow2 = QHBoxLayout()
        self.lbl_ai = QLabel(t("ai_tools_note"))
        self.lbl_ai.setObjectName("Secondary")
        self.lbl_ai.setWordWrap(True)
        arow2.addWidget(self.lbl_ai, 1)
        self.b_ai_cancel = QPushButton(t("cancel"))
        self.b_ai_cancel.setObjectName("Flat")
        self.b_ai_cancel.clicked.connect(self._ai_cancel)
        self.b_ai_cancel.hide()
        arow2.addWidget(self.b_ai_cancel)
        ul.addLayout(arow2)
        lay2.addWidget(card_up)
        lay2.addStretch(1)

        # ---------------- Sekme 3: Filtreler (canlı küçük resimli önizleme ızgarası)
        lay3 = _make_page()
        card_flt = _ToolCard("palette", t("filters"), "", expanded=True, parent=self)
        fgrid = QGridLayout()
        fgrid.setSpacing(6)
        self.filter_group = QButtonGroup(self)
        self.filter_btns = {}
        for n, f in enumerate(FILTERS):
            c = _FilterTile(t("flt_" + f))
            self.filter_group.addButton(c)
            c.clicked.connect(lambda _=False, f=f: self._set_filter(f))
            self.filter_btns[f] = c
            fgrid.addWidget(c, n // 3, n % 3)
        self.filter_btns["none"].setChecked(True)
        card_flt.body_lay.addLayout(fgrid)
        lay3.addWidget(card_flt)
        lay3.addStretch(1)

        # ---------------- Alt bilgi + biçim / kalite (+ YouTube/Mac kaydet düğmeleri)
        outer.addWidget(Divider())
        self.lbl_size = QLabel("")
        self.lbl_size.setObjectName("Secondary")
        outer.addWidget(self.lbl_size)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.b_reset = QPushButton(t("reset"))
        self.b_reset.setObjectName("Flat")
        self.b_reset.clicked.connect(self.reset)
        self.b_reset.setVisible(not fluent)
        foot.addWidget(self.b_reset)
        self.cmb_fmt = QComboBox()
        src_ext = os.path.splitext(self.item.path)[1].lower()
        self.cmb_fmt.addItem(t("keep_format") + (f" ({src_ext.strip('.').upper()})" if image_io.is_writable_ext(src_ext) else ""), None)
        for label, ext, _ in image_io.OUTPUT_FORMATS:
            self.cmb_fmt.addItem(label, ext)
        if not image_io.is_writable_ext(src_ext):
            self.cmb_fmt.setCurrentIndex(1)
        self.cmb_fmt.setToolTip(t("format"))
        self.cmb_fmt.currentIndexChanged.connect(self._fmt_changed)
        foot.addWidget(self.cmb_fmt, 1)
        self.cmb_q = QComboBox()
        for q in (100, 95, 92, 85, 75, 60):
            self.cmb_q.addItem(t("quality_n", n=q), q)
        self.cmb_q.setCurrentIndex(2)
        self.cmb_q.setToolTip(t("quality"))
        foot.addWidget(self.cmb_q)
        outer.addLayout(foot)

        self._foot2_widget = QWidget(card)
        foot2 = QHBoxLayout(self._foot2_widget)
        foot2.setContentsMargins(0, 0, 0, 0)
        foot2.setSpacing(6)
        self.b_saveas = QPushButton(t("save_as"))
        self.b_saveas.setObjectName("Pill")
        self.b_saveas.clicked.connect(self.save_as)
        self.b_save = QPushButton(t("save"))
        self.b_save.setObjectName("Primary")
        self.b_save.clicked.connect(self.save_overwrite)
        foot2.addStretch(1)
        foot2.addWidget(self.b_saveas)
        foot2.addWidget(self.b_save)
        self._foot2_widget.setVisible(not fluent)
        outer.addWidget(self._foot2_widget)

    def _switch_tab(self, idx: int):
        if idx != 0 and self.cropping:
            self._end_crop(True)
        if idx != 2 and self.viewer.brush_mode:
            self._erase_toggle(False)
        self.tabs.setCurrentIndex(idx)

    def _title(self, text):
        lbl = QLabel(text)
        lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        return lbl

    def _set_enabled(self, on):
        self.body.setEnabled(on)
        self.b_save.setEnabled(on)
        self.b_saveas.setEnabled(on)
        self.state_changed.emit()

    # ---------------------------------------------------------------- yükleme
    def _loaded(self, img):
        if getattr(img, "n_frames", 1) > 1:
            try:
                img.seek(0)
            except Exception:
                pass
        img.load()
        self.bases = [(img, self._make_proxy(img))]
        self._set_enabled(True)
        self._sync_resize_fields()
        self._fmt_changed()
        self._build_filter_thumbs()
        self._render_preview()

    def _build_filter_thumbs(self):
        """Her filtre kutucuğu için mevcut görselden canlı küçük resim önizlemesi üretir."""
        if self.proxy is None:
            return
        rgb = self.proxy.convert("RGB")
        # 120x84 oranına ortadan kırp (temiz karemsi önizleme)
        tw, th = 120, 84
        w, h = rgb.size
        s = max(tw / max(1, w), th / max(1, h))
        nw, nh = max(tw, int(round(w * s))), max(th, int(round(h * s)))
        small = rgb.resize((nw, nh), Image.Resampling.BILINEAR)
        x0, y0 = (nw - tw) // 2, (nh - th) // 2
        thumb = small.crop((x0, y0, x0 + tw, y0 + th))
        for f, btn in self.filter_btns.items():
            if hasattr(btn, "set_preview"):
                out = _apply_filter(thumb, f)
                btn.set_preview(QPixmap.fromImage(image_io.pil_to_qimage(out)))

    @staticmethod
    def _make_proxy(img):
        p = img.copy()
        p.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        return p

    @property
    def full(self):
        return self.bases[self.state.get("base", 0)][0] if self.bases else None

    @property
    def proxy(self):
        return self.bases[self.state.get("base", 0)][1] if self.bases else None

    def _add_base(self, img):
        """Yeni temel görsel: ileri yönde (yinelenebilecek) temeller atılır."""
        cur = self.state.get("base", 0)
        used = {h.get("base", 0) for h in self.history} | {cur}
        del self.bases[max(used) + 1:]
        self.bases.append((img, self._make_proxy(img)))
        self._push()
        self.state["base"] = len(self.bases) - 1

    def _load_failed(self, msg):
        QMessageBox.warning(self, t("edit_image_title"), t("cannot_open_image") + "\n" + msg)
        self.closed.emit()

    # ---------------------------------------------------------------- durum
    def dirty(self):
        return self.state != DEFAULT_STATE

    def _push(self):
        self.history.append(copy.deepcopy(self.state))
        self.redo_stack.clear()
        if len(self.history) > 60:
            self.history.pop(0)

    def undo(self):
        self.lbl_ai.setText(t("ai_tools_note"))
        if self.history:
            self.redo_stack.append(copy.deepcopy(self.state))
            self.state = self.history.pop()
            self._sync_controls()
            self._schedule()

    def redo(self):
        self.lbl_ai.setText(t("ai_tools_note"))
        if self.redo_stack:
            self.history.append(copy.deepcopy(self.state))
            self.state = self.redo_stack.pop()
            self._sync_controls()
            self._schedule()

    def reset(self):
        self._push()
        self.state = copy.deepcopy(DEFAULT_STATE)
        if self.cropping:
            self._end_crop(False)
        self._sync_controls()
        self._schedule()

    # ---------------------------------------------------------------- arka plan
    def _bg_color_ui(self, col):
        if col:
            self.lbl_bgcol.setStyleSheet(f"background: rgb{tuple(col)}; border: 1px solid #888; border-radius: 13px;")
            self.lbl_bgcol.setToolTip(t("bg_color") + f": #{col[0]:02X}{col[1]:02X}{col[2]:02X}")
        else:
            self.lbl_bgcol.setStyleSheet("border: 2px dashed #888; border-radius: 13px;")
            self.lbl_bgcol.setToolTip(t("bg_color") + ": " + t("automatic"))

    @staticmethod
    def _bg_default_mode():
        return "color" if prefs.get("bg_mode", "ai") == "color" else "ai"

    def _bg_cur_mode(self):
        return next((m for m, b in self.bg_mode_btns.items() if b.isChecked()), "ai")

    def _bg_mode_ui(self, mode):
        self.bg_mode_btns[mode].setChecked(True)
        self.bg_ai_box.setVisible(mode == "ai")
        self.bg_color_box.setVisible(mode != "ai")
        if mode == "ai":
            self._bg_ai_status()

    def _bg_new(self, mode):
        if mode == "ai":
            return {"mode": "ai", "src": self.item.path}
        return {"mode": "color", "color": None, "tol": self.sl_bgtol.s.value(), "feather": self.sl_bgfe.s.value(),
                "edge": self.chk_bgedge.isChecked()}

    def _bg_mode(self, mode):
        prefs.set("bg_mode", mode)
        self._bg_mode_ui(mode)
        bg = self.state.get("bg")
        if bg and bg.get("mode", "color") != mode:
            self._push()
            self.state["bg"] = self._bg_new(mode)
            if mode == "color":
                self._bg_color_ui(None)
            self._schedule()

    def _bg_toggled(self, on):
        self._push()
        if on:
            mode = self._bg_cur_mode()
            if mode == "ai" and not self._bg_ai_confirm():
                self.history.pop()
                self.chk_bg.blockSignals(True)
                self.chk_bg.setChecked(False)
                self.chk_bg.blockSignals(False)
                return
            self.state["bg"] = self._bg_new(mode)
        else:
            self.state["bg"] = None
        self._fmt_changed()
        self._schedule()

    # BiRefNet ----------------------------------------------------------
    def _bg_ai_confirm(self):
        """Model / çalışma zamanı eksikse indirme onayı ister."""
        from . import birefnet
        mb = birefnet.download_mb()
        if not mb:
            return True
        r = QMessageBox.question(self, t("bg_remove"), t("bg_ai_download_q", mb=mb))
        return r == QMessageBox.StandardButton.Yes

    def _bg_ai_key(self):
        from . import birefnet
        bg = self.state.get("bg")
        if not bg or bg.get("mode") != "ai" or self.proxy is None:
            return None
        return birefnet.mask_key(f'{bg.get("src")}#{self.state.get("base", 0)}', self.state)

    def _bg_ai_ensure(self):
        """Geçerli görünüm için maske yoksa arka planda hesaplatır."""
        from . import birefnet
        key = self._bg_ai_key()
        if key is None or birefnet.cached(key) is not None:
            return
        job = getattr(self, "_mask_job", None)
        if job is not None and job.isRunning():
            return      # bitince yeniden bakılır
        st = dict(DEFAULT_STATE, rot=self.state["rot"], flip_h=self.state["flip_h"], flip_v=self.state["flip_v"],
                  crop=self.state["crop"])
        base = render(self.proxy, st)
        self._mask_job = _MaskJob(base, key)
        _jobs.add(self._mask_job)
        self._mask_job.finished.connect(lambda j=self._mask_job: _jobs.discard(j))
        self._mask_job.progress.connect(self._bg_ai_progress)
        self._mask_job.done.connect(self._bg_ai_done)
        self._mask_job.failed.connect(self._bg_ai_failed)
        self._bg_ai_progress(t("bg_ai_working"))
        self._mask_job.start()

    def _bg_ai_progress(self, text):
        self.lbl_bgai.setText(text)

    def _bg_ai_done(self, key):
        self._bg_ai_status()
        self._schedule()

    def _bg_ai_failed(self, msg):
        self._bg_ai_status()
        if msg == "cancelled":
            return
        QMessageBox.warning(self, t("bg_remove"), t("bg_ai_failed") + "\n" + msg)
        bg = self.state.get("bg")
        if bg and bg.get("mode") == "ai":
            self.state["bg"] = None
            self.chk_bg.blockSignals(True)
            self.chk_bg.setChecked(False)
            self.chk_bg.blockSignals(False)
            self._fmt_changed()
            self._schedule()

    def _bg_ai_status(self):
        from . import birefnet
        txt = t("bg_ai_note")
        mb = birefnet.download_mb()
        if mb:
            txt += " " + t("bg_ai_first", mb=mb)
        elif birefnet.last_device:
            txt += " " + t("bg_ai_device_gpu" if birefnet.last_device == "gpu" else "bg_ai_device_cpu")
        self.lbl_bgai.setText(txt)

    def _bg_set(self, **kw):
        if "color" in kw:
            self._bg_color_ui(kw["color"])
        if not self.state.get("bg") or self.state["bg"].get("mode") == "ai":
            if "color" in kw:
                self._bg_mode_ui("color")
                prefs.set("bg_mode", "color")
                if self.state.get("bg"):
                    self.state["bg"] = self._bg_new("color")
                else:
                    self.chk_bg.setChecked(True)
                self.state["bg"]["color"] = kw["color"]
                self._schedule()
            return
        b = dict(self.state["bg"])
        b.update(kw)
        self.state["bg"] = b
        self._schedule()

    def _bg_pick(self):
        """Görsele tıklayarak arka plan rengini seç (damlalık)."""
        if self.proxy is None:
            return
        try:
            self.viewer.picked.disconnect()
        except TypeError:
            pass
        self.viewer.picked.connect(self._bg_picked)
        self.viewer.start_pick()
        self.win.osd(t("bg_pick_hint"))

    def _bg_picked(self, pt):
        st = dict(DEFAULT_STATE, rot=self.state["rot"], flip_h=self.state["flip_h"], flip_v=self.state["flip_v"],
                  crop=self.state["crop"])
        base = render(self.proxy, st).convert("RGB")
        x = int(max(0, min(base.width - 1, pt.x() * base.width / max(1, self.viewer._img_size()[0]))))
        y = int(max(0, min(base.height - 1, pt.y() * base.height / max(1, self.viewer._img_size()[1]))))
        col = base.getpixel((x, y))[:3]
        self._push()
        self._bg_set(color=list(col))

    def _sync_controls(self):
        for k, s in self.sliders.items():
            s.set(self.state[k])
        self.filter_btns.get(self.state["filter"], self.filter_btns["none"]).setChecked(True)
        bg = self.state.get("bg")
        self.chk_bg.blockSignals(True)
        self.chk_bg.setChecked(bool(bg))
        self.chk_bg.blockSignals(False)
        self._bg_color_ui(bg.get("color") if bg else None)
        if bg:
            self._bg_mode_ui(bg.get("mode", "color"))
        self._fmt_changed()
        self._sync_resize_fields()
        self.viewer.set_markup_strokes(self.state.get("strokes", []))

    def _set(self, key, v):
        self.state[key] = v
        self._schedule()

    def _set_filter(self, f):
        self._push()
        self.state["filter"] = f
        self._schedule()

    def _rotate(self, d):
        if self.cropping:
            self._end_crop(False)
        self._push()
        # Tek eksende çevrilmişse görsel yön tersine döner
        eff = d if self.state["flip_h"] == self.state["flip_v"] else -d
        self.state["rot"] = (self.state["rot"] + eff) % 360
        if self.state["crop"]:
            x0, y0, x1, y1 = self.state["crop"]
            if d == 90:
                self.state["crop"] = (1 - y1, x0, 1 - y0, x1)
            else:
                self.state["crop"] = (y0, 1 - x1, y1, 1 - x0)
        self._sync_resize_fields()
        self._schedule()

    def _flip(self, key):
        if self.cropping:
            self._end_crop(False)
        self._push()
        self.state[key] = not self.state[key]
        if self.state["crop"]:
            x0, y0, x1, y1 = self.state["crop"]
            self.state["crop"] = (1 - x1, y0, 1 - x0, y1) if key == "flip_h" else (x0, 1 - y1, x1, 1 - y0)
        self._schedule()

    # ---------------------------------------------------------------- kırpma
    def _toggle_crop(self):
        if self.cropping:
            self._end_crop(True)
        else:
            self._start_crop()

    def _start_crop(self):
        if self.proxy is None:
            return
        if self.comparing:
            self._toggle_compare(False)
        if self.viewer.brush_mode:
            self._erase_toggle(False)
        self.cropping = True
        self.btn_crop.setChecked(True)
        self.crop_box.show()
        base = render(self.proxy, self.state, skip_crop=True)
        self.viewer.set_image(image_io.pil_to_qimage(base))
        self.viewer.set_crop_mode(True)
        if self.state["crop"]:
            x0, y0, x1, y1 = self.state["crop"]
            w, h = base.size
            self.viewer.crop = QRectF(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h)
            self.viewer.update()
        btn = self.ratio_group.buttons()[0]
        btn.setChecked(True)

    def _set_ratio(self, v):
        if not self.cropping:
            self._start_crop()
        if v == "orig":
            base_w, base_h = self.viewer._img_size()
            v = base_w / base_h
        self.viewer.apply_ratio(v)

    def _end_crop(self, apply):
        if not self.cropping:
            return
        if apply:
            w, h = self.viewer._img_size()
            r = self.viewer.crop
            if r.width() >= 2 and r.height() >= 2 and not (r.width() >= w - 1 and r.height() >= h - 1):
                self._push()
                self.state["crop"] = (r.left() / w, r.top() / h, r.right() / w, r.bottom() / h)
            elif r.width() >= w - 1 and r.height() >= h - 1 and self.state["crop"]:
                self._push()
                self.state["crop"] = None
        self.cropping = False
        self.btn_crop.setChecked(False)
        self.crop_box.hide()
        self.viewer.set_crop_mode(False)
        self._sync_resize_fields()
        self._render_preview(reset_view=True)

    # ---------------------------------------------------------------- boyut
    def _output_size(self):
        if self.full is None:
            return 0, 0
        w, h = self.full.size
        if self.state["rot"] in (90, 270):
            w, h = h, w
        if self.state["crop"]:
            x0, y0, x1, y1 = self.state["crop"]
            w, h = int(round((x1 - x0) * w)), int(round((y1 - y0) * h))
        return max(1, w), max(1, h)

    def _sync_resize_fields(self):
        w, h = self._output_size()
        if self.state["resize"]:
            rw, rh = self.state["resize"]
        else:
            rw, rh = w, h
        for sp, v in ((self.sp_w, rw), (self.sp_h, rh)):
            sp.blockSignals(True)
            sp.setValue(int(v))
            sp.blockSignals(False)
        txt = f"{t('original')}: {self.full.size[0]}×{self.full.size[1]}  →  {rw}×{rh}" if self.full else ""
        self.lbl_size.setText(txt)

    def _resize_changed(self, which, v):
        w, h = self._output_size()
        if not w or not h:
            return
        rw, rh = self.sp_w.value(), self.sp_h.value()
        if self.chk_lock.isChecked():
            if which == "w":
                rh = max(1, int(round(v * h / w)))
            else:
                rw = max(1, int(round(v * w / h)))
        self.state["resize"] = None if (rw, rh) == (w, h) else (rw, rh)
        self._sync_resize_fields()

    def _resize_pct(self, p):
        w, h = self._output_size()
        rw, rh = max(1, w * p // 100), max(1, h * p // 100)
        self.state["resize"] = None if p == 100 else (rw, rh)
        self._sync_resize_fields()

    # ---------------------------------------------------------------- önce / sonra
    def _toggle_compare(self, on=None):
        if not isinstance(on, bool):              # düğmeden clicked(checked) yeni durumu verir
            on = not self.comparing
        if on and self.cropping:
            self._end_crop(True)
        if on and self.viewer.brush_mode:
            self._erase_toggle(False)
        self.comparing = on
        self.btn_compare.setChecked(on)
        if hasattr(self, "btn_compare_inline"):
            self.btn_compare_inline.setChecked(on)
        if on:
            self.viewer.compare_labels = (t("before"), t("after"))
            self.viewer.compare_x = 0.5
            self._render_preview()
        else:
            self.viewer.set_compare(None)
        self.state_changed.emit()

    def _compare_update(self, out):
        """Sol taraf: dosyanın aslı, yalnızca döndürme / çevirme / kırpma uygulanmış (aynı kadraj)."""
        st = dict(DEFAULT_STATE, rot=self.state["rot"], flip_h=self.state["flip_h"], flip_v=self.state["flip_v"],
                  crop=self.state["crop"])
        before = render(self.bases[0][1], st)
        if before.size != out.size:
            before = before.resize(out.size, Image.Resampling.LANCZOS)
        self.viewer.set_compare(image_io.pil_to_qimage(before))

    # ---------------------------------------------------------------- yapay zekâ araçları
    def _ai_busy(self):
        return self._ai_job is not None and self._ai_job.isRunning()

    def _ai_confirm(self, module, title):
        mb = module.download_mb()
        if not mb:
            return True
        r = QMessageBox.question(self, title, t("ai_download_q", mb=mb))
        return r == QMessageBox.StandardButton.Yes

    def _ai_start(self, module, fn, on_done, working):
        """module: indirilecek dosyaları olan modül (upscale / inpaint); fn(progress, cancelled) → PIL görseli."""
        job = _AiJob(module, fn)
        self._ai_job = job
        _jobs.add(job)
        job.finished.connect(lambda j=job: _jobs.discard(j))
        job.progress.connect(self.lbl_ai.setText)
        job.done.connect(on_done)
        job.failed.connect(self._ai_failed)
        self.lbl_ai.setText(working)
        self.b_ai_cancel.show()
        for b in (self.btn_up2, self.btn_up4, self.b_erase_apply, self.b_save, self.b_saveas):
            b.setEnabled(False)
        job.start()

    def _ai_finish(self):
        self.b_ai_cancel.hide()
        for b in (self.btn_up2, self.btn_up4, self.b_erase_apply, self.b_save, self.b_saveas):
            b.setEnabled(True)

    def _ai_failed(self, msg):
        self._ai_finish()
        self.lbl_ai.setText(t("ai_tools_note"))
        if msg != "cancelled":
            QMessageBox.warning(self, t("ai_tools"), t("ai_failed") + "\n" + msg)

    def _ai_cancel(self):
        if self._ai_busy():
            self._ai_job.cancel = True

    def _upscale(self, factor):
        from . import upscale
        if self.full is None or self._ai_busy():
            return
        if not self._ai_confirm(upscale, t("upscale_n", n=factor)):
            return
        self._end_crop(True)
        full = self.full

        def fn(progress, cancelled):
            return upscale.upscale(full, factor, lambda a, b: progress(t("upscale_progress", p=a * 100 // b)),
                                   cancelled)

        def done(img):
            self._ai_finish()
            self._add_base(img)
            self.state["resize"] = None
            self.lbl_ai.setText(t("upscale_done", w=img.size[0], h=img.size[1]) + self._ai_device())
            self._render_preview(reset_view=True)
        self._ai_start(upscale, fn, done, t("upscale_progress", p=0))

    @staticmethod
    def _ai_device():
        from . import onnx_rt
        if not onnx_rt.last_device:
            return ""
        return " · " + t("bg_ai_device_gpu" if onnx_rt.last_device == "gpu" else "bg_ai_device_cpu")

    def _brush_size(self, v):
        self.viewer.brush_size = v
        prefs.set("erase_brush", v)
        self.viewer.update()

    def _erase_toggle(self, on=None):
        from . import inpaint
        if not isinstance(on, bool):
            on = self.btn_erase.isChecked()
        if on and (self.proxy is None or not self._ai_confirm(inpaint, t("erase_obj"))):
            on = False
        if on:
            self._end_crop(True)
            if self.comparing:
                self._toggle_compare(False)
            self._render_preview()
            self.viewer.brush_size = self.sl_brush.s.value()
            self.viewer.set_brush_mode(True)
        else:
            self.viewer.set_brush_mode(False)
        self.btn_erase.setChecked(on)
        self.erase_box.setVisible(on)

    def _brush_to_base(self):
        """Görüntüleyicide (döndürülmüş / kırpılmış önizlemede) boyanan maske → temel görsel koordinatları."""
        import numpy as np
        q = self.viewer.brush_mask
        ptr = q.constBits()
        ptr.setsize(q.sizeInBytes())
        arr = np.frombuffer(ptr, np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width()]
        m = Image.fromarray(arr.copy(), "L")
        st = self.state
        rot = st["rot"] % 360
        pw, ph = self.proxy.size
        gw, gh = (pw, ph) if rot in (0, 180) else (ph, pw)
        box = None
        if st["crop"]:
            x0, y0, x1, y1 = st["crop"]
            box = (int(round(x0 * gw)), int(round(y0 * gh)), int(round(x1 * gw)), int(round(y1 * gh)))
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:
                box = None
        if box:
            canvas = Image.new("L", (gw, gh), 0)
            canvas.paste(m.resize((box[2] - box[0], box[3] - box[1]), Image.Resampling.BILINEAR), box[:2])
            m = canvas
        else:
            m = m.resize((gw, gh), Image.Resampling.BILINEAR)
        if st["flip_v"]:
            m = m.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        if st["flip_h"]:
            m = m.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if rot == 90:
            m = m.transpose(Image.Transpose.ROTATE_90)
        elif rot == 180:
            m = m.transpose(Image.Transpose.ROTATE_180)
        elif rot == 270:
            m = m.transpose(Image.Transpose.ROTATE_270)
        return m.resize(self.full.size, Image.Resampling.BILINEAR)

    def _erase_apply(self):
        from . import inpaint
        if self.full is None or self._ai_busy():
            return
        if self.viewer.brush_empty():
            self.win.osd(t("erase_empty"))
            return
        mask = self._brush_to_base()
        full = self.full

        def fn(progress, cancelled):
            return inpaint.erase(full, mask)

        def done(img):
            self._ai_finish()
            self._add_base(img)
            self.lbl_ai.setText(t("erase_done") + self._ai_device())
            self._render_preview()
            if self.btn_erase.isChecked():
                self.viewer.set_brush_mode(True)        # yeni maske (boyut değişmiş olabilir), silmeye devam
        self._ai_start(inpaint, fn, done, t("erase_working"))

    # ---------------------------------------------------------------- önizleme
    def _schedule(self):
        if not self.cropping:
            self._timer.start()

    def _render_preview(self, reset_view=False):
        if self.proxy is None or self.cropping:
            return
        out = render(self.proxy, self.state, skip_strokes=True)
        if self.comparing:
            self._compare_update(out)
        self._bg_ai_ensure()
        self.viewer.set_markup_strokes(self.state.get("strokes", []))
        self.viewer.set_image(image_io.pil_to_qimage(out), keep_view=not reset_view)
        self.btn_undo.setEnabled(bool(self.history))
        self.btn_redo.setEnabled(bool(self.redo_stack))
        self._sync_resize_fields()
        self.state_changed.emit()

    # ---------------------------------------------------------------- kaydet
    def _target_ext(self):
        ext = self.cmb_fmt.currentData()
        src = os.path.splitext(self.item.path)[1].lower()
        if self.state.get("bg") and (ext or src) in (".jpg", ".jpeg", ".jpe", ".jfif", ".bmp"):
            return ".png"  # saydamlık için
        if ext is None:
            return src if image_io.is_writable_ext(src) else ".png"
        if ext == ".jpg" and src in (".jpg", ".jpeg", ".jpe", ".jfif"):
            return src
        if ext == ".tif" and src == ".tiff":
            return src
        return ext

    def _fmt_changed(self, *_):
        lossy = {e for _, e, l in image_io.OUTPUT_FORMATS if l}
        self.cmb_q.setEnabled(self._target_ext() in lossy | {".jpeg", ".jpe", ".jfif"})
        same = self._target_ext() == os.path.splitext(self.item.path)[1].lower()
        self.b_save.setText(t("save") if same else t("convert_save"))

    # ---------------------------------------------------------------- çizim (Markup)
    def toggle_markup(self, on=None):
        if not isinstance(on, bool):
            on = not self.viewer.markup_mode
        if on:
            if self.cropping:
                self._end_crop(True)
            if self.comparing:
                self._toggle_compare(False)
            if self.viewer.brush_mode:
                self._erase_toggle(False)
        self.viewer.set_markup_mode(on)
        self.win.titlebar.set_markup_mode(on)
        self.state_changed.emit()

    def set_markup_tool(self, tool: str, col: str, size: int, style: str):
        self.viewer.set_markup_tool(tool, col, size, style)

    def clear_markup(self):
        if not self.state.get("strokes"):
            return
        self._push()
        self.state["strokes"] = []
        self.viewer.set_markup_strokes([])
        self.state_changed.emit()

    def _on_stroke_committed(self, strokes: list):
        self._push()
        self.state["strokes"] = copy.deepcopy(strokes)
        self.btn_undo.setEnabled(bool(self.history))
        self.btn_redo.setEnabled(bool(self.redo_stack))
        self.state_changed.emit()

    def _leave_crop(self):
        self.cropping = False
        self.viewer.set_crop_mode(False)
        self.viewer.set_compare(None)            # kapanınca görüntüleyicide karşılaştırma / fırça / çizim kalmasın
        self.viewer.set_markup_mode(False)
        self.viewer.set_markup_strokes([])
        try:
            self.viewer.stroke_committed.disconnect(self._on_stroke_committed)
        except TypeError:
            pass
        if self.viewer.brush_mode:
            self.viewer.set_brush_mode(False)
        self._ai_cancel()

    def save_overwrite(self):
        self._end_crop(True)   # açık kırpma çerçevesi, kaydedilen resme uygulanır
        ext = self._target_ext()
        base, src = os.path.splitext(self.item.path)
        if ext == src.lower():
            r = QMessageBox.question(self, t("save"), t("confirm_overwrite", name=self.item.name))
            if r == QMessageBox.StandardButton.Yes:
                self._save(self.item.path)
            return
        # Biçim değişti: orijinal korunur, yanına yeni uzantıyla kaydedilir
        target = base + ext
        msg = t("convert_confirm", name=os.path.basename(target))
        if os.path.exists(target):
            msg += "\n\n" + t("file_exists_overwrite")
        r = QMessageBox.question(self, t("convert_save"), msg)
        if r == QMessageBox.StandardButton.Yes:
            self._save(target)

    def copy_image(self):
        """Düzenlenmiş görseli panoya kopyalar."""
        if self.full is None:
            return
        self._end_crop(True)
        out = render(self.full, self.state, final=True)
        QApplication.clipboard().setImage(image_io.pil_to_qimage(out))
        self.win.osd(t("copied"))

    def save_as(self):
        self._end_crop(True)
        base, _ = os.path.splitext(self.item.path)
        ext = self._target_ext()
        default = base + "_" + t("edited_suffix") + ext
        path, chosen = QFileDialog.getSaveFileName(self, t("save_as"), default, image_io.file_filter(
            ".jpg" if ext in (".jpeg", ".jpe", ".jfif") else (".tif" if ext == ".tiff" else ext)))
        if not path:
            return
        if not os.path.splitext(path)[1]:
            ext = chosen.split("*")[1].split(" ")[0].rstrip(")") if "*" in chosen else ".png"
            path += ext
        self._save(path)

    def _save(self, path):
        if self.full is None or self._saving:
            return
        job = getattr(self, "_mask_job", None)
        if self._bg_ai_key() is not None and job is not None and job.isRunning():
            self.win.osd(t("bg_ai_busy"))       # maske (ya da model indirmesi) henüz bitmedi
            return
        self._saving = True
        self._set_enabled(False)
        q = self.cmb_q.currentData()
        st = copy.deepcopy(self.state)
        full = self.full
        orig = self.bases[0][0]

        def work():
            out = render(full, st, final=True)
            tmp = path + ".kamug-tmp" + os.path.splitext(path)[1]
            try:
                image_io.save_pil(out, tmp, quality=q, meta_from=orig)
                os.replace(tmp, path)
            except Exception:
                try:
                    os.remove(tmp)      # yarım kalan geçici dosya klasörde kalmasın
                except OSError:
                    pass
                raise
            return path

        def done(p):
            self._saving = False
            self._set_enabled(True)
            self.win.osd(t("image_saved"))
            self.saved.emit(p)
            if os.path.normcase(p) == os.path.normcase(self.item.path):
                # Orijinal güncellendi: düzenlemeyi yeni temel kabul et
                self.state = copy.deepcopy(DEFAULT_STATE)
                self.history.clear()
                self.bases = self.bases[:1]
                self.closed.emit()

        def fail(msg):
            self._saving = False
            self._set_enabled(True)
            QMessageBox.warning(self, t("save"), t("save_failed") + "\n" + msg)
        thumbs.run_async(work, on_done=done, on_fail=fail)

    # ---------------------------------------------------------------- kapanış
    def request_close(self):
        if self._saving:
            return False
        if self.cropping:
            self._end_crop(True)        # çizilmiş ama uygulanmamış kırpma da kaydedilmemiş değişiklik sayılır
        if self.dirty():
            box = QMessageBox(self)
            box.setWindowTitle(t("edit_image_title"))
            box.setText(t("unsaved_changes"))
            bs = box.addButton(t("save_as"), QMessageBox.ButtonRole.AcceptRole)
            bd = box.addButton(t("discard"), QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(t("cancel"), QMessageBox.ButtonRole.RejectRole)
            box.exec()
            c = box.clickedButton()
            if c is bs:
                self.save_as()
                return False
            if c is not bd:
                return False
        if self.cropping:
            self.viewer.set_crop_mode(False)
        self.closed.emit()
        return True

    def keyPressEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if e.key() == Qt.Key.Key_Z:
                self.undo()
                return
            if e.key() == Qt.Key.Key_Y:
                self.redo()
                return
            if e.key() == Qt.Key.Key_S:
                self.save_as()
                return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.cropping:
            self._end_crop(True)
            return
        super().keyPressEvent(e)
