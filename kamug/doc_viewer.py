"""Salt okunur belge görüntüleyici: PDF, Excel/ODS/CSV, Metin/Markdown, Word/ODT/RTF,
PowerPoint/ODP, EPUB, CBZ/CBR, EML/ICS ve Yazı Tipi (TTF/OTF).

Tüm ağır kütüphaneler (pypdfium2, openpyxl, xlrd) tembel yüklenir; açılış hızına etkisi yoktur.
"""
import atexit
import io
import os
import re
import shutil
import tempfile
import threading
from collections import OrderedDict

from PyQt6.QtCore import Qt, QObject, QEvent, QAbstractTableModel, QModelIndex, QPointF, QRect, QSize, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QImage, QIntValidator, QPainter, QPainterPath, QPen, QPixmap, QFont, QFontDatabase,
    QKeySequence, QShortcut, QSyntaxHighlighter, QTextCharFormat, QTextDocument,
)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QLabel, QLineEdit,
    QScrollArea, QPlainTextEdit, QTextBrowser, QTextEdit, QTableView, QTabBar,
    QApplication, QHeaderView, QAbstractItemView, QFrame, QFileDialog, QInputDialog,
    QMessageBox, QPushButton,
)

from .doc_readers import (
    MAX_TEXT_MB, ArchivePasswordError, ArchiveReader, ComicArchive, _human_size,
    extract_comic_cover, extract_epub_cover, read_archive_entries, read_docx_html,
    read_dxf_geometry, read_eml_html, read_epub_html, read_fb2_html, read_geojson_html,
    read_gpx_html, read_ics_html, read_ipynb_html, read_kml_html, read_odp_html,
    read_odt_html, read_pptx_html, read_rtf_html, read_sheet_data, read_text_file,
    read_vcf_html,
)
from .formats import ARCHIVE_EXT, COMIC_EXT, DXF_EXT, FONT_EXT, PDF_EXT, SHEET_EXT, ext_of
from .i18n import t
from .theme import theme, color
from .widgets import IconButton


# PDFium (pdfium.dll) iş parçacığı güvenli değildir: tüm çağrılar bu kilitle sıraya girer
_PDFIUM_LOCK = threading.Lock()

# Arşiv içinden çift tıkla açılan geçici dosyalar (uygulama kapanana kadar silinmez; iç içe ZIP için şart)
_ARC_TMP_DIR = ""
_ARC_TMP_SEQ = 0


def _arc_extract_dir() -> str:
    global _ARC_TMP_DIR, _ARC_TMP_SEQ
    if not _ARC_TMP_DIR or not os.path.isdir(_ARC_TMP_DIR):
        _ARC_TMP_DIR = tempfile.mkdtemp(prefix="kamug_arc_")
        atexit.register(lambda d=_ARC_TMP_DIR: shutil.rmtree(d, ignore_errors=True))
    _ARC_TMP_SEQ += 1
    sub = os.path.join(_ARC_TMP_DIR, str(_ARC_TMP_SEQ))
    os.makedirs(sub, exist_ok=True)
    return sub


# ------------------------------------------------------------------ küçük resim üreticileri (iş parçacığı güvenli)
def render_pdf_thumb(path: str, w: int = 320, h: int = 180) -> QImage:
    """PDF'in ilk sayfasını küçük resim olarak QImage'e çizer (iş parçacığında güvenli)."""
    try:
        import pypdfium2 as pdfium
        with _PDFIUM_LOCK:
            doc = pdfium.PdfDocument(path)
            try:
                if len(doc) == 0:
                    return QImage()
                page = doc[0]
                try:
                    pw, ph = page.get_size()
                    scale = min(w / max(pw, 1.0), h / max(ph, 1.0)) * 1.5
                    scale = max(0.2, min(scale, 3.0))
                    bm = page.render(scale=scale)
                    try:
                        pil = bm.to_pil().convert("RGBA")
                        data = pil.tobytes("raw", "RGBA")
                        return QImage(data, pil.width, pil.height, pil.width * 4,
                                      QImage.Format.Format_RGBA8888).copy()
                    finally:
                        bm.close()
                finally:
                    page.close()
            finally:
                doc.close()
    except Exception:
        return QImage()


def _bytes_to_qimage(raw: bytes, max_w: int = 0, max_h: int = 0) -> QImage:
    if not raw:
        return QImage()
    img = QImage()
    if img.loadFromData(raw):
        if max_w > 0 and max_h > 0 and (img.width() > max_w or img.height() > max_h):
            img = img.scaled(max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        return img
    try:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            im = im.convert("RGBA")
            if max_w > 0 and max_h > 0:
                im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            data = im.tobytes("raw", "RGBA")
            return QImage(data, im.width, im.height, im.width * 4, QImage.Format.Format_RGBA8888).copy()
    except Exception:
        return QImage()


def render_dxf_thumb(path: str, w: int = 320, h: int = 180) -> QImage:
    """DXF 2B çizimini küçük resim olarak QImage'e çizer (iş parçacığında güvenli)."""
    try:
        geom = read_dxf_geometry(path)
        polys = geom["polylines"]
        if not polys:
            return QImage()
        minx, miny, maxx, maxy = geom["bounds"]
        bw = max(1e-6, maxx - minx)
        bh = max(1e-6, maxy - miny)
        pad = 12.0
        scale = min((w - 2 * pad) / bw, (h - 2 * pad) / bh)
        ox = (w - bw * scale) * 0.5 - minx * scale
        oy = (h + bh * scale) * 0.5 + miny * scale

        img = QImage(w, h, QImage.Format.Format_RGBA8888)
        img.fill(QColor(22, 22, 24))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        default_col = QColor(225, 228, 235)
        for pts, rgb in polys:
            col = QColor(*rgb) if rgb else default_col
            p.setPen(QPen(col, 1.1))
            pp = QPainterPath()
            pp.moveTo(ox + pts[0][0] * scale, oy - pts[0][1] * scale)
            for x, y in pts[1:]:
                pp.lineTo(ox + x * scale, oy - y * scale)
            p.drawPath(pp)
        p.end()
        return img
    except Exception:
        return QImage()


def render_doc_thumb(path: str, w: int = 320, h: int = 180) -> QImage:
    """PDF, CBZ, EPUB veya DXF belgesi için küçük resim üretir (iş parçacığında güvenli)."""
    e = ext_of(path)
    if e in PDF_EXT:
        return render_pdf_thumb(path, w, h)
    if e in COMIC_EXT:
        return _bytes_to_qimage(extract_comic_cover(path), w, h)
    if e == ".epub":
        return _bytes_to_qimage(extract_epub_cover(path), w, h)
    if e in DXF_EXT:
        return render_dxf_thumb(path, w, h)
    return QImage()


# ------------------------------------------------------------------ akıcı kaydırma + Ctrl+tekerlek yakınlaştırma
class _SmoothScrollFilter(QObject):
    """QAbstractScrollArea (QScrollArea / QPlainTextEdit / QTextBrowser / QTableView) için:
    - Ctrl+tekerlek → on_zoom(çarpan)
    - Normal tekerlek → 60 fps hedefli yumuşak dikey kaydırma (Shift ile yatay)
    """

    def __init__(self, area, on_zoom=None):
        super().__init__(area)
        self._area = area
        self._on_zoom = on_zoom
        self._target = 0.0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(12)
        self._timer.timeout.connect(self._tick)
        area.viewport().installEventFilter(self)
        area.installEventFilter(self)
        area.verticalScrollBar().sliderPressed.connect(self.stop)

    def stop(self):
        self._active = False
        self._timer.stop()

    def eventFilter(self, obj, ev):
        if ev.type() != QEvent.Type.Wheel:
            return False
        try:
            if obj is not self._area.viewport() and obj is not self._area:
                return False
        except RuntimeError:
            return False
        mods = ev.modifiers()
        dy = ev.angleDelta().y()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if self._on_zoom is not None and dy:
                self.stop()
                self._on_zoom(1.12 if dy > 0 else 1.0 / 1.12)
                ev.accept()
                return True
            return False
        # Dokunmatik yüzey (pixelDelta) zaten pürüzsüz gelir: doğrudan uygula
        pdy = ev.pixelDelta().y()
        if pdy and not dy:
            self.stop()
            sb = self._area.verticalScrollBar()
            sb.setValue(sb.value() - pdy)
            ev.accept()
            return True
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return False
        if not dy:
            return False
        sb = self._area.verticalScrollBar()
        if sb.maximum() <= sb.minimum():
            return False
        step = -dy * 1.15
        if not self._active:
            self._target = float(sb.value()) + step
            self._active = True
            self._timer.start()
        else:
            self._target += step
        self._target = max(float(sb.minimum()), min(float(sb.maximum()), self._target))
        ev.accept()
        return True

    def _tick(self):
        sb = self._area.verticalScrollBar()
        cur = float(sb.value())
        diff = self._target - cur
        if abs(diff) < 0.6:
            sb.setValue(int(round(self._target)))
            self.stop()
            return
        move = diff * 0.18
        if abs(move) < 1.0:
            move = 1.0 if diff > 0 else -1.0
        nxt = cur + move
        sb.setValue(int(round(nxt)))
        if sb.value() == int(round(cur)) and abs(move) >= 1.0:
            self.stop()


class _PageInput(QLineEdit):
    """Ok tuşsuz, sade sayfa numarası kutusu (QSpinBox yerine)."""

    def __init__(self, parent=None):
        super().__init__("1", parent)
        self.setObjectName("DocPageInput")
        self._min = 1
        self._max = 1
        self._val = 1
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(46, 26)
        self._validator = QIntValidator(1, 1, self)
        self.setValidator(self._validator)

    def setMinimum(self, v: int):
        self._min = int(v)
        self._validator.setBottom(self._min)

    def setMaximum(self, v: int):
        self._max = max(self._min, int(v))
        self._validator.setTop(self._max)
        self.setFixedWidth(54 if self._max >= 1000 else 46)

    def value(self) -> int:
        txt = self.text().strip()
        if txt.isdigit():
            self._val = max(self._min, min(self._max, int(txt)))
        return self._val

    def setValue(self, v: int):
        self._val = max(self._min, min(self._max, int(v)))
        if not self.hasFocus():
            self.setText(str(self._val))

    def focusOutEvent(self, e):
        self.setText(str(self.value()))
        super().focusOutEvent(e)


# ------------------------------------------------------------------ arama şeridi
class _FindBar(QWidget):
    search_next = pyqtSignal(str, bool)   # metin, geri_mi
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(6)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText(t("doc_find_ph"))
        self.edit.returnPressed.connect(lambda: self.search_next.emit(self.edit.text(), False))
        self.lbl = QLabel("", self)
        self.lbl.setObjectName("Secondary")
        b_prev = IconButton("chevron_left", t("prev_tip"), 28, 16)
        b_next = IconButton("chevron_right", t("next_tip"), 28, 16)
        b_close = IconButton("close", t("close"), 28, 16)
        b_prev.clicked.connect(lambda: self.search_next.emit(self.edit.text(), True))
        b_next.clicked.connect(lambda: self.search_next.emit(self.edit.text(), False))
        b_close.clicked.connect(self.close_bar)
        lay.addWidget(self.edit, 1)
        lay.addWidget(self.lbl)
        lay.addWidget(b_prev)
        lay.addWidget(b_next)
        lay.addWidget(b_close)
        self.hide()

    def open_bar(self):
        self.show()
        self.edit.setFocus()
        self.edit.selectAll()

    def close_bar(self):
        self.hide()
        self.lbl.setText("")
        self.closed.emit()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close_bar()
            return
        super().keyPressEvent(e)


# ------------------------------------------------------------------ PDF görünümü
class _PdfPageWidget(QLabel):
    """Tek PDF sayfası yer tutucusu; yalnızca ekrana yaklaştığında çizilir."""
    def __init__(self, idx, w_pt, h_pt, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.w_pt = max(1.0, float(w_pt))
        self.h_pt = max(1.0, float(h_pt))
        self.rendered_scale = 0.0
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: #ffffff; border: 1px solid rgba(128,128,128,0.25);")

    def set_scale_size(self, scale):
        self.setFixedSize(max(16, int(round(self.w_pt * scale))), max(16, int(round(self.h_pt * scale))))


class _PdfView(QWidget):
    print_requested = pyqtSignal()
    _page_ready = pyqtSignal(int, int, float, float, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._doc = None
        self._scale = 1.25
        self._fit_width = True
        self._pages = []
        self._cache = OrderedDict()   # page_idx -> scale
        self._render_gen = 0
        self._pending_pages = set()
        self._search_hits = []
        self._search_pos = -1
        self._page_ready.connect(self._on_page_ready)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Üst araç şeridi
        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.btn_prev = IconButton("chevron_left", t("prev_tip"), 30, 18)
        self.btn_next = IconButton("chevron_right", t("next_tip"), 30, 18)
        self.spin_page = _PageInput(bar)
        self.lbl_total = QLabel("/ 0", bar)
        self.lbl_total.setObjectName("Secondary")
        self.btn_prev.clicked.connect(lambda: self.goto_page(self.spin_page.value() - 2))
        self.btn_next.clicked.connect(lambda: self.goto_page(self.spin_page.value()))
        self.spin_page.returnPressed.connect(lambda: (self.goto_page(self.spin_page.value() - 1), self.spin_page.clearFocus()))

        self.btn_zout = IconButton("zoom_out", t("zoom_out"), 30, 18)
        self.lbl_zoom = QLabel("100%", bar)
        self.lbl_zoom.setFixedWidth(48)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_zin = IconButton("zoom_in", t("zoom_in"), 30, 18)
        self.btn_fit = IconButton("fit", t("fit"), 30, 18)
        self.btn_find = IconButton("search", t("doc_find_ph"), 30, 18)
        self.btn_print = IconButton("print", t("act_print") + " (Ctrl+P)", 30, 18)
        self.btn_zout.clicked.connect(lambda: self.zoom_by(0.85))
        self.btn_zin.clicked.connect(lambda: self.zoom_by(1.18))
        self.btn_fit.clicked.connect(self.reset_view)
        self.btn_find.clicked.connect(lambda: self.find_bar.open_bar())
        self.btn_print.clicked.connect(self.print_requested.emit)

        for w in (self.btn_prev, self.spin_page, self.lbl_total, self.btn_next):
            bl.addWidget(w)
        bl.addStretch(1)
        for w in (self.btn_zout, self.lbl_zoom, self.btn_zin, self.btn_fit, self.btn_find, self.btn_print):
            bl.addWidget(w)
        lay.addWidget(bar)

        self.find_bar = _FindBar(self)
        self.find_bar.search_next.connect(self._find)
        lay.addWidget(self.find_bar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.container = QWidget()
        self._col = QVBoxLayout(self.container)
        self._col.setContentsMargins(16, 16, 16, 16)
        self._col.setSpacing(14)
        self._col.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.container)
        self.scroll.verticalScrollBar().valueChanged.connect(self._schedule_render)
        self._smooth = _SmoothScrollFilter(self.scroll, on_zoom=self.zoom_by)
        lay.addWidget(self.scroll, 1)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(30)
        self._render_timer.timeout.connect(self._render_visible)

    def _reset_container(self):
        old = self.scroll.takeWidget()
        if old is not None:
            old.hide()
            old.deleteLater()
        self.container = QWidget()
        self._col = QVBoxLayout(self.container)
        self._col.setContentsMargins(16, 16, 16, 16)
        self._col.setSpacing(14)
        self._col.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.container)

    def clear(self):
        self._render_gen += 1
        self._pending_pages.clear()
        self._smooth.stop()
        self._render_timer.stop()
        self.find_bar.close_bar()
        self._cache.clear()
        self._search_hits = []
        self._search_pos = -1
        sb = self.scroll.verticalScrollBar()
        sb.blockSignals(True)
        self._pages = []
        self._reset_container()
        sb.setValue(0)
        sb.blockSignals(False)
        if self._doc is not None:
            doc, self._doc = self._doc, None
            with _PDFIUM_LOCK:
                try:
                    doc.close()
                except Exception:
                    pass

    def load(self, path: str):
        self.clear()
        import pypdfium2 as pdfium
        with _PDFIUM_LOCK:
            doc = pdfium.PdfDocument(path)
            n = len(doc)
            if n == 0:
                doc.close()
                raise ValueError("empty pdf")
            sizes = [doc.get_page_size(i) for i in range(n)]
        self._doc = doc
        self.spin_page.blockSignals(True)
        self.spin_page.setMaximum(n)
        self.spin_page.setValue(1)
        self.spin_page.blockSignals(False)
        self.lbl_total.setText(f"/ {n}")
        for i, (w_pt, h_pt) in enumerate(sizes):
            pw = _PdfPageWidget(i, w_pt, h_pt, self.container)
            self._pages.append(pw)
            self._col.addWidget(pw, 0, Qt.AlignmentFlag.AlignHCenter)
        self._fit_width = False
        self._scale = min(self._compute_fit_scale(), 0.75 * 1.333)
        self._apply_scale()
        self.scroll.verticalScrollBar().setValue(0)
        self._schedule_render()

    def _compute_fit_scale(self):
        if not self._pages:
            return 1.25
        avail = max(240, self.scroll.viewport().width() - 48)
        w0 = self._pages[0].w_pt
        return max(0.3, min(3.5, avail / max(1.0, w0)))

    def _apply_scale(self):
        self._render_gen += 1
        self._pending_pages.clear()
        if self._fit_width:
            self._scale = self._compute_fit_scale()
        self.lbl_zoom.setText(f"{int(round(self._scale * 100 / 1.333))}%")
        for pw in self._pages:
            pw.set_scale_size(self._scale)
            pw.rendered_scale = 0.0
        self._cache.clear()
        self._schedule_render()

    def zoom_by(self, factor: float):
        self._smooth.stop()
        sb = self.scroll.verticalScrollBar()
        old_h = max(1, self.container.height())
        ratio = (sb.value() + self.scroll.viewport().height() * 0.5) / old_h
        self._fit_width = False
        self._scale = max(0.35, min(4.5, self._scale * factor))
        self._apply_scale()
        self._col.activate()
        new_h = max(1, self.container.sizeHint().height())
        sb.setValue(max(0, int(round(ratio * new_h - self.scroll.viewport().height() * 0.5))))

    def reset_view(self):
        self._smooth.stop()
        self._fit_width = False
        self._scale = min(self._compute_fit_scale(), 0.75 * 1.333)
        self._apply_scale()

    def goto_page(self, idx: int):
        if not self._pages:
            return
        self._smooth.stop()
        idx = max(0, min(len(self._pages) - 1, idx))
        pw = self._pages[idx]
        self.scroll.verticalScrollBar().setValue(max(0, pw.y() - 12))
        self.spin_page.blockSignals(True)
        self.spin_page.setValue(idx + 1)
        self.spin_page.blockSignals(False)
        self._schedule_render()

    def _schedule_render(self):
        self._render_timer.start()

    def _render_visible(self):
        if self._doc is None or not self._pages:
            return
        self._col.activate()
        vp = self.scroll.viewport()
        top = self.scroll.verticalScrollBar().value()
        bot = top + max(1, vp.height())
        cur = 0
        vis = []
        # Geometri henüz yerleşmemişse bile pw.y()==0 tuzağına düşmemek için kümülatif y hesapla
        y = 16
        gap = self._col.spacing()
        for i, pw in enumerate(self._pages):
            h = max(16, pw.height())
            y0, y1 = y, y + h
            y = y1 + gap
            if y1 >= top - 400 and y0 <= bot + 400:
                vis.append(i)
            if y0 <= top + max(1, vp.height()) // 3:
                cur = i
        if len(vis) > 8:
            vis = vis[:8]
        self.spin_page.blockSignals(True)
        self.spin_page.setValue(cur + 1)
        self.spin_page.blockSignals(False)
        dpr = max(1.0, self.devicePixelRatioF())
        need = []
        for i in vis:
            if i >= len(self._pages) or self._doc is None:
                break
            pw = self._pages[i]
            if abs(pw.rendered_scale - self._scale) < 1e-3:
                self._cache.move_to_end(i, last=True)
                continue
            if i not in self._pending_pages:
                self._pending_pages.add(i)
                need.append(i)
        if need:
            gen = self._render_gen
            doc = self._doc
            scale = self._scale

            def _bg_render():
                for idx in need:
                    if gen != self._render_gen or doc is not self._doc:
                        return
                    try:
                        with _PDFIUM_LOCK:
                            if gen != self._render_gen or doc is not self._doc or idx >= len(doc):
                                return
                            page = doc[idx]
                            try:
                                bm = page.render(scale=scale * dpr)
                                try:
                                    pil = bm.to_pil().convert("RGBA")
                                    data = pil.tobytes("raw", "RGBA")
                                    qimg = QImage(data, pil.width, pil.height, pil.width * 4,
                                                  QImage.Format.Format_RGBA8888).copy()
                                finally:
                                    bm.close()
                            finally:
                                page.close()
                        if not qimg.isNull() and gen == self._render_gen:
                            try:
                                self._page_ready.emit(gen, idx, scale, dpr, qimg)
                            except RuntimeError:
                                return
                    except Exception:
                        continue

            threading.Thread(target=_bg_render, daemon=True).start()
        # Bellekte en fazla 24 sayfa tut
        while len(self._cache) > 24:
            old_i, _ = self._cache.popitem(last=False)
            if old_i not in vis and old_i < len(self._pages):
                self._pages[old_i].clear()
                self._pages[old_i].rendered_scale = 0.0

    def _on_page_ready(self, gen: int, idx: int, scale: float, dpr: float, qimg: QImage):
        self._pending_pages.discard(idx)
        if gen != self._render_gen or self._doc is None or idx >= len(self._pages):
            return
        if abs(scale - self._scale) > 1e-3:
            return
        pw = self._pages[idx]
        pm = QPixmap.fromImage(qimg)
        pm.setDevicePixelRatio(dpr)
        pw.setPixmap(pm)
        pw.rendered_scale = scale
        self._cache[idx] = scale
        self._cache.move_to_end(idx, last=True)

    def _find(self, query: str, back: bool):
        if self._doc is None or not query.strip():
            self.find_bar.lbl.setText("")
            return
        q = query.strip().lower()
        if not self._search_hits or getattr(self, "_last_q", "") != q:
            self._last_q = q
            self._search_hits = []
            with _PDFIUM_LOCK:
                n_pages = len(self._doc) if self._doc is not None else 0
                for i in range(n_pages):
                    try:
                        page = self._doc[i]
                        try:
                            tp = page.get_textpage()
                            try:
                                txt = tp.get_text_range()
                                if q in txt.lower():
                                    self._search_hits.append(i)
                            finally:
                                tp.close()
                        finally:
                            page.close()
                    except Exception:
                        continue
            self._search_pos = -1
        if not self._search_hits:
            self.find_bar.lbl.setText(t("doc_find_none"))
            return
        step = -1 if back else 1
        self._search_pos = (self._search_pos + step) % len(self._search_hits)
        pg = self._search_hits[self._search_pos]
        self.find_bar.lbl.setText(f"{self._search_pos + 1} / {len(self._search_hits)}")
        self.goto_page(pg)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._fit_width and self._pages:
            self._apply_scale()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.12 if e.angleDelta().y() > 0 else 0.89)
            e.accept()
            return
        super().wheelEvent(e)


# ------------------------------------------------------------------ Excel / CSV görünümü
class _SheetTableModel(QAbstractTableModel):
    def __init__(self, rows=None, parent=None):
        super().__init__(parent)
        self._rows = rows or []
        self._cols = max((len(r) for r in self._rows), default=0)

    def set_rows(self, rows):
        self.beginResetModel()
        self._rows = rows
        self._cols = max((len(r) for r in rows), default=0)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return self._cols

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            r, c = index.row(), index.column()
            row = self._rows[r]
            return row[c] if c < len(row) else ""
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Vertical:
            return str(section + 1)
        # Excel sütun harfleri (A, B, ..., Z, AA, ...)
        n, s = section, ""
        while True:
            s = chr(65 + (n % 26)) + s
            n = n // 26 - 1
            if n < 0:
                break
        return s


class _SheetView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._sheets = []
        self._find_pos = (-1, -1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.lbl_info = QLabel("", bar)
        self.lbl_info.setObjectName("Secondary")
        self.btn_find = IconButton("search", t("doc_find_ph"), 30, 18)
        self.btn_find.clicked.connect(lambda: self.find_bar.open_bar())
        bl.addWidget(self.lbl_info)
        bl.addStretch(1)
        bl.addWidget(self.btn_find)
        lay.addWidget(bar)

        self.find_bar = _FindBar(self)
        self.find_bar.search_next.connect(self._find)
        lay.addWidget(self.find_bar)

        self.model = _SheetTableModel(parent=self)
        self.table = QTableView(self)
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._smooth = _SmoothScrollFilter(self.table)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setDefaultSectionSize(110)
        self.table.verticalHeader().setDefaultSectionSize(24)
        lay.addWidget(self.table, 1)

        self.tabs = QTabBar(self)
        self.tabs.setExpanding(False)
        self.tabs.currentChanged.connect(self._on_tab)
        lay.addWidget(self.tabs)

        QShortcut(QKeySequence.StandardKey.Copy, self.table, self._copy_selection)

    def clear(self):
        self._sheets = []
        self._find_q = ""
        self._find_hits = []
        self._find_pos = (-1, -1)
        self.find_bar.close_bar()
        self.model.set_rows([])
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.lbl_info.setText("")

    def load(self, path: str):
        self.clear()
        self._sheets = read_sheet_data(path)
        for name, _ in self._sheets:
            self.tabs.addTab(name)
        self.tabs.setVisible(len(self._sheets) > 1)
        if self._sheets:
            self._on_tab(0)

    def _on_tab(self, idx: int):
        if idx < 0 or idx >= len(self._sheets):
            return
        rows = self._sheets[idx][1]
        self.model.set_rows(rows)
        self._find_q = ""
        self._find_hits = []
        self._find_pos = (-1, -1)
        self.lbl_info.setText(t("doc_rows_cols", r=len(rows), c=self.model.columnCount()))
        # İlk 80 satırdan makul sütun genişliği hesapla
        fm = self.table.fontMetrics()
        for c in range(min(self.model.columnCount(), 60)):
            w = 64
            for r in range(min(len(rows), 80)):
                if c < len(rows[r]) and rows[r][c]:
                    w = max(w, min(320, fm.horizontalAdvance(rows[r][c][:60]) + 22))
            self.table.setColumnWidth(c, w)

    def _copy_selection(self):
        idxs = self.table.selectionModel().selectedIndexes()
        if not idxs:
            return
        by_row = {}
        for ix in idxs:
            by_row.setdefault(ix.row(), {})[ix.column()] = str(ix.data() or "")
        cols = sorted({ix.column() for ix in idxs})
        lines = ["\t".join(by_row[r].get(c, "") for c in cols) for r in sorted(by_row)]
        QApplication.clipboard().setText("\n".join(lines))

    def _find(self, query: str, back: bool):
        q = query.strip().lower()
        if not q or not self.model._rows:
            self.find_bar.lbl.setText("")
            return
        if q != getattr(self, "_find_q", ""):
            self._find_q = q
            self._find_hits = [
                (r, c)
                for r, row in enumerate(self.model._rows)
                for c, val in enumerate(row)
                if q in val.lower()
            ]
        hits = self._find_hits
        if not hits:
            self.find_bar.lbl.setText(t("doc_find_none"))
            return
        r0, c0 = self._find_pos
        cur_i = hits.index((r0, c0)) if (r0, c0) in hits else -1
        nxt = (cur_i + (-1 if back else 1)) % len(hits)
        r, c = hits[nxt]
        self._find_pos = (r, c)
        self.find_bar.lbl.setText(f"{nxt + 1} / {len(hits)}")
        ix = self.model.index(r, c)
        self.table.setCurrentIndex(ix)
        self.table.scrollTo(ix, QAbstractItemView.ScrollHint.PositionAtCenter)


# ------------------------------------------------------------------ Notepad++ tarzı kod görünümü
_CODE_KW = {
    "py": "and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield True False None",
    "c": "auto break case char const continue default do double else enum extern float for goto if inline int long register return short signed sizeof static struct switch typedef union unsigned void volatile while class namespace template typename public private protected virtual override new delete try catch throw nullptr true false using include define",
    "cs": "abstract as base bool break byte case catch char checked class const continue decimal default delegate do double else enum event explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock long namespace new null object operator out override params private protected public readonly ref return sbyte sealed short sizeof static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using var virtual void volatile while async await",
    "js": "async await break case catch class const continue debugger default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while with yield true false null undefined interface type enum",
    "java": "abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for goto if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null",
    "go": "break case chan const continue default defer else fallthrough for func go goto if import interface map package range return select struct switch type var true false nil",
    "rs": "as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod move mut pub ref return self Self static struct super trait true type unsafe use where while",
    "sql": "SELECT FROM WHERE INSERT INTO UPDATE DELETE CREATE DROP ALTER TABLE INDEX VIEW JOIN LEFT RIGHT INNER OUTER ON GROUP ORDER BY HAVING LIMIT OFFSET AS AND OR NOT IN IS NULL LIKE UNION DISTINCT VALUES SET PRIMARY KEY FOREIGN REFERENCES",
    "sh": "if then else elif fi for while do done case esac in function return export local set unset echo exit",
    "ps": "if elseif else for foreach while do until switch break continue function param return try catch finally throw true false null",
}
_EXT_LANG = {
    ".py": "py", ".c": "c", ".h": "c", ".cpp": "c", ".hpp": "c", ".cs": "cs",
    ".js": "js", ".jsx": "js", ".tsx": "js", ".java": "java", ".kt": "java",
    ".swift": "java", ".go": "go", ".rs": "rs", ".php": "js", ".rb": "py", ".r": "py",
    ".sql": "sql", ".sh": "sh", ".bat": "sh", ".ps1": "ps",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "ini",
    ".ini": "ini", ".cfg": "ini", ".conf": "ini", ".env": "ini",
    ".html": "xml", ".htm": "xml", ".xml": "xml", ".css": "css", ".scss": "css",
    ".pem": "pem",
}


class _CodeHighlighter(QSyntaxHighlighter):
    """Hafif, bağımlılıksız sözdizimi renklendirici (koyu ve açık temaya uyumlu)."""

    def __init__(self, doc):
        super().__init__(doc)
        self._lang = ""
        self._rules = []

    def set_language(self, ext: str):
        self._lang = _EXT_LANG.get(ext, "")
        self._rebuild()
        self.rehighlight()

    def _fmt(self, hex_col: str, bold: bool = False, italic: bool = False):
        f = QTextCharFormat()
        f.setForeground(QColor(hex_col))
        if bold:
            f.setFontWeight(QFont.Weight.Bold)
        if italic:
            f.setFontItalic(True)
        return f

    def _rebuild(self):
        self._rules = []
        if not self._lang:
            return
        dark = QColor(color("bg")).lightness() < 128
        c_kw = "#569cd6" if dark else "#005cc5"
        c_str = "#ce9178" if dark else "#a31515"
        c_num = "#b5cea8" if dark else "#098658"
        c_cmt = "#6a9955" if dark else "#5c6a72"
        c_key = "#9cdcfe" if dark else "#0451a5"
        c_tag = "#4ec9b0" if dark else "#22863a"

        f_kw = self._fmt(c_kw, bold=True)
        f_str = self._fmt(c_str)
        f_num = self._fmt(c_num)
        f_cmt = self._fmt(c_cmt, italic=True)
        f_key = self._fmt(c_key)
        f_tag = self._fmt(c_tag, bold=True)

        lang = self._lang
        if lang == "json":
            self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"(?=\s*:)'), f_key))
            self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"'), f_str))
            self._rules.append((re.compile(r"\b(?:true|false|null)\b"), f_kw))
            self._rules.append((re.compile(r"\b-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), f_num))
        elif lang in ("yaml", "ini"):
            self._rules.append((re.compile(r"^\s*\[[^\]]+\]"), f_tag))
            self._rules.append((re.compile(r"^\s*([A-Za-z0-9_.-]+)(?=\s*[:=])"), f_key))
            self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''), f_str))
            self._rules.append((re.compile(r"\b(?:true|false|null|yes|no)\b", re.I), f_kw))
            self._rules.append((re.compile(r"\b-?\d+(?:\.\d+)?\b"), f_num))
            self._rules.append((re.compile(r"(?:^|\s)[#;].*$"), f_cmt))
        elif lang == "xml":
            self._rules.append((re.compile(r"</?[A-Za-z0-9_:-]+|/?>"), f_tag))
            self._rules.append((re.compile(r"\b[A-Za-z0-9_:-]+(?=\s*=)"), f_key))
            self._rules.append((re.compile(r'"[^"]*"|\'[^\']*\''), f_str))
            self._rules.append((re.compile(r"<!--.*?-->"), f_cmt))
        elif lang == "css":
            self._rules.append((re.compile(r"[.#][A-Za-z0-9_-]+"), f_tag))
            self._rules.append((re.compile(r"\b[a-z-]+(?=\s*:)"), f_key))
            self._rules.append((re.compile(r'"[^"]*"|\'[^\']*\''), f_str))
            self._rules.append((re.compile(r"#[0-9a-fA-F]{3,8}\b|\b\d+(?:\.\d+)?(?:px|em|rem|%|vh|vw|s|ms)?\b"), f_num))
            self._rules.append((re.compile(r"/\*.*?\*/|//.*$"), f_cmt))
        elif lang == "pem":
            self._rules.append((re.compile(r"^-----BEGIN [^-]+-----$|^-----END [^-]+-----$"), f_tag))
        else:
            kws = _CODE_KW.get(lang, "")
            if kws:
                flags = re.IGNORECASE if lang == "sql" else 0
                pat = r"\b(?:" + "|".join(kws.split()) + r")\b"
                self._rules.append((re.compile(pat, flags), f_kw))
            self._rules.append((re.compile(r"\b0x[0-9a-fA-F]+\b|\b\d+(?:\.\d+)?\b"), f_num))
            # String ve yorumu tek geçişte eşle: string içindeki '#' veya '//' yorum sanılmasın
            str_pat = r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
            if lang in ("py", "sh", "ps"):
                cmt_pat = r"#.*$"
            elif lang == "sql":
                cmt_pat = r"--.*$"
            else:
                cmt_pat = r"//.*$|/\*.*?\*/"
            self._rules.append((re.compile(f"(?P<str>{str_pat})|(?P<cmt>{cmt_pat})"), (f_str, f_cmt)))

    def highlightBlock(self, text: str):
        if not self._rules or len(text) > 4000:
            return
        for rx, fmt in self._rules:
            if isinstance(fmt, tuple):
                f_str, f_cmt = fmt
                for m in rx.finditer(text):
                    self.setFormat(m.start(), m.end() - m.start(), f_str if m.lastgroup == "str" else f_cmt)
            else:
                for m in rx.finditer(text):
                    self.setFormat(m.start(), m.end() - m.start(), fmt)


class _LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self._ed = editor

    def sizeHint(self):
        return QSize(self._ed.gutter_width(), 0)

    def paintEvent(self, e):
        self._ed.paint_gutter(e)


class _CodeEditor(QPlainTextEdit):
    """Satır numaralı ve geçerli satır vurgulu salt okunur kod/metin görünümü."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._gutter = _LineNumberArea(self)
        self.highlighter = _CodeHighlighter(self.document())
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._update_gutter_width()

    def gutter_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, _=0):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _update_gutter(self, rect, dy):
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self._gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def _highlight_current_line(self):
        sel = QTextEdit.ExtraSelection()
        c = QColor(color("text"))
        c.setAlpha(18)
        sel.format.setBackground(c)
        sel.format.setProperty(QTextCharFormat.Property.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])

    def paint_gutter(self, event):
        p = QPainter(self._gutter)
        bg = QColor(color("surface"))
        fg = QColor(color("text"))
        fg.setAlpha(120)
        p.fillRect(event.rect(), bg)
        p.setPen(fg)
        p.setFont(self.font())
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bot = top + round(self.blockBoundingRect(block).height())
        w = self._gutter.width() - 8
        h = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bot >= event.rect().top():
                p.drawText(0, top, w, h, Qt.AlignmentFlag.AlignRight, str(num + 1))
            block = block.next()
            top = bot
            bot = top + round(self.blockBoundingRect(block).height())
            num += 1
        p.end()

    def refresh_theme(self):
        self.highlighter._rebuild()
        self.highlighter.rehighlight()
        self._highlight_current_line()
        self._gutter.update()


# ------------------------------------------------------------------ Metin / Markdown / DOCX görünümü
class _TextView(QWidget):
    print_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pt_size = 11
        self._is_rich = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.lbl_warn = QLabel("", bar)
        self.lbl_warn.setObjectName("Secondary")
        self.btn_wrap = IconButton("notes", t("doc_wrap"), 30, 18)
        self.btn_wrap.setCheckable(True)
        self.btn_wrap.setChecked(True)
        self.btn_wrap.toggled.connect(self._set_wrap)
        self.btn_zout = IconButton("zoom_out", t("zoom_out"), 30, 18)
        self.btn_zin = IconButton("zoom_in", t("zoom_in"), 30, 18)
        self.btn_find = IconButton("search", t("doc_find_ph"), 30, 18)
        self.btn_print = IconButton("print", t("act_print") + " (Ctrl+P)", 30, 18)
        self.btn_zout.clicked.connect(lambda: self.zoom_by(0.9))
        self.btn_zin.clicked.connect(lambda: self.zoom_by(1.12))
        self.btn_find.clicked.connect(lambda: self.find_bar.open_bar())
        self.btn_print.clicked.connect(self.print_requested.emit)
        bl.addWidget(self.lbl_warn)
        bl.addStretch(1)
        for w in (self.btn_wrap, self.btn_zout, self.btn_zin, self.btn_find, self.btn_print):
            bl.addWidget(w)
        lay.addWidget(bar)

        self.find_bar = _FindBar(self)
        self.find_bar.search_next.connect(self._find)
        lay.addWidget(self.find_bar)

        self.stack = QStackedWidget(self)
        self.plain = _CodeEditor(self)
        self.rich = QTextBrowser(self)
        self.rich.setOpenExternalLinks(False)
        self.rich.setFrameShape(QFrame.Shape.NoFrame)
        self.stack.addWidget(self.plain)
        self.stack.addWidget(self.rich)
        self._smooth_plain = _SmoothScrollFilter(self.plain, on_zoom=self.zoom_by)
        self._smooth_rich = _SmoothScrollFilter(self.rich, on_zoom=self.zoom_by)
        lay.addWidget(self.stack, 1)
        self._apply_font()

    def _apply_font(self):
        f_mono = QFont("Consolas", self._pt_size)
        self.plain.setFont(f_mono)
        self.plain._update_gutter_width()
        f_ui = QFont(QApplication.font().family(), self._pt_size)
        self.rich.setFont(f_ui)

    def _set_wrap(self, on):
        mode = QPlainTextEdit.LineWrapMode.WidgetWidth if on else QPlainTextEdit.LineWrapMode.NoWrap
        self.plain.setLineWrapMode(mode)

    def clear(self):
        self.find_bar.close_bar()
        self.plain.clear()
        self.rich.clear()
        self.lbl_warn.setText("")

    def load(self, path: str):
        self.clear()
        e = ext_of(path)
        rich_readers = {
            ".docx": read_docx_html,
            ".odt": read_odt_html,
            ".pptx": read_pptx_html,
            ".odp": read_odp_html,
            ".epub": read_epub_html,
            ".fb2": read_fb2_html,
            ".rtf": read_rtf_html,
            ".eml": read_eml_html,
            ".ics": read_ics_html,
            ".vcf": read_vcf_html,
            ".ipynb": read_ipynb_html,
            ".kml": read_kml_html,
            ".geojson": read_geojson_html,
            ".gpx": read_gpx_html,
        }
        if e in rich_readers:
            self._is_rich = True
            self.rich.setHtml(rich_readers[e](path))
            self.stack.setCurrentWidget(self.rich)
            self.btn_wrap.hide()
        elif e in (".md", ".markdown"):
            self._is_rich = True
            txt, trunc = read_text_file(path)
            self.rich.setMarkdown(txt)
            self.stack.setCurrentWidget(self.rich)
            self.btn_wrap.hide()
            if trunc:
                self.lbl_warn.setText(t("doc_truncated", mb=MAX_TEXT_MB))
        else:
            self._is_rich = False
            txt, trunc = read_text_file(path)
            self.plain.highlighter.set_language(e)
            self.plain.setPlainText(txt)
            self.stack.setCurrentWidget(self.plain)
            self.btn_wrap.show()
            if trunc:
                self.lbl_warn.setText(t("doc_truncated", mb=MAX_TEXT_MB))

    def zoom_by(self, factor: float):
        self._pt_size = max(7, min(32, int(round(self._pt_size * factor)) + (1 if factor > 1 and int(round(self._pt_size * factor)) == self._pt_size else (-1 if factor < 1 and int(round(self._pt_size * factor)) == self._pt_size else 0))))
        self._apply_font()

    def reset_view(self):
        self._pt_size = 11
        self._apply_font()

    def _find(self, query: str, back: bool):
        if not query:
            self.find_bar.lbl.setText("")
            return
        w = self.rich if self._is_rich else self.plain
        flags = QTextDocument.FindFlag.FindBackward if back else QTextDocument.FindFlag(0)
        ok = w.find(query, flags)
        if not ok:
            # Baştan/sondan sar
            cur = w.textCursor()
            cur.movePosition(cur.MoveOperation.End if back else cur.MoveOperation.Start)
            w.setTextCursor(cur)
            ok = w.find(query, flags)
        if not ok:
            self.find_bar.lbl.setText(t("doc_find_none"))
            return
        # Eşleşme sırasını ve toplamını göster (Notepad++ tarzı)
        full = w.toPlainText()
        ql = query.lower()
        fl = full.lower()
        total = fl.count(ql)
        if total > 0:
            pos = w.textCursor().selectionStart()
            cur_n = fl[:pos].count(ql) + 1
            self.find_bar.lbl.setText(f"{cur_n} / {total}")
        else:
            self.find_bar.lbl.setText("")


# ------------------------------------------------------------------ Çizgi roman görünümü (CBZ / CBR)
class _ComicView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._arc = None
        self._idx = 0
        self._scale = 1.0
        self._fit_width = True
        self._cur_img = QImage()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.btn_prev = IconButton("chevron_left", t("prev_tip"), 30, 18)
        self.btn_next = IconButton("chevron_right", t("next_tip"), 30, 18)
        self.spin_page = _PageInput(bar)
        self.lbl_total = QLabel("/ 0", bar)
        self.lbl_total.setObjectName("Secondary")
        self.btn_prev.clicked.connect(lambda: self.goto_page(self._idx - 1))
        self.btn_next.clicked.connect(lambda: self.goto_page(self._idx + 1))
        self.spin_page.returnPressed.connect(lambda: (self.goto_page(self.spin_page.value() - 1), self.spin_page.clearFocus()))

        self.btn_zout = IconButton("zoom_out", t("zoom_out"), 30, 18)
        self.lbl_zoom = QLabel("100%", bar)
        self.lbl_zoom.setFixedWidth(48)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_zin = IconButton("zoom_in", t("zoom_in"), 30, 18)
        self.btn_fit = IconButton("fit", t("fit"), 30, 18)
        self.btn_zout.clicked.connect(lambda: self.zoom_by(0.85))
        self.btn_zin.clicked.connect(lambda: self.zoom_by(1.18))
        self.btn_fit.clicked.connect(self.reset_view)

        for w in (self.btn_prev, self.spin_page, self.lbl_total, self.btn_next):
            bl.addWidget(w)
        bl.addStretch(1)
        for w in (self.btn_zout, self.lbl_zoom, self.btn_zin, self.btn_fit):
            bl.addWidget(w)
        lay.addWidget(bar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_img = QLabel(self)
        self.lbl_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidget(self.lbl_img)
        lay.addWidget(self.scroll, 1)

    def clear(self):
        self._cur_img = QImage()
        self.lbl_img.clear()
        self._idx = 0
        if self._arc is not None:
            self._arc.close()
            self._arc = None
        self.lbl_total.setText("/ 0")

    def load(self, path: str):
        self.clear()
        arc = ComicArchive(path)
        if len(arc) == 0:
            arc.close()
            raise ValueError("empty comic archive")
        self._arc = arc
        self._fit_width = True
        self.spin_page.blockSignals(True)
        self.spin_page.setMaximum(len(arc))
        self.spin_page.setValue(1)
        self.spin_page.blockSignals(False)
        self.lbl_total.setText(f"/ {len(arc)}")
        self.goto_page(0)

    def goto_page(self, idx: int):
        if self._arc is None or len(self._arc) == 0:
            return
        idx = max(0, min(len(self._arc) - 1, idx))
        self._idx = idx
        self.spin_page.blockSignals(True)
        self.spin_page.setValue(idx + 1)
        self.spin_page.blockSignals(False)
        self._cur_img = _bytes_to_qimage(self._arc.read_page(idx))
        self._render_current()
        self.scroll.verticalScrollBar().setValue(0)

    def _render_current(self):
        if self._cur_img.isNull():
            self.lbl_img.clear()
            return
        iw, ih = max(1, self._cur_img.width()), max(1, self._cur_img.height())
        if self._fit_width:
            avail = max(240, self.scroll.viewport().width() - 32)
            self._scale = min(2.0, avail / iw)
        self.lbl_zoom.setText(f"{int(round(self._scale * 100))}%")
        tw = max(16, int(round(iw * self._scale)))
        th = max(16, int(round(ih * self._scale)))
        pm = QPixmap.fromImage(self._cur_img).scaled(
            tw, th, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.lbl_img.setPixmap(pm)

    def zoom_by(self, factor: float):
        self._fit_width = False
        self._scale = max(0.15, min(4.0, self._scale * factor))
        self._render_current()

    def reset_view(self):
        self._fit_width = True
        self._render_current()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._fit_width and not self._cur_img.isNull():
            self._render_current()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.12 if e.angleDelta().y() > 0 else 0.89)
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Right, Qt.Key.Key_PageDown):
            self.goto_page(self._idx + 1)
            return
        if k in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.goto_page(self._idx - 1)
            return
        super().keyPressEvent(e)


# ------------------------------------------------------------------ Yazı tipi görünümü (TTF / OTF)
class _FontView(QWidget):
    _SIZES = (12, 16, 20, 28, 36, 48)
    _SPECIMEN = (
        "ABCÇDEFGĞHIİJKLMNOÖPRSŞTUÜVYZ\n"
        "abcçdefgğhıijklmnoöprsştuüvyz\n"
        "0123456789  .,;:!?@#%&*()-+=/\\[]{}<>"
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._font_id = -1
        self._tmp_ttf = ""
        self._family = ""
        self._scale = 1.0
        self._rows = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(8)
        self.lbl_meta = QLabel("", bar)
        self.lbl_meta.setObjectName("Secondary")
        self.edit_sample = QLineEdit(bar)
        self.edit_sample.setPlaceholderText(t("doc_font_ph"))
        self.edit_sample.setText(t("doc_font_sample"))
        self.edit_sample.textChanged.connect(self._update_sample)
        bl.addWidget(self.lbl_meta)
        bl.addWidget(self.edit_sample, 1)
        lay.addWidget(bar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.container = QWidget()
        self._col = QVBoxLayout(self.container)
        self._col.setContentsMargins(24, 18, 24, 24)
        self._col.setSpacing(14)

        self.lbl_title = QLabel("", self.container)
        self.lbl_title.setWordWrap(True)
        self._col.addWidget(self.lbl_title)

        self.lbl_spec = QLabel(self._SPECIMEN, self.container)
        self.lbl_spec.setWordWrap(True)
        self.lbl_spec.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._col.addWidget(self.lbl_spec)

        for sz in self._SIZES:
            row = QWidget(self.container)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 4, 0, 4)
            rl.setSpacing(12)
            tag = QLabel(f"{sz} pt", row)
            tag.setObjectName("Secondary")
            tag.setFixedWidth(48)
            tag.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lbl = QLabel(self.edit_sample.text(), row)
            lbl.setWordWrap(True)
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            rl.addWidget(tag, 0, Qt.AlignmentFlag.AlignTop)
            rl.addWidget(lbl, 1)
            self._col.addWidget(row)
            self._rows.append((sz, tag, lbl))

        self._col.addStretch(1)
        self.scroll.setWidget(self.container)
        lay.addWidget(self.scroll, 1)

    def clear(self):
        if self._font_id >= 0:
            QFontDatabase.removeApplicationFont(self._font_id)
            self._font_id = -1
        if self._tmp_ttf:
            try:
                os.remove(self._tmp_ttf)
            except OSError:
                pass
            self._tmp_ttf = ""
        self._family = ""
        self.lbl_meta.setText("")
        self.lbl_title.setText("")

    def load(self, path: str):
        self.clear()
        load_path = path
        if ext_of(path) in (".woff", ".woff2"):
            from fontTools.ttLib import TTFont
            fd, tmp = tempfile.mkstemp(prefix="kamug_font_", suffix=".ttf")
            os.close(fd)
            self._tmp_ttf = tmp
            ft = TTFont(path)
            ft.flavor = None
            ft.save(tmp)
            ft.close()
            load_path = tmp
        fid = QFontDatabase.addApplicationFont(load_path)
        if fid < 0:
            raise ValueError("cannot load font")
        self._font_id = fid
        fams = QFontDatabase.applicationFontFamilies(fid)
        if not fams:
            self.clear()
            raise ValueError("empty font family")
        self._family = fams[0]
        styles = QFontDatabase.styles(self._family)
        sz_kb = os.path.getsize(path) / 1024 if os.path.exists(path) else 0
        style_str = f" · {styles[0]}" if styles else ""
        self.lbl_meta.setText(f"{self._family}{style_str} · {sz_kb:.0f} KB")
        self.lbl_title.setText(self._family)
        self._scale = 1.0
        self._apply_fonts()

    def _apply_fonts(self):
        if not self._family:
            return
        self.lbl_title.setFont(QFont(self._family, max(14, int(round(32 * self._scale)))))
        self.lbl_spec.setFont(QFont(self._family, max(10, int(round(16 * self._scale)))))
        for sz, tag, lbl in self._rows:
            eff = max(8, int(round(sz * self._scale)))
            tag.setText(f"{eff} pt")
            lbl.setFont(QFont(self._family, eff))

    def _update_sample(self, txt: str):
        show = txt or t("doc_font_sample")
        for _, _, lbl in self._rows:
            lbl.setText(show)

    def zoom_by(self, factor: float):
        self._scale = max(0.5, min(2.5, self._scale * factor))
        self._apply_fonts()

    def reset_view(self):
        self._scale = 1.0
        self._apply_fonts()


# ------------------------------------------------------------------ Arşiv görünümü (ZIP / 7z / RAR / TAR / GZ / BZ2 / XZ / JAR / APK / WHL)
def _arc_icon(name: str, is_dir: bool, encrypted: bool) -> str:
    lock = "🔒 " if encrypted else ""
    if is_dir:
        return f"{lock}📁 "
    e = ext_of(name)
    if e in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".svg", ".heic", ".avif", ".tif", ".tiff"):
        return f"{lock}🖼️ "
    if e in (".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v"):
        return f"{lock}🎬 "
    if e in (".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg", ".opus"):
        return f"{lock}🎵 "
    if e in (".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".jar", ".apk", ".whl"):
        return f"{lock}📦 "
    if e in (".stl", ".obj", ".glb", ".gltf", ".3mf", ".step", ".stp", ".dxf", ".gcode"):
        return f"{lock}🧊 "
    return f"{lock}📄 "


class _ArchiveTableModel(QAbstractTableModel):
    """Klasör gezintili ve düz aramalı arşiv tablosu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all = []        # [(full_path, size, comp, mtime, is_dir, encrypted), ...]
        self._rows = []       # [(display_name, full_path, size, comp, mtime, is_dir, encrypted), ...]
        self._cwd = ""        # "" veya "klasor/alt/"
        self._flat = False
        self._filter = ""

    def set_entries(self, entries):
        self._all = entries
        self._cwd = ""
        self._rebuild()

    def set_cwd(self, cwd: str):
        self._cwd = cwd.strip("/") + "/" if cwd.strip("/") else ""
        self._rebuild()

    def set_flat(self, flat: bool):
        self._flat = flat
        self._rebuild()

    def set_filter(self, q: str):
        self._filter = q.strip().lower()
        self._rebuild()

    def _rebuild(self):
        self.beginResetModel()
        rows = []
        if self._flat or self._filter:
            ql = self._filter
            for full, sz, csz, mt, is_dir, enc in self._all:
                if ql and ql not in full.lower():
                    continue
                rows.append((full, full, sz, csz, mt, is_dir, enc))
        else:
            pref = self._cwd
            dirs = {}   # dir_name -> [full_path, total_sz, total_csz, mtime, enc]
            files = []
            for full, sz, csz, mt, is_dir, enc in self._all:
                norm = full.lstrip("/")
                if pref and not norm.startswith(pref):
                    continue
                rest = norm[len(pref):]
                if not rest:
                    continue
                if "/" in rest.rstrip("/"):
                    sub = rest.split("/", 1)[0]
                    d_full = pref + sub + "/"
                    rec = dirs.get(sub)
                    if rec is None:
                        dirs[sub] = [d_full, 0, 0, mt, enc]
                    rec = dirs[sub]
                    if not is_dir:
                        rec[1] += sz
                        rec[2] += csz
                    if enc:
                        rec[4] = True
                elif is_dir or rest.endswith("/"):
                    sub = rest.rstrip("/")
                    d_full = pref + sub + "/"
                    if sub not in dirs:
                        dirs[sub] = [d_full, 0, 0, mt, enc]
                else:
                    files.append((rest, full, sz, csz, mt, False, enc))
            for sub in sorted(dirs.keys(), key=str.lower):
                d_full, sz, csz, mt, enc = dirs[sub]
                rows.append((sub + "/", d_full, sz, csz, mt, True, enc))
            for frow in sorted(files, key=lambda x: x[0].lower()):
                rows.append(frow)
        self._rows = rows
        self.endResetModel()

    def row_item(self, row: int):
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return (t("doc_arc_col_name"), t("doc_arc_col_size"),
                    t("doc_arc_col_comp"), t("doc_arc_col_date"))[section]
        return str(section + 1)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        disp, full, sz, csz, mtime, is_dir, enc = self._rows[index.row()]
        c = index.column()
        if role == Qt.ItemDataRole.TextAlignmentRole and c in (1, 2):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole:
            return full
        if role == Qt.ItemDataRole.DisplayRole:
            if c == 0:
                return _arc_icon(disp, is_dir, enc) + disp
            if c == 1:
                return "" if (is_dir and sz == 0) else _human_size(sz)
            if c == 2:
                return "" if (is_dir and csz == 0) else _human_size(csz)
            return mtime
        return None


class _ArchiveView(QWidget):
    open_file_requested = pyqtSignal(str)
    back_to_parent_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._reader = None
        self._has_parent = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.btn_up = IconButton("chevron_left", t("doc_arc_up"), 30, 18)
        self.btn_up.setEnabled(False)
        self.btn_up.clicked.connect(self.go_up)

        self.lbl_path = QLabel("/", bar)
        self.lbl_path.setObjectName("Secondary")

        self.btn_flat = IconButton("queue", t("doc_arc_flat"), 30, 18)
        self.btn_flat.setCheckable(True)
        self.btn_flat.toggled.connect(self._toggle_flat)

        self.btn_extract = QPushButton(t("doc_arc_extract"), bar)
        self.btn_extract.setFixedHeight(28)
        self.btn_extract.clicked.connect(self._extract_selected)

        self.btn_extract_all = QPushButton(t("doc_arc_extract_all"), bar)
        self.btn_extract_all.setFixedHeight(28)
        self.btn_extract_all.clicked.connect(self._extract_all)

        self.edit_filter = QLineEdit(bar)
        self.edit_filter.setPlaceholderText(t("doc_arc_filter_ph"))
        self.edit_filter.setClearButtonEnabled(True)
        self.edit_filter.setMaximumWidth(240)
        self.edit_filter.textChanged.connect(lambda s: self.model.set_filter(s))

        bl.addWidget(self.btn_up)
        bl.addWidget(self.lbl_path, 1)
        bl.addWidget(self.btn_flat)
        bl.addWidget(self.btn_extract)
        bl.addWidget(self.btn_extract_all)
        bl.addWidget(self.edit_filter)
        lay.addWidget(bar)

        self.model = _ArchiveTableModel(self)
        self.table = QTableView(self)
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.doubleClicked.connect(self._on_double_click)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, w in ((1, 96), (2, 110), (3, 130)):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, w)
        lay.addWidget(self.table, 1)

        foot = QWidget(self)
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(10, 4, 10, 4)
        self.lbl_info = QLabel("", foot)
        self.lbl_info.setObjectName("Secondary")
        self.lbl_status = QLabel("", foot)
        self.lbl_status.setObjectName("Secondary")
        fl.addWidget(self.lbl_info)
        fl.addStretch(1)
        fl.addWidget(self.lbl_status)
        lay.addWidget(foot)

    def clear(self):
        self._reader = None
        self.model.set_entries([])
        self.edit_filter.clear()
        self.lbl_path.setText("/")
        self.lbl_info.setText("")
        self.lbl_status.setText("")
        self.btn_up.setEnabled(self._has_parent)

    def set_has_parent(self, has_parent: bool):
        self._has_parent = bool(has_parent)
        self._update_path_ui()

    def restore_cwd(self, cwd: str):
        self.model.set_cwd(cwd or "")
        self._update_path_ui()

    def _ask_password(self, retry: bool = False):
        prompt = t("doc_arc_pw_wrong") + "\n" + t("doc_arc_pw_prompt") if retry else t("doc_arc_pw_prompt")
        pw, ok = QInputDialog.getText(self, t("doc_arc_pw_title"), prompt, QLineEdit.EchoMode.Password)
        return pw if ok else None

    def load(self, path: str, password: str = None):
        self.clear()
        pw = "" if password is None else password
        retry = False
        while True:
            try:
                self._reader = ArchiveReader(path, password=pw)
                break
            except ArchivePasswordError:
                if password is not None:
                    raise
                entered = self._ask_password(retry=retry)
                if entered is None:
                    raise
                pw = entered
                retry = True

        self.model.set_entries(self._reader.entries)
        self._update_path_ui()
        n_files = sum(1 for e in self._reader.entries if not e[4])
        info = t("doc_arc_summary", n=n_files, size=_human_size(self._reader.total_size),
                 comp=_human_size(self._reader.total_comp))
        if self._reader.total_size > 0 and self._reader.total_comp < self._reader.total_size:
            ratio = int(round((1.0 - self._reader.total_comp / self._reader.total_size) * 100))
            if ratio > 0:
                info += " · " + t("doc_arc_ratio", r=ratio)
        if self._reader.has_encrypted:
            info += " · 🔒 " + t("doc_arc_locked")
        self.lbl_info.setText(info)

    def _update_path_ui(self):
        cwd = self.model._cwd
        self.lbl_path.setText("/" + cwd if cwd else "/")
        self.btn_up.setEnabled((bool(cwd) and not self.model._flat) or self._has_parent)

    def _toggle_flat(self, on: bool):
        self.model.set_flat(on)
        self._update_path_ui()

    def go_up(self):
        cwd = self.model._cwd.rstrip("/")
        if not cwd:
            if self._has_parent:
                self.back_to_parent_requested.emit()
            return
        parent = cwd.rsplit("/", 1)[0] if "/" in cwd else ""
        self.model.set_cwd(parent)
        self._update_path_ui()

    def _run_with_password(self, fn):
        retry = False
        while True:
            try:
                return fn(self._reader.password)
            except ArchivePasswordError:
                entered = self._ask_password(retry=retry)
                if entered is None:
                    return None
                self._reader.password = entered
                retry = True

    def _on_double_click(self, idx: QModelIndex):
        if not self._reader:
            return
        item = self.model.row_item(idx.row())
        if not item:
            return
        _disp, full, _sz, _csz, _mt, is_dir, _enc = item
        if is_dir:
            self.edit_filter.clear()
            self.btn_flat.setChecked(False)
            self.model.set_cwd(full)
            self._update_path_ui()
            return
        out_dir = _arc_extract_dir()
        try:
            out = self._run_with_password(lambda pw: self._reader.extract_member(full, out_dir, pw))
        except Exception as ex:
            QMessageBox.warning(self, t("doc_arc_pw_title"), str(ex))
            return
        if out and os.path.isfile(out):
            self.open_file_requested.emit(out)

    def _extract_selected(self):
        if not self._reader:
            return
        rows = sorted({ix.row() for ix in self.table.selectionModel().selectedRows()})
        members = [self.model.row_item(r)[1] for r in rows if self.model.row_item(r)]
        dest = QFileDialog.getExistingDirectory(self, t("doc_arc_extract"), os.path.dirname(self._reader.path))
        if not dest:
            return
        try:
            cnt = self._run_with_password(lambda pw: self._reader.extract_all(dest, members=members or None, password=pw))
        except Exception as ex:
            QMessageBox.warning(self, t("doc_arc_extract"), str(ex))
            return
        if cnt is not None:
            self.lbl_status.setText(t("doc_arc_extract_done", n=cnt))

    def _extract_all(self):
        if not self._reader:
            return
        dest = QFileDialog.getExistingDirectory(self, t("doc_arc_extract_all"), os.path.dirname(self._reader.path))
        if not dest:
            return
        try:
            cnt = self._run_with_password(lambda pw: self._reader.extract_all(dest, members=None, password=pw))
        except Exception as ex:
            QMessageBox.warning(self, t("doc_arc_extract_all"), str(ex))
            return
        if cnt is not None:
            self.lbl_status.setText(t("doc_arc_extract_done", n=cnt))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Backspace and not self.edit_filter.hasFocus():
            self.go_up()
            return
        super().keyPressEvent(e)

    def focus_filter(self):
        self.edit_filter.setFocus()
        self.edit_filter.selectAll()


# ------------------------------------------------------------------ 2B CAD görünümü (.dxf)
class _DxfCanvas(QWidget):
    zoom_changed = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._geom = None
        self._scale = 1.0
        self._fit_scale = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._drag_pos = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def set_geom(self, geom):
        self._geom = geom
        self.reset_view()

    def clear(self):
        self._geom = None
        self.update()

    def reset_view(self):
        if not self._geom:
            return
        minx, miny, maxx, maxy = self._geom["bounds"]
        bw = max(1e-6, maxx - minx)
        bh = max(1e-6, maxy - miny)
        w = max(100, self.width() - 48)
        h = max(100, self.height() - 48)
        self._fit_scale = min(w / bw, h / bh)
        self._scale = self._fit_scale
        cx = (minx + maxx) * 0.5
        cy = (miny + maxy) * 0.5
        self._pan = QPointF(self.width() * 0.5 - cx * self._scale, self.height() * 0.5 + cy * self._scale)
        self.zoom_changed.emit(1.0)
        self.update()

    def zoom_by(self, factor: float, anchor: QPointF = None):
        if not self._geom:
            return
        if anchor is None:
            anchor = QPointF(self.width() * 0.5, self.height() * 0.5)
        old_s = self._scale
        new_s = max(self._fit_scale * 0.1, min(self._fit_scale * 80.0, old_s * factor))
        if abs(new_s - old_s) < 1e-12:
            return
        ratio = new_s / old_s
        self._pan = QPointF(
            anchor.x() - (anchor.x() - self._pan.x()) * ratio,
            anchor.y() - (anchor.y() - self._pan.y()) * ratio,
        )
        self._scale = new_s
        self.zoom_changed.emit(self._scale / max(1e-9, self._fit_scale))
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._geom and abs(self._scale - self._fit_scale) < 1e-6:
            self.reset_view()

    def wheelEvent(self, e):
        self.zoom_by(1.18 if e.angleDelta().y() > 0 else 1 / 1.18, e.position())
        e.accept()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = e.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag_pos is not None:
            delta = e.position() - self._drag_pos
            self._drag_pos = e.position()
            self._pan += delta
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        self.reset_view()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg_col = QColor(color("bg"))
        fg_col = QColor(color("text"))
        p.fillRect(self.rect(), bg_col)
        if not self._geom:
            p.end()
            return

        ox, oy, s = self._pan.x(), self._pan.y(), self._scale
        for pts, rgb in self._geom["polylines"]:
            col = QColor(*rgb) if rgb else fg_col
            p.setPen(QPen(col, 1.25))
            pp = QPainterPath()
            pp.moveTo(ox + pts[0][0] * s, oy - pts[0][1] * s)
            for x, y in pts[1:]:
                pp.lineTo(ox + x * s, oy - y * s)
            p.drawPath(pp)

        for x, y, txt, h, rgb in self._geom["texts"]:
            px_h = h * s
            if px_h < 5.0:
                continue
            col = QColor(*rgb) if rgb else fg_col
            p.setPen(col)
            f = p.font()
            f.setPixelSize(max(7, min(72, int(round(px_h)))))
            p.setFont(f)
            p.drawText(QPointF(ox + x * s, oy - y * s), txt)
        p.end()


class _DxfView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(6)
        self.lbl_info = QLabel("", bar)
        self.lbl_info.setObjectName("Secondary")
        self.btn_zout = IconButton("zoom_out", t("zoom_out"), 30, 18)
        self.lbl_zoom = QLabel("100%", bar)
        self.lbl_zoom.setFixedWidth(52)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_zin = IconButton("zoom_in", t("zoom_in"), 30, 18)
        self.btn_fit = IconButton("fit", t("fit"), 30, 18)
        bl.addWidget(self.lbl_info)
        bl.addStretch(1)
        for w in (self.btn_zout, self.lbl_zoom, self.btn_zin, self.btn_fit):
            bl.addWidget(w)
        lay.addWidget(bar)

        self.canvas = _DxfCanvas(self)
        self.canvas.zoom_changed.connect(lambda r: self.lbl_zoom.setText(f"{int(round(r * 100))}%"))
        self.btn_zout.clicked.connect(lambda: self.canvas.zoom_by(0.8))
        self.btn_zin.clicked.connect(lambda: self.canvas.zoom_by(1.25))
        self.btn_fit.clicked.connect(self.canvas.reset_view)
        lay.addWidget(self.canvas, 1)

    def clear(self):
        self.canvas.clear()
        self.lbl_info.setText("")

    def load(self, path: str):
        self.clear()
        geom = read_dxf_geometry(path)
        minx, miny, maxx, maxy = geom["bounds"]
        self.lbl_info.setText(
            t("doc_dxf_info", n=geom["entities"], layers=geom["layers"],
              w=abs(maxx - minx), h=abs(maxy - miny))
        )
        self.canvas.set_geom(geom)

    def zoom_by(self, factor: float):
        self.canvas.zoom_by(factor)

    def reset_view(self):
        self.canvas.reset_view()


# ------------------------------------------------------------------ ana kapsayıcı
class DocViewer(QWidget):
    """PDF, Excel/ODS/CSV, Metin/Ofis/EPUB, CBZ/CBR, Yazı Tipi, Arşiv ve DXF görüntüleyici."""
    print_requested = pyqtSignal()
    open_file_requested = pyqtSignal(str)
    back_to_parent_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DocViewer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget(self)
        self.pdf = _PdfView(self)
        self.pdf.print_requested.connect(self.print_requested.emit)
        self.sheet = _SheetView(self)
        self.text = _TextView(self)
        self.text.print_requested.connect(self.print_requested.emit)
        self.comic = _ComicView(self)
        self.font_view = _FontView(self)
        self.archive = _ArchiveView(self)
        self.archive.open_file_requested.connect(self.open_file_requested.emit)
        self.archive.back_to_parent_requested.connect(self.back_to_parent_requested.emit)
        self.dxf = _DxfView(self)
        for w in (self.pdf, self.sheet, self.text, self.comic, self.font_view, self.archive, self.dxf):
            self.stack.addWidget(w)
        lay.addWidget(self.stack)

        QShortcut(QKeySequence.StandardKey.Find, self, self.open_find)
        theme.bind(self, lambda s: s._apply_theme())

    def _apply_theme(self):
        bg = color("bg")
        fg = color("text")
        surf = color("surface")
        hov = color("surface_hover")
        bdr = color("border")
        self.setStyleSheet(
            f"#DocViewer {{ background: {bg}; color: {fg}; }}"
            f"#DocViewer QPlainTextEdit {{ background: {bg}; color: {fg}; padding: 6px 10px; }}"
            f"#DocViewer QTextBrowser {{ background: {bg}; color: {fg}; padding: 12px 18px; }}"
            f"#DocViewer QTableView {{ background: {bg}; alternate-background-color: {surf}; color: {fg}; "
            f"gridline-color: {bdr}; border: none; selection-background-color: {hov}; selection-color: {fg}; }}"
            f"#DocViewer QHeaderView {{ background: {bg}; border: none; }}"
            f"#DocViewer QHeaderView::section {{ background: {surf}; color: {fg}; border: none; "
            f"border-right: 1px solid {bdr}; border-bottom: 1px solid {bdr}; padding: 4px 8px; font-weight: 500; }}"
            f"#DocViewer QTableCornerButton::section {{ background: {surf}; border: none; "
            f"border-right: 1px solid {bdr}; border-bottom: 1px solid {bdr}; }}"
            f"#DocViewer QPushButton {{ background: {surf}; color: {fg}; border: 1px solid {bdr}; "
            f"border-radius: 6px; padding: 0 12px; }}"
            f"#DocViewer QPushButton:hover {{ background: {hov}; }}"
            f"#DocViewer QLineEdit {{ background: {surf}; color: {fg}; border: 1px solid {bdr}; "
            f"border-radius: 6px; padding: 3px 8px; }}"
            f"#DocViewer QTabBar::tab {{ background: {bg}; color: {fg}; padding: 6px 14px; border: none; "
            f"border-top: 2px solid transparent; }}"
            f"#DocViewer QTabBar::tab:selected {{ background: {surf}; border-top: 2px solid {fg}; }}"
            f"#DocPageInput {{ background: {surf}; color: {fg}; border: 1px solid rgba(128,128,128,0.28); border-radius: 6px; padding: 0 4px; font-size: 13px; }}"
            f"#DocPageInput:focus {{ border: 1px solid {fg}; }}"
        )
        self.text.plain.refresh_theme()

    def clear(self):
        self.pdf.clear()
        self.sheet.clear()
        self.text.clear()
        self.comic.clear()
        self.font_view.clear()
        self.archive.clear()
        self.dxf.clear()

    def load(self, path: str):
        e = ext_of(path)
        self.clear()
        if e in PDF_EXT:
            self.stack.setCurrentWidget(self.pdf)
            self.pdf.load(path)
        elif e in SHEET_EXT:
            self.stack.setCurrentWidget(self.sheet)
            self.sheet.load(path)
        elif e in COMIC_EXT:
            self.stack.setCurrentWidget(self.comic)
            self.comic.load(path)
        elif e in FONT_EXT:
            self.stack.setCurrentWidget(self.font_view)
            self.font_view.load(path)
        elif e in ARCHIVE_EXT:
            self.stack.setCurrentWidget(self.archive)
            self.archive.load(path)
        elif e in DXF_EXT:
            self.stack.setCurrentWidget(self.dxf)
            self.dxf.load(path)
        else:
            self.stack.setCurrentWidget(self.text)
            self.text.load(path)

    def open_find(self):
        cur = self.stack.currentWidget()
        if hasattr(cur, "find_bar"):
            cur.find_bar.open_bar()
        elif hasattr(cur, "focus_filter"):
            cur.focus_filter()

    def zoom_by(self, factor: float):
        cur = self.stack.currentWidget()
        if hasattr(cur, "zoom_by"):
            cur.zoom_by(factor)

    def reset_view(self):
        cur = self.stack.currentWidget()
        if hasattr(cur, "reset_view"):
            cur.reset_view()

    def current_page(self) -> int:
        if self.stack.currentWidget() is self.pdf:
            return max(0, self.pdf.spin_page.value() - 1)
        return 0
