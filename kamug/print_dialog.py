"""Modern, sade yazdırma penceresi — görsel, PDF ve Word/belge dosyaları için canlı önizlemeli.

Aynı sayfa yerleşim motoru hem sağdaki canlı kağıt önizlemesinde hem de gerçek QPrinter çıktısında
kullanılır (WYSIWYG). Fiziksel yazıcıların yanında doğrudan "PDF olarak kaydet…" seçeneği de sunar.
"""
import html as _html
import os
import re
from collections import OrderedDict

from PyQt6.QtCore import QMarginsF, QPoint, QRectF, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QImage, QIntValidator, QPageLayout, QPageSize, QPainter,
    QPen, QPixmap, QTextDocument, QTransform,
)
from PyQt6.QtPrintSupport import QPrinter, QPrinterInfo
from PyQt6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
    QWidget,
)

from . import icons
from .config import prefs
from .doc_readers import (
    read_docx_html, read_eml_html, read_epub_html, read_ics_html,
    read_ipynb_html, read_kml_html, read_odp_html, read_odt_html,
    read_pptx_html, read_rtf_html, read_text_file,
)
from .formats import IMAGE_EXT, PDF_EXT, TEXT_EXT, ext_of
from .i18n import t
from .theme import color, is_dark, theme
from .widgets import IconButton, ThemedDialog

# Özel "PDF olarak kaydet" yazıcı kimliği
PDF_VIRTUAL_ID = "__kamug_save_pdf__"

# Kağıt boyutları: (anahtar, QPageSize.PageSizeId, etiket_tr, etiket_en, en_mm, boy_mm)
PAPER_SIZES = [
    ("a4", QPageSize.PageSizeId.A4, "A4 (210 × 297 mm)", "A4 (210 × 297 mm)", 210.0, 297.0),
    ("a5", QPageSize.PageSizeId.A5, "A5 (148 × 210 mm)", "A5 (148 × 210 mm)", 148.0, 210.0),
    ("a3", QPageSize.PageSizeId.A3, "A3 (297 × 420 mm)", "A3 (297 × 420 mm)", 297.0, 420.0),
    ("letter", QPageSize.PageSizeId.Letter, "Letter (216 × 279 mm)", "Letter (216 × 279 mm)", 215.9, 279.4),
    ("legal", QPageSize.PageSizeId.Legal, "Legal (216 × 356 mm)", "Legal (216 × 356 mm)", 215.9, 355.6),
    ("b5", QPageSize.PageSizeId.JisB5, "B5 (182 × 257 mm)", "B5 (182 × 257 mm)", 182.0, 257.0),
    ("4x6", None, "10 × 15 cm (4×6\")", "4 × 6 in (10 × 15 cm)", 101.6, 152.4),
    ("5x7", None, "13 × 18 cm (5×7\")", "5 × 7 in (13 × 18 cm)", 127.0, 177.8),
]

MARGIN_MM = {"none": 0.0, "narrow": 8.0, "normal": 16.0}
PRINTABLE_EXT = IMAGE_EXT | PDF_EXT | TEXT_EXT


def can_print(path: str) -> bool:
    """Dosyanın yazdırma penceresinde desteklenip desteklenmediğini döndürür."""
    if not path:
        return False
    return ext_of(path) in PRINTABLE_EXT


def parse_page_range(text: str, total: int):
    """'1-3, 5' gibi bir sayfa aralığını 0-tabanlı sıralı benzersiz sayfa listesine çevirir.

    Geçersizse None döndürür.
    """
    if total <= 0:
        return None
    s = (text or "").strip()
    if not s:
        return list(range(total))
    out = set()
    for part in s.split(","):
        part = part.strip()
        if not part:
            return None
        m = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+))?", part)
        if not m:
            return None
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) is not None else a
        if a < 1 or b < 1 or a > total or b > total:
            return None
        lo, hi = (a, b) if a <= b else (b, a)
        for p in range(lo, hi + 1):
            out.add(p - 1)
    return sorted(out) if out else None


def _paper_spec(key: str):
    for spec in PAPER_SIZES:
        if spec[0] == key:
            return spec
    return PAPER_SIZES[0]


def _paper_mm(key: str, landscape: bool):
    _, _, _, _, w, h = _paper_spec(key)
    return (h, w) if landscape else (w, h)


def _make_qpagesize(key: str) -> QPageSize:
    _, qid, _, _, w, h = _paper_spec(key)
    if qid is not None:
        return QPageSize(qid)
    return QPageSize(QSizeF(w, h), QPageSize.Unit.Millimeter)


def _to_grayscale(img: QImage) -> QImage:
    if img.isNull():
        return img
    return img.convertToFormat(QImage.Format.Format_Grayscale8)


# ------------------------------------------------------------------ Belge kaynakları
class _PrintSource:
    kind = "image"  # image | pdf | doc

    def page_count(self) -> int:
        return 1

    def preferred_orientation(self) -> str:
        return "portrait"

    def default_margin(self) -> str:
        return "normal"

    def relayout(self, content_w_mm: float, content_h_mm: float):
        pass

    def paint_page(self, p: QPainter, rect: QRectF, page_idx: int,
                   scale_mode: str, grayscale: bool, dpi: float):
        pass

    def close(self):
        pass


class _ImageSource(_PrintSource):
    kind = "image"

    def __init__(self, path: str, image: QImage = None):
        self.path = path
        if image is not None and not image.isNull():
            self._img = image.copy()
        else:
            from . import image_io
            loaded = image_io.load_image(path)
            self._img = loaded.first if loaded is not None else QImage()
        if self._img.isNull():
            raise ValueError("cannot load image")
        self._gray_cache = None

    def preferred_orientation(self) -> str:
        return "landscape" if self._img.width() > self._img.height() * 1.04 else "portrait"

    def default_margin(self) -> str:
        return "narrow"

    def rotate_90(self):
        self._img = self._img.transformed(QTransform().rotate(90), Qt.TransformationMode.SmoothTransformation)
        self._gray_cache = None

    def paint_page(self, p: QPainter, rect: QRectF, page_idx: int,
                   scale_mode: str, grayscale: bool, dpi: float):
        if self._img.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return
        if grayscale:
            if self._gray_cache is None:
                self._gray_cache = _to_grayscale(self._img)
            img = self._gray_cache
        else:
            img = self._img
        iw, ih = float(img.width()), float(img.height())
        rw, rh = rect.width(), rect.height()
        p.save()
        p.setClipRect(rect)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if scale_mode == "fill":
            s = max(rw / iw, rh / ih)
        elif scale_mode == "actual":
            # 96 DPI ekran boyutunu hedef DPI'ya oranla
            s = dpi / 96.0
        else:
            s = min(rw / iw, rh / ih)
        dw, dh = iw * s, ih * s
        dx = rect.left() + (rw - dw) / 2.0
        dy = rect.top() + (rh - dh) / 2.0
        p.drawImage(QRectF(dx, dy, dw, dh), img)
        p.restore()


class _PdfSource(_PrintSource):
    kind = "pdf"

    def __init__(self, path: str):
        import pypdfium2 as pdfium
        from .doc_viewer import _PDFIUM_LOCK
        self.path = path
        self._lock = _PDFIUM_LOCK
        with self._lock:
            self._doc = pdfium.PdfDocument(path)
            self._n = len(self._doc)
        if self._n <= 0:
            self.close()
            raise ValueError("empty pdf")
        self._cache = OrderedDict()

    def page_count(self) -> int:
        return self._n

    def preferred_orientation(self) -> str:
        with self._lock:
            w, h = self._doc.get_page_size(0)
        return "landscape" if w > h * 1.04 else "portrait"

    def default_margin(self) -> str:
        return "none"

    def _render_page(self, page_idx: int, scale: float, grayscale: bool, use_cache: bool) -> QImage:
        key = (page_idx, int(round(scale * 100)), grayscale)
        if use_cache and key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        with self._lock:
            page = self._doc[page_idx]
            try:
                bm = page.render(scale=scale)
                try:
                    pil = bm.to_pil().convert("RGBA")
                    data = pil.tobytes("raw", "RGBA")
                    qimg = QImage(data, pil.width, pil.height, pil.width * 4,
                                  QImage.Format.Format_RGBA8888).copy()
                finally:
                    bm.close()
            finally:
                page.close()
        if grayscale:
            qimg = _to_grayscale(qimg)
        if use_cache:
            self._cache[key] = qimg
            self._cache.move_to_end(key)
            while len(self._cache) > 18:
                self._cache.popitem(last=False)
        return qimg

    def paint_page(self, p: QPainter, rect: QRectF, page_idx: int,
                   scale_mode: str, grayscale: bool, dpi: float):
        if self._doc is None or page_idx < 0 or page_idx >= self._n:
            return
        with self._lock:
            w_pt, h_pt = self._doc.get_page_size(page_idx)
        w_pt = max(1.0, float(w_pt))
        h_pt = max(1.0, float(h_pt))
        rw, rh = rect.width(), rect.height()
        if scale_mode == "fill":
            s = max(rw / w_pt, rh / h_pt)
        elif scale_mode == "actual":
            s = dpi / 72.0
        else:
            s = min(rw / w_pt, rh / h_pt)
        dw, dh = w_pt * s, h_pt * s
        # Baskıda en fazla 300 DPI (4.16x), önizlemede hedef piksel kadar işle
        is_preview = dpi <= 180.0
        max_scale = 3.0 if is_preview else (300.0 / 72.0)
        render_scale = max(0.35, min(max_scale, max(dw / w_pt, dh / h_pt)))
        qimg = self._render_page(page_idx, render_scale, grayscale, use_cache=is_preview)
        p.save()
        p.setClipRect(rect)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        dx = rect.left() + (rw - dw) / 2.0
        dy = rect.top() + (rh - dh) / 2.0
        p.drawImage(QRectF(dx, dy, dw, dh), qimg)
        p.restore()

    def close(self):
        self._cache.clear()
        if self._doc is not None:
            doc, self._doc = self._doc, None
            with self._lock:
                try:
                    doc.close()
                except Exception:
                    pass


class _TextDocSource(_PrintSource):
    kind = "doc"

    _PRINT_CSS = (
        "body { color: #111111; font-family: 'Segoe UI'; font-size: 10.5pt; line-height: 1.45; }"
        "h1 { font-size: 18pt; margin: 12px 0 6px 0; }"
        "h2 { font-size: 14pt; margin: 10px 0 5px 0; }"
        "h3 { font-size: 12pt; margin: 8px 0 4px 0; }"
        "p { margin: 4px 0 7px 0; }"
        "table { border-collapse: collapse; margin: 8px 0; width: 100%; }"
        "td, th { border: 1px solid #888888; padding: 4px 6px; }"
        "pre, code { font-family: 'Consolas'; font-size: 9.5pt; }"
    )

    def __init__(self, path: str):
        self.path = path
        self._doc = QTextDocument()
        self._doc.setDocumentMargin(0.0)
        self._doc.setDefaultStyleSheet(self._PRINT_CSS)
        e = ext_of(path)
        rich_readers = {
            ".docx": read_docx_html,
            ".odt": read_odt_html,
            ".pptx": read_pptx_html,
            ".odp": read_odp_html,
            ".epub": read_epub_html,
            ".rtf": read_rtf_html,
            ".eml": read_eml_html,
            ".ics": read_ics_html,
            ".ipynb": read_ipynb_html,
            ".kml": read_kml_html,
        }
        if e in rich_readers:
            body_html = rich_readers[e](path)
            self._doc.setHtml(f"<html><body>{body_html}</body></html>")
        elif e in (".md", ".markdown"):
            txt, _ = read_text_file(path)
            self._doc.setMarkdown(txt)
        elif e in (".html", ".htm"):
            txt, _ = read_text_file(path)
            self._doc.setHtml(txt)
        else:
            txt, _ = read_text_file(path)
            f = QFont("Consolas", 9)
            self._doc.setDefaultFont(f)
            escaped = _html.escape(txt)
            self._doc.setHtml(f"<html><body><pre style='white-space: pre-wrap;'>{escaped}</pre></body></html>")
        self._page_w = 595.0
        self._page_h = 842.0

    def default_margin(self) -> str:
        return "normal"

    def relayout(self, content_w_mm: float, content_h_mm: float):
        # QTextDocument 96 DPI piksel biriminde sayfa boyutlandırılır
        w_px = max(60.0, content_w_mm * 96.0 / 25.4)
        h_px = max(60.0, content_h_mm * 96.0 / 25.4)
        if abs(w_px - self._page_w) > 0.5 or abs(h_px - self._page_h) > 0.5:
            self._page_w = w_px
            self._page_h = h_px
            self._doc.setPageSize(QSizeF(w_px, h_px))

    def page_count(self) -> int:
        return max(1, self._doc.pageCount())

    def paint_page(self, p: QPainter, rect: QRectF, page_idx: int,
                   scale_mode: str, grayscale: bool, dpi: float):
        if page_idx < 0 or page_idx >= self.page_count():
            return
        pw, ph = self._page_w, self._page_h
        if pw <= 0 or ph <= 0:
            return
        sx = rect.width() / pw
        sy = rect.height() / ph
        s = min(sx, sy)
        dw, dh = pw * s, ph * s
        dx = rect.left() + (rect.width() - dw) / 2.0
        dy = rect.top() + (rect.height() - dh) / 2.0

        if grayscale:
            # Siyah-beyaz modda metin/tablo/renkli öğeler gerçek gri tonlamaya çevrilir
            iw = max(1, int(round(dw)))
            ih = max(1, int(round(dh)))
            buf = QImage(iw, ih, QImage.Format.Format_ARGB32_Premultiplied)
            buf.fill(Qt.GlobalColor.white)
            bp = QPainter(buf)
            bp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            bp.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            bp.scale(iw / pw, ih / ph)
            bp.translate(0.0, -page_idx * ph)
            self._doc.drawContents(bp, QRectF(0.0, page_idx * ph, pw, ph))
            bp.end()
            p.save()
            p.drawImage(QRectF(dx, dy, dw, dh), _to_grayscale(buf))
            p.restore()
            return

        p.save()
        p.setClipRect(QRectF(dx, dy, dw, dh))
        p.translate(dx, dy)
        p.scale(s, s)
        p.translate(0.0, -page_idx * ph)
        self._doc.drawContents(p, QRectF(0.0, page_idx * ph, pw, ph))
        p.restore()


def _open_source(path: str, image: QImage = None) -> _PrintSource:
    e = ext_of(path)
    if e in IMAGE_EXT:
        return _ImageSource(path, image)
    if e in PDF_EXT:
        return _PdfSource(path)
    if e in TEXT_EXT:
        return _TextDocSource(path)
    raise ValueError("unsupported")


class _Combo(QComboBox):
    """Temaya duyarlı ince aşağı ok çizen QComboBox (ek dosya üretmeden, HiDPI keskin)."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        pm = icons.pixmap("expand_more", color("text2"), 16)
        p.drawPixmap(self.width() - 26, (self.height() - 16) // 2, pm)
        p.end()


# ------------------------------------------------------------------ Küçük bileşenler
class _Segmented(QFrame):
    """Tek tıkla seçim yapan hap şeklinde bölümlü kontrol (Yön, Renk, Kenar, Yerleşim)."""
    changed = pyqtSignal(str)

    def __init__(self, options, parent=None):
        """options: [(değer, etiket[, ikon_adı]), ...]"""
        super().__init__(parent)
        self.setObjectName("SegTrack")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self._btns = {}
        self._value = None
        for opt in options:
            val, label = opt[0], opt[1]
            ic = opt[2] if len(opt) > 2 else None
            b = QPushButton(label, self)
            b.setObjectName("SegBtn")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFixedHeight(28)
            b.setMinimumWidth(0)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if ic:
                b._ic = ic
                theme.icon(b, ic, "text", 15)
            b.clicked.connect(lambda _=False, v=val: self.set_value(v, emit=True))
            lay.addWidget(b, 1)
            self._btns[val] = b
        if options:
            self.set_value(options[0][0], emit=False)

    def value(self) -> str:
        return self._value

    def set_value(self, val: str, emit: bool = False):
        if val not in self._btns:
            return
        changed = (val != self._value)
        self._value = val
        for k, b in self._btns.items():
            b.setChecked(k == val)
        if emit and changed:
            self.changed.emit(val)


class _PaperCard(QPushButton):
    """Gerçek kağıt oranına göre ölçekli sayfa silueti + ad + mm ölçüsü çizen kart."""

    def __init__(self, key: str, short_name: str, w_mm: float, h_mm: float, parent=None):
        super().__init__(parent)
        self.key = key
        self.short_name = short_name
        self.w_mm = w_mm
        self.h_mm = h_mm
        self.landscape = False
        self.setObjectName("PaperCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(78)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_landscape(self, on: bool):
        if self.landscape != bool(on):
            self.landscape = bool(on)
            self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dark = is_dark()
        checked = self.isChecked()
        # A3 (420 mm) referans alınarak gerçek fiziksel boyuta orantılı sayfa silueti
        w_mm, h_mm = (self.h_mm, self.w_mm) if self.landscape else (self.w_mm, self.h_mm)
        max_h, max_w = 34.0, 44.0
        scale = min(max_h / 420.0, max_w / 420.0) * 1.18
        sw = max(12.0, min(max_w, w_mm * scale))
        sh = max(12.0, min(max_h, h_mm * scale))
        cx = self.width() / 2.0
        cy = 24.0
        pr = QRectF(cx - sw / 2.0, cy - sh / 2.0, sw, sh)

        # Kağıt gölgesi + gerçek beyaz/açık kağıt
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 55 if dark else 22))
        p.drawRoundedRect(pr.translated(0.8, 1.4), 1.5, 1.5)
        paper_fill = QColor("#f3f3f3") if checked else (QColor("#d4d4d4") if dark else QColor("#ffffff"))
        paper_edge = QColor("#ffffff") if (checked and dark) else (QColor(0, 0, 0, 75) if not dark else QColor(255, 255, 255, 65))
        p.setBrush(paper_fill)
        p.setPen(QPen(paper_edge, 1.0))
        p.drawRoundedRect(pr, 1.5, 1.5)

        # Kağıt adı (A4, A5, A3...)
        f_name = QFont(self.font())
        f_name.setPixelSize(11)
        f_name.setWeight(QFont.Weight.DemiBold)
        p.setFont(f_name)
        p.setPen(QColor(color("text") if checked else color("text2")))
        p.drawText(QRectF(2, 43, self.width() - 4, 15), Qt.AlignmentFlag.AlignCenter, self.short_name)

        # mm ölçüsü (210×297)
        f_dim = QFont(self.font())
        f_dim.setPixelSize(9)
        p.setFont(f_dim)
        p.setPen(QColor(color("text2")))
        p.drawText(QRectF(2, 58, self.width() - 4, 14), Qt.AlignmentFlag.AlignCenter,
                   f"{int(round(w_mm))}×{int(round(h_mm))}")
        p.end()


class _PaperPicker(QWidget):
    """En çok kullanılan 3 kağıt boyutunu (A4, A5, A3) gerçek sayfa kartlarıyla gösterir;
    'Diğer boyutlar' ile kalan boyutlar aynı ızgarada yerinde genişler."""
    changed = pyqtSignal(str)

    _SHORT = {
        "a4": "A4", "a5": "A5", "a3": "A3", "letter": "Letter",
        "legal": "Legal", "b5": "B5", "4x6": "10×15", "5x7": "13×18",
    }
    _TOP_COUNT = 3

    def __init__(self, parent=None):
        super().__init__(parent)
        self._value = "a4"
        self._expanded = False
        self._cards = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self._top_grid = QGridLayout()
        self._top_grid.setContentsMargins(0, 0, 0, 0)
        self._top_grid.setSpacing(6)
        lay.addLayout(self._top_grid)

        self._extra_w = QWidget(self)
        self._extra_grid = QGridLayout(self._extra_w)
        self._extra_grid.setContentsMargins(0, 0, 0, 0)
        self._extra_grid.setSpacing(6)
        self._extra_w.hide()
        lay.addWidget(self._extra_w)

        for idx, (key, _qid, _ltr, _len, w_mm, h_mm) in enumerate(PAPER_SIZES):
            card = _PaperCard(key, self._SHORT.get(key, key.upper()), w_mm, h_mm, self)
            card.clicked.connect(lambda _=False, k=key: self.set_value(k, emit=True))
            self._cards[key] = card
            if idx < self._TOP_COUNT:
                self._top_grid.addWidget(card, 0, idx)
            else:
                r, c = divmod(idx - self._TOP_COUNT, 3)
                self._extra_grid.addWidget(card, r, c)

        self._btn_more = QPushButton(t("pr_paper_more") + " ▾", self)
        self._btn_more.setObjectName("PaperMoreBtn")
        self._btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_more.setFixedHeight(26)
        self._btn_more.clicked.connect(self._toggle_more)
        lay.addWidget(self._btn_more)

        self.set_value("a4", emit=False)

    def _toggle_more(self):
        self._expanded = not self._expanded
        self._extra_w.setVisible(self._expanded)
        self._btn_more.setText((t("pr_paper_less") + " ▴") if self._expanded else (t("pr_paper_more") + " ▾"))

    def set_landscape(self, on: bool):
        for card in self._cards.values():
            card.set_landscape(on)

    def value(self) -> str:
        return self._value

    def currentData(self) -> str:
        return self._value

    def set_value(self, key: str, emit: bool = False):
        if key not in self._cards:
            return
        changed = (key != self._value)
        self._value = key
        for k, card in self._cards.items():
            card.setChecked(k == key)
        if emit and changed:
            self.changed.emit(key)


class _Stepper(QFrame):
    """Kopya sayısı için sade −  1  + adımlayıcı."""
    changed = pyqtSignal(int)

    def __init__(self, minimum=1, maximum=99, value=1, parent=None):
        super().__init__(parent)
        self.setObjectName("Stepper")
        self._min = minimum
        self._max = maximum
        self._val = value
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(0)

        self.btn_dec = QPushButton("−", self)
        self.btn_dec.setObjectName("StepBtn")
        self.btn_dec.setFixedSize(30, 28)
        self.btn_dec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dec.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_dec.clicked.connect(lambda: self.set_value(self._val - 1))

        self.edit = QLineEdit(str(value), self)
        self.edit.setObjectName("StepEdit")
        self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit.setValidator(QIntValidator(minimum, maximum, self))
        self.edit.setFixedHeight(28)
        self.edit.editingFinished.connect(self._from_edit)

        self.btn_inc = QPushButton("+", self)
        self.btn_inc.setObjectName("StepBtn")
        self.btn_inc.setFixedSize(30, 28)
        self.btn_inc.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_inc.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_inc.clicked.connect(lambda: self.set_value(self._val + 1))

        lay.addWidget(self.btn_dec)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.btn_inc)
        self._sync()

    def value(self) -> int:
        return self._val

    def set_value(self, v: int, emit: bool = True):
        v = max(self._min, min(self._max, int(v)))
        changed = (v != self._val)
        self._val = v
        self._sync()
        if emit and changed:
            self.changed.emit(v)

    def _from_edit(self):
        txt = self.edit.text().strip()
        if txt.isdigit():
            self.set_value(int(txt))
        else:
            self._sync()

    def _sync(self):
        self.edit.setText(str(self._val))
        self.btn_dec.setEnabled(self._val > self._min)
        self.btn_inc.setEnabled(self._val < self._max)


# ------------------------------------------------------------------ Ortak sayfa çizici (WYSIWYG)
def _paint_sheet(p: QPainter, paper_rect: QRectF, source: _PrintSource,
                 page_indices: list, paper_w_mm: float, paper_h_mm: float,
                 margin_mm: float, scale_mode: str, grayscale: bool,
                 nup: int, dpi: float):
    """Tek bir fiziksel kağıt yaprağını çizer — hem önizleme hem QPrinter bunu kullanır."""
    p.fillRect(paper_rect, QColor("#ffffff"))
    if not page_indices or paper_w_mm <= 0 or paper_h_mm <= 0:
        return
    px_per_mm_x = paper_rect.width() / paper_w_mm
    px_per_mm_y = paper_rect.height() / paper_h_mm
    mx = margin_mm * px_per_mm_x
    my = margin_mm * px_per_mm_y
    content = paper_rect.adjusted(mx, my, -mx, -my)
    if content.width() <= 2 or content.height() <= 2:
        content = paper_rect

    if nup <= 1:
        source.paint_page(p, content, page_indices[0], scale_mode, grayscale, dpi)
        return

    landscape = paper_w_mm > paper_h_mm
    if nup == 2:
        cols, rows = (2, 1) if landscape else (1, 2)
    else:
        cols, rows = 2, 2
    gx = 4.0 * px_per_mm_x
    gy = 4.0 * px_per_mm_y
    cw = (content.width() - gx * (cols - 1)) / cols
    ch = (content.height() - gy * (rows - 1)) / rows
    for idx, pg in enumerate(page_indices[:cols * rows]):
        r, c = divmod(idx, cols)
        cell = QRectF(content.left() + c * (cw + gx), content.top() + r * (ch + gy), cw, ch)
        source.paint_page(p, cell, pg, scale_mode, grayscale, dpi)


# ------------------------------------------------------------------ Canlı kağıt önizleme tuvali
class _PreviewCanvas(QWidget):
    """Gerçekçi gölgeli beyaz kağıt üzerinde canlı baskı önizlemesi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._source = None
        self._sheet_pages = []
        self._paper_w_mm = 210.0
        self._paper_h_mm = 297.0
        self._margin_mm = 8.0
        self._scale_mode = "fit"
        self._grayscale = False
        self._nup = 1
        self._zoom = 1.0          # 1.0 = alana sığdır
        self._pan = QPoint(0, 0)
        self._drag_pos = None
        self._cached_pm = None
        self._cached_key = None

    def set_state(self, source, sheet_pages, w_mm, h_mm, margin_mm, scale_mode, grayscale, nup):
        self._source = source
        self._sheet_pages = list(sheet_pages)
        self._paper_w_mm = w_mm
        self._paper_h_mm = h_mm
        self._margin_mm = margin_mm
        self._scale_mode = scale_mode
        self._grayscale = grayscale
        self._nup = nup
        self._cached_pm = None
        self._cached_key = None
        self.update()

    def toggle_zoom(self):
        if abs(self._zoom - 1.0) < 0.05:
            self._zoom = 1.65
        else:
            self._zoom = 1.0
            self._pan = QPoint(0, 0)
        self._cached_pm = None
        self.update()

    def reset_zoom(self):
        self._zoom = 1.0
        self._pan = QPoint(0, 0)
        self._cached_pm = None
        self.update()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy == 0:
            return
        factor = 1.15 if dy > 0 else 1.0 / 1.15
        nz = max(0.75, min(3.0, self._zoom * factor))
        if abs(nz - 1.0) < 0.06:
            nz = 1.0
            self._pan = QPoint(0, 0)
        if nz != self._zoom:
            self._zoom = nz
            self._cached_pm = None
            self.update()

    def mouseDoubleClickEvent(self, e):
        self.toggle_zoom()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._zoom > 1.02:
            self._drag_pos = e.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None:
            self._pan += e.pos() - self._drag_pos
            self._drag_pos = e.pos()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag_pos is not None:
            self._drag_pos = None
            self.unsetCursor()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._cached_pm = None

    def _paper_rect(self) -> QRectF:
        pad = 28.0
        aw = max(40.0, self.width() - pad * 2)
        ah = max(40.0, self.height() - pad * 2)
        ar = self._paper_w_mm / max(1.0, self._paper_h_mm)
        if aw / ah > ar:
            ph = ah
            pw = ph * ar
        else:
            pw = aw
            ph = pw / ar
        pw *= self._zoom
        ph *= self._zoom
        cx = self.width() / 2.0 + self._pan.x()
        cy = self.height() / 2.0 + self._pan.y()
        return QRectF(cx - pw / 2.0, cy - ph / 2.0, pw, ph)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Tuval zemini: pencereyle aynı düz gri (ayrı siyah kutu yok)
        bg = QColor(color("bg"))
        p.fillRect(self.rect(), bg)

        pr = self._paper_rect()
        # Yumuşak kağıt gölgesi
        shadow_alpha = 26 if is_dark() else 14
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6, 0, -1):
            p.setBrush(QColor(0, 0, 0, shadow_alpha))
            p.drawRoundedRect(pr.adjusted(-i * 1.4, -i * 0.8 + 4, i * 1.4, i * 1.6 + 4), 2 + i * 0.5, 2 + i * 0.5)

        if self._source is None:
            p.fillRect(pr, QColor("#ffffff"))
            return

        dpr = max(1.0, self.devicePixelRatioF())
        pw_px = max(2, int(round(pr.width() * dpr)))
        ph_px = max(2, int(round(pr.height() * dpr)))
        key = (pw_px, ph_px, tuple(self._sheet_pages), self._paper_w_mm, self._paper_h_mm,
               self._margin_mm, self._scale_mode, self._grayscale, self._nup)
        if self._cached_pm is None or self._cached_key != key:
            pm = QPixmap(pw_px, ph_px)
            pm.fill(Qt.GlobalColor.white)
            pp = QPainter(pm)
            pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            # Önizleme DPI'sı: kağıt genişliğinin inç başına pikseli
            eff_dpi = pw_px / (self._paper_w_mm / 25.4)
            _paint_sheet(
                pp, QRectF(0, 0, pw_px, ph_px), self._source, self._sheet_pages,
                self._paper_w_mm, self._paper_h_mm, self._margin_mm,
                self._scale_mode, self._grayscale, self._nup, eff_dpi,
            )
            pp.end()
            pm.setDevicePixelRatio(dpr)
            self._cached_pm = pm
            self._cached_key = key

        p.drawPixmap(pr.topLeft(), self._cached_pm)
        # İnce kağıt kenarlığı (açık temada kağıdı zeminden ayırır)
        p.setPen(QPen(QColor(0, 0, 0, 35 if not is_dark() else 60), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(pr)


# ------------------------------------------------------------------ Ana Yazdırma Penceresi
class PrintDialog(ThemedDialog):
    """Görsel, PDF ve Word/metin belgeleri için sade, canlı önizlemeli yazdırma penceresi."""

    def __init__(self, path: str, parent=None, image: QImage = None, current_page: int = 0):
        name = os.path.basename(path)
        super().__init__(parent, f"{name} — {t('pr_title')}")
        self.setObjectName("PrintDialog")
        self.resize(940, 660)
        self.setMinimumSize(760, 520)

        self.path = path
        self._current_page = max(0, int(current_page))
        self._source = _open_source(path, image)
        self._sheets = [[0]]
        self._sheet_idx = 0
        self._printers = {}          # ad -> QPrinterInfo
        self.result_message = ""     # yazdırma sonrası OSD bildirimi

        self._build_ui()
        self._load_printers()
        self._apply_defaults()
        self._apply_style()
        theme.bind(self, lambda s: s._apply_style())
        self._rebuild_sheets()

    # ---------------------------------------------------------------- arayüz kurulumu
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(20, 16, 20, 14)
        body.setSpacing(20)
        root.addLayout(body, 1)

        # ---- Sol panel: sade ayarlar (kaydırılabilir)
        scroll = QScrollArea(self)
        scroll.setObjectName("PrintScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(328)

        form_w = QWidget()
        form_w.setObjectName("PrintForm")
        fl = QVBoxLayout(form_w)
        fl.setContentsMargins(0, 0, 18, 8)
        fl.setSpacing(12)

        def _sec(label_key, widget):
            box = QWidget(form_w)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(5)
            lbl = QLabel(t(label_key), box)
            lbl.setObjectName("PrintLabel")
            bl.addWidget(lbl)
            bl.addWidget(widget)
            fl.addWidget(box)
            return box

        # Yazıcı
        self.cmb_printer = _Combo(form_w)
        self.cmb_printer.setFixedHeight(34)
        self.cmb_printer.currentIndexChanged.connect(self._on_printer_changed)
        _sec("pr_printer", self.cmb_printer)

        # Yön (Dikey | Yatay)
        self.seg_orient = _Segmented([
            ("portrait", " " + t("pr_portrait"), "portrait"),
            ("landscape", " " + t("pr_landscape"), "landscape"),
        ], form_w)
        self.seg_orient.changed.connect(lambda _: self._on_layout_changed())
        _sec("pr_orientation", self.seg_orient)

        # Kopya sayısı (kompakt tek satır)
        self.box_copies = QWidget(form_w)
        cl = QHBoxLayout(self.box_copies)
        cl.setContentsMargins(0, 2, 0, 2)
        cl.setSpacing(10)
        lbl_c = QLabel(t("pr_copies"), self.box_copies)
        lbl_c.setObjectName("PrintLabel")
        self.step_copies = _Stepper(1, 99, 1, self.box_copies)
        self.step_copies.setFixedWidth(108)
        self.step_copies.changed.connect(lambda _: self._update_summary())
        cl.addWidget(lbl_c)
        cl.addStretch(1)
        cl.addWidget(self.step_copies)
        fl.addWidget(self.box_copies)

        # Sayfalar (çok sayfalı belgelerde görünür)
        pages_w = QWidget(form_w)
        pl = QVBoxLayout(pages_w)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(6)
        self.seg_pages = _Segmented([
            ("all", t("pr_pages_all")),
            ("cur", t("pr_pages_cur")),
            ("range", t("pr_pages_range")),
        ], pages_w)
        self.seg_pages.changed.connect(self._on_pages_mode)
        self.edit_range = QLineEdit(pages_w)
        self.edit_range.setPlaceholderText(t("pr_pages_ph"))
        self.edit_range.setFixedHeight(32)
        self.edit_range.textChanged.connect(self._on_range_text)
        self.edit_range.hide()
        self.lbl_range_err = QLabel("", pages_w)
        self.lbl_range_err.setObjectName("PrintErr")
        self.lbl_range_err.hide()
        pl.addWidget(self.seg_pages)
        pl.addWidget(self.edit_range)
        pl.addWidget(self.lbl_range_err)
        self.box_pages = _sec("pr_pages", pages_w)

        # Kağıt boyutu (gerçek oranlı sayfa kartları; A4/A5/A3 önde, diğerleri genişler)
        self.cmb_paper = _PaperPicker(form_w)
        self.cmb_paper.changed.connect(lambda _: self._on_layout_changed())
        _sec("pr_paper", self.cmb_paper)

        # Kenar boşluğu
        self.seg_margin = _Segmented([
            ("none", t("pr_margin_none")),
            ("narrow", t("pr_margin_narrow")),
            ("normal", t("pr_margin_normal")),
        ], form_w)
        self.seg_margin.changed.connect(lambda _: self._on_layout_changed())
        _sec("pr_margins", self.seg_margin)

        # Yerleşim (görsel ve PDF için)
        self.seg_scale = _Segmented([
            ("fit", t("pr_scale_fit")),
            ("fill", t("pr_scale_fill")),
            ("actual", t("pr_scale_actual")),
        ], form_w)
        self.seg_scale.changed.connect(lambda _: self._refresh_preview())
        self.box_scale = _sec("pr_scale", self.seg_scale)

        # Yaprak başına sayfa (çok sayfalı belgeler için)
        self.seg_nup = _Segmented([("1", "1"), ("2", "2"), ("4", "4")], form_w)
        self.seg_nup.changed.connect(lambda _: self._rebuild_sheets())
        self.box_nup = _sec("pr_nup", self.seg_nup)

        # Renk
        self.seg_color = _Segmented([
            ("color", t("pr_color_full")),
            ("gray", t("pr_color_gray")),
        ], form_w)
        self.seg_color.changed.connect(lambda _: self._refresh_preview())
        _sec("pr_color", self.seg_color)

        # Çift yönlü (yalnızca yazıcı destekliyorsa görünür)
        self.cmb_duplex = _Combo(form_w)
        self.cmb_duplex.setFixedHeight(34)
        self.cmb_duplex.addItem(t("pr_duplex_off"), "off")
        self.cmb_duplex.addItem(t("pr_duplex_long"), "long")
        self.cmb_duplex.addItem(t("pr_duplex_short"), "short")
        self.box_duplex = _sec("pr_duplex", self.cmb_duplex)
        self.box_duplex.hide()

        fl.addStretch(1)
        scroll.setWidget(form_w)
        body.addWidget(scroll)

        # ---- Sağ panel: üst kontrol şeridi + canlı kağıt önizlemesi
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(10)

        top = QHBoxLayout()
        top.setContentsMargins(2, 0, 2, 0)
        top.setSpacing(6)

        self.btn_prev = IconButton("chevron_left", t("prev_tip"), 30, 18)
        self.lbl_page = QLabel("1 / 1", self)
        self.lbl_page.setObjectName("PrintPageNum")
        self.lbl_page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_page.setMinimumWidth(52)
        self.btn_next = IconButton("chevron_right", t("next_tip"), 30, 18)
        self.btn_prev.clicked.connect(lambda: self._goto_sheet(self._sheet_idx - 1))
        self.btn_next.clicked.connect(lambda: self._goto_sheet(self._sheet_idx + 1))

        self.btn_fit = IconButton("fit", t("pr_fit_view"), 30, 17)
        self.btn_fit.clicked.connect(lambda: self.canvas.toggle_zoom())

        self.btn_rot = IconButton("rotate_right", t("pr_rotate_img"), 30, 17)
        self.btn_rot.clicked.connect(self._rotate_image)
        self.btn_rot.setVisible(self._source.kind == "image")

        self.lbl_badge = QLabel("", self)
        self.lbl_badge.setObjectName("PrintBadge")

        top.addStretch(1)
        top.addWidget(self.btn_prev)
        top.addWidget(self.lbl_page)
        top.addWidget(self.btn_next)
        top.addSpacing(8)
        top.addWidget(self.btn_fit)
        top.addWidget(self.btn_rot)
        top.addStretch(1)
        top.addWidget(self.lbl_badge)
        right.addLayout(top)

        self.canvas = _PreviewCanvas(self)
        right.addWidget(self.canvas, 1)
        body.addLayout(right, 1)

        # ---- Alt çubuk: özet + Yazdır / İptal
        sep = QFrame(self)
        sep.setObjectName("PrintSep")
        sep.setFixedHeight(1)
        root.addWidget(sep)

        foot = QHBoxLayout()
        foot.setContentsMargins(20, 12, 20, 14)
        foot.setSpacing(10)
        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setObjectName("PrintSummary")
        foot.addWidget(self.lbl_summary, 1)

        self.btn_print = QPushButton(t("pr_btn_print"), self)
        self.btn_print.setObjectName("PrimaryBtn")
        self.btn_print.setFixedHeight(36)
        self.btn_print.setMinimumWidth(124)
        self.btn_print.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_print.setDefault(True)
        self.btn_print.clicked.connect(self._do_print)

        self.btn_cancel = QPushButton(t("cancel"), self)
        self.btn_cancel.setObjectName("SecondaryBtn")
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setMinimumWidth(96)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.reject)

        foot.addWidget(self.btn_print)
        foot.addWidget(self.btn_cancel)
        root.addLayout(foot)

    def _load_printers(self):
        self.cmb_printer.blockSignals(True)
        self.cmb_printer.clear()
        self._printers.clear()
        default_name = QPrinterInfo.defaultPrinter().printerName()
        last_name = str(prefs.get("last_printer", "") or "")
        names = []
        for info in QPrinterInfo.availablePrinters():
            nm = info.printerName()
            if nm and nm not in self._printers:
                self._printers[nm] = info
                names.append(nm)
                self.cmb_printer.addItem(nm, nm)
        self.cmb_printer.addItem(t("pr_save_pdf"), PDF_VIRTUAL_ID)

        pick = last_name if (last_name in self._printers or last_name == PDF_VIRTUAL_ID) else (
            default_name if default_name in self._printers else (names[0] if names else PDF_VIRTUAL_ID)
        )
        idx = self.cmb_printer.findData(pick)
        self.cmb_printer.setCurrentIndex(max(0, idx))
        self.cmb_printer.blockSignals(False)
        self._on_printer_changed()

    def _apply_defaults(self):
        orient = self._source.preferred_orientation()
        self.seg_orient.set_value(orient, emit=False)
        self.cmb_paper.set_landscape(orient == "landscape")
        self.seg_margin.set_value(self._source.default_margin(), emit=False)
        self.box_scale.setVisible(self._source.kind in ("image", "pdf"))
        self._relayout_doc()

    # ---------------------------------------------------------------- olaylar
    def _is_pdf_export(self) -> bool:
        return self.cmb_printer.currentData() == PDF_VIRTUAL_ID

    def _on_printer_changed(self):
        pdf_mode = self._is_pdf_export()
        self.btn_print.setText(t("pr_btn_pdf") if pdf_mode else t("pr_btn_print"))
        self.box_copies.setVisible(not pdf_mode)
        if pdf_mode:
            self.box_duplex.hide()
        else:
            info = self._printers.get(self.cmb_printer.currentData())
            modes = info.supportedDuplexModes() if info is not None else []
            has_duplex = any(m != QPrinter.DuplexMode.DuplexNone for m in modes)
            self.box_duplex.setVisible(has_duplex)
        self._update_summary()

    def _on_pages_mode(self, mode: str):
        self.edit_range.setVisible(mode == "range")
        if mode == "range":
            self.edit_range.setFocus()
        else:
            self.lbl_range_err.hide()
        self._rebuild_sheets()

    def _on_range_text(self, _txt: str):
        self._rebuild_sheets()

    def _rotate_image(self):
        if isinstance(self._source, _ImageSource):
            self._source.rotate_90()
            self.seg_orient.set_value(self._source.preferred_orientation(), emit=False)
            self._refresh_preview()

    def _on_layout_changed(self):
        self.cmb_paper.set_landscape(self.seg_orient.value() == "landscape")
        self._relayout_doc()
        self._rebuild_sheets()

    def _relayout_doc(self):
        if self._source.kind != "doc":
            return
        w_mm, h_mm = self._paper_dims()
        m_mm = MARGIN_MM.get(self.seg_margin.value(), 16.0)
        self._source.relayout(max(40.0, w_mm - 2 * m_mm), max(40.0, h_mm - 2 * m_mm))

    def _paper_dims(self):
        key = self.cmb_paper.currentData() or "a4"
        return _paper_mm(key, self.seg_orient.value() == "landscape")

    def _selected_pages(self):
        total = self._source.page_count()
        if total <= 1:
            self.lbl_range_err.hide()
            return [0]
        mode = self.seg_pages.value()
        if mode == "cur":
            self.lbl_range_err.hide()
            return [min(self._current_page, total - 1)]
        if mode == "range":
            parsed = parse_page_range(self.edit_range.text(), total)
            if parsed is None:
                self.lbl_range_err.setText(t("pr_pages_bad"))
                self.lbl_range_err.show()
                return None
            self.lbl_range_err.hide()
            return parsed
        self.lbl_range_err.hide()
        return list(range(total))

    def _rebuild_sheets(self):
        total = self._source.page_count()
        multi = total > 1
        self.box_pages.setVisible(multi)
        self.box_nup.setVisible(multi)
        pages = self._selected_pages()
        if pages is None:
            self.btn_print.setEnabled(False)
            return
        self.btn_print.setEnabled(True)
        nup = int(self.seg_nup.value()) if multi else 1
        self._sheets = [pages[i:i + nup] for i in range(0, len(pages), nup)] or [[0]]
        self._sheet_idx = max(0, min(self._sheet_idx, len(self._sheets) - 1))
        self._refresh_preview()

    def _goto_sheet(self, idx: int):
        if not self._sheets:
            return
        self._sheet_idx = max(0, min(len(self._sheets) - 1, idx))
        self._refresh_preview()

    def _refresh_preview(self):
        n = len(self._sheets)
        self.lbl_page.setText(f"{self._sheet_idx + 1} / {n}")
        self.btn_prev.setEnabled(self._sheet_idx > 0)
        self.btn_next.setEnabled(self._sheet_idx < n - 1)

        w_mm, h_mm = self._paper_dims()
        m_mm = MARGIN_MM.get(self.seg_margin.value(), 8.0)
        scale_mode = self.seg_scale.value() if self._source.kind in ("image", "pdf") else "fit"
        gray = self.seg_color.value() == "gray"
        nup = int(self.seg_nup.value()) if self._source.page_count() > 1 else 1

        self.canvas.set_state(
            self._source, self._sheets[self._sheet_idx],
            w_mm, h_mm, m_mm, scale_mode, gray, nup,
        )
        self._update_summary()

    def _update_summary(self):
        key = self.cmb_paper.currentData() or "a4"
        paper_short = key.upper() if key in ("a3", "a4", "a5", "b5") else _paper_spec(key)[2].split(" ")[0]
        orient_txt = t("pr_landscape") if self.seg_orient.value() == "landscape" else t("pr_portrait")
        w_mm, h_mm = self._paper_dims()
        self.lbl_badge.setText(f"{paper_short} · {int(round(w_mm))} × {int(round(h_mm))} mm")

        n = len(self._sheets)
        copies = 1 if self._is_pdf_export() else self.step_copies.value()
        if copies > 1:
            txt = t("pr_summary_sheets", paper=paper_short, orient=orient_txt, n=n * copies, c=copies)
        elif n == 1:
            txt = t("pr_summary_one", paper=paper_short, orient=orient_txt)
        else:
            txt = t("pr_summary_multi", paper=paper_short, orient=orient_txt, n=n)
        self.lbl_summary.setText(txt)

    # ---------------------------------------------------------------- gerçek yazdırma / PDF kaydetme
    def _do_print(self):
        pages = self._selected_pages()
        if not pages:
            return
        pdf_mode = self._is_pdf_export()
        out_pdf = ""
        if pdf_mode:
            stem = os.path.splitext(os.path.basename(self.path))[0]
            default_path = os.path.join(os.path.dirname(self.path), stem + ".pdf")
            out_pdf, _ = QFileDialog.getSaveFileName(self, t("pr_btn_pdf"), default_path, "PDF (*.pdf)")
            if not out_pdf:
                return

        printer_key = self.cmb_printer.currentData()
        prefs.set("last_printer", printer_key)

        try:
            self.export_to_printer(printer_key, out_pdf)
        except Exception as exc:
            QMessageBox.warning(self, t("pr_title"), t("pr_failed", err=str(exc)))
            return

        self.result_message = t("pr_pdf_saved") if pdf_mode else t("pr_printed")
        self.accept()

    def export_to_printer(self, printer_name: str, pdf_path: str = ""):
        """Geçerli ayarlarla fiziksel yazıcıya veya PDF dosyasına çizer."""
        is_pdf = bool(pdf_path) or printer_name == PDF_VIRTUAL_ID
        if is_pdf:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(pdf_path)
            printer.setResolution(300)
        else:
            info = self._printers.get(printer_name)
            printer = QPrinter(info, QPrinter.PrinterMode.HighResolution) if info else QPrinter(QPrinter.PrinterMode.HighResolution)
            if printer_name:
                printer.setPrinterName(printer_name)

        printer.setDocName(os.path.basename(self.path))
        key = self.cmb_paper.currentData() or "a4"
        landscape = self.seg_orient.value() == "landscape"
        orient = QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait
        layout = QPageLayout(_make_qpagesize(key), orient, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
        layout.setMode(QPageLayout.Mode.FullPageMode)
        printer.setPageLayout(layout)
        printer.setFullPage(True)

        gray = self.seg_color.value() == "gray"
        printer.setColorMode(QPrinter.ColorMode.GrayScale if gray else QPrinter.ColorMode.Color)

        if not is_pdf:
            printer.setCopyCount(self.step_copies.value())
            if self.box_duplex.isVisible():
                dup = self.cmb_duplex.currentData()
                if dup == "long":
                    printer.setDuplex(QPrinter.DuplexMode.DuplexLongSide)
                elif dup == "short":
                    printer.setDuplex(QPrinter.DuplexMode.DuplexShortSide)
                else:
                    printer.setDuplex(QPrinter.DuplexMode.DuplexNone)

        w_mm, h_mm = self._paper_dims()
        m_mm = MARGIN_MM.get(self.seg_margin.value(), 8.0)
        scale_mode = self.seg_scale.value() if self._source.kind in ("image", "pdf") else "fit"
        nup = int(self.seg_nup.value()) if self._source.page_count() > 1 else 1

        painter = QPainter()
        if not painter.begin(printer):
            raise RuntimeError("QPainter.begin(QPrinter) failed")
        try:
            pr = QRectF(printer.pageRect(QPrinter.Unit.DevicePixel))
            dpi = float(printer.resolution() or 300)
            for i, sheet_pages in enumerate(self._sheets):
                if i > 0:
                    printer.newPage()
                _paint_sheet(
                    painter, pr, self._source, sheet_pages,
                    w_mm, h_mm, m_mm, scale_mode, gray, nup, dpi,
                )
        finally:
            painter.end()

    # ---------------------------------------------------------------- stil & temizlik
    def _apply_style(self):
        bg = color("bg")
        surf = color("surface")
        surf_h = color("surface_hover")
        inp = color("input_bg")
        bd = color("input_border")
        tx = color("text")
        tx2 = color("text2")
        div = color("divider")
        btn_bg = color("button_bg")
        btn_fg = color("button_fg")
        dark = is_dark()
        btn_hover = "#dcdcdc" if dark else "#2a2a2a"
        seg_track = "#181818" if dark else "#ebebed"
        seg_active = "#323232" if dark else "#ffffff"
        seg_border = "rgba(255,255,255,0.10)" if dark else "rgba(0,0,0,0.09)"
        self.setStyleSheet(f"""
            #PrintDialog {{ background: {bg}; color: {tx}; }}
            #PrintScroll, #PrintForm {{ background: transparent; border: none; }}
            #PrintLabel {{ color: {tx2}; font-size: 12px; font-weight: 500; }}
            #PrintErr {{ color: #e5534b; font-size: 11px; }}
            #PrintPageNum {{ color: {tx}; font-size: 13px; font-weight: 500; }}
            #PrintBadge {{
                color: {tx2}; font-size: 11px; background: {surf};
                border-radius: 6px; padding: 4px 8px;
            }}
            #PrintSummary {{ color: {tx2}; font-size: 12px; }}
            #PrintSep {{ background: {div}; border: none; }}
            #PrintDialog QComboBox {{
                background: {surf}; color: {tx}; border: 1px solid {bd};
                border-radius: 8px; padding: 0 28px 0 10px; font-size: 13px;
            }}
            #PrintDialog QComboBox::drop-down {{ border: none; width: 0px; }}
            #PrintDialog QComboBox::down-arrow {{ image: none; width: 0px; height: 0px; }}
            #PrintDialog QComboBox:hover {{ background: {surf_h}; }}
            #PrintDialog QLineEdit {{
                background: {inp}; color: {tx}; border: 1px solid {bd};
                border-radius: 8px; padding: 0 10px; font-size: 13px;
            }}
            #PrintDialog QLineEdit#StepEdit {{
                background: transparent; color: {tx}; border: none;
                border-radius: 0px; font-size: 13px; font-weight: 500; padding: 0;
            }}
            #SegTrack, #Stepper {{
                background: {seg_track}; border: 1px solid {bd}; border-radius: 8px;
            }}
            #SegBtn {{
                background: transparent; color: {tx2}; border: 1px solid transparent;
                border-radius: 6px; font-size: 12px; font-weight: 500; padding: 0 4px; min-width: 0px;
            }}
            #SegBtn:hover {{ color: {tx}; }}
            #SegBtn:checked {{
                background: {seg_active}; color: {tx}; border: 1px solid {seg_border};
            }}
            #StepBtn {{
                background: transparent; color: {tx}; border: none;
                border-radius: 6px; font-size: 15px; font-weight: 600;
            }}
            #StepBtn:hover {{ background: {surf_h}; }}
            #StepBtn:disabled {{ color: {tx2}; }}
            #PaperCard {{
                background: {seg_track}; border: 1px solid {bd}; border-radius: 8px;
            }}
            #PaperCard:hover {{ background: {surf_h}; }}
            #PaperCard:checked {{
                background: {seg_active}; border: 1.5px solid {tx};
            }}
            #PaperMoreBtn {{
                background: transparent; color: {tx2}; border: 1px solid {bd};
                border-radius: 7px; font-size: 11px; font-weight: 500;
            }}
            #PaperMoreBtn:hover {{ background: {surf_h}; color: {tx}; }}
            #PrimaryBtn {{
                background: {btn_bg}; color: {btn_fg}; border: none;
                border-radius: 8px; font-size: 13px; font-weight: 600; padding: 0 18px;
            }}
            #PrimaryBtn:hover {{ background: {btn_hover}; }}
            #PrimaryBtn:disabled {{ background: {surf}; color: {tx2}; }}
            #SecondaryBtn {{
                background: {surf}; color: {tx}; border: 1px solid {bd};
                border-radius: 8px; font-size: 13px; font-weight: 500; padding: 0 16px;
            }}
            #SecondaryBtn:hover {{ background: {surf_h}; }}
        """)

    def closeEvent(self, e):
        self._source.close()
        super().closeEvent(e)

    def done(self, r):
        self._source.close()
        super().done(r)
