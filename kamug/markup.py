"""Görsel üstü çizim (Markup): ortak vektör çizim motoru ve Fotoğraflar tarzı renk/kalınlık/stil açılır penceresi."""
import math

from PyQt6.QtCore import Qt, pyqtSignal, QPointF, QRectF
from PyQt6.QtGui import QPainter, QColor, QPen, QPainterPath, QPolygonF
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QSlider,
                             QPushButton, QButtonGroup)

from . import icons
from .i18n import t
from .theme import color, qcolor, accent, theme

# Microsoft Fotoğraflar'daki 5x6 renk paleti
MARKUP_COLORS = [
    "#000000", "#ffffff", "#d2d2d2", "#a6a6a6", "#7a7a7a", "#525252",
    "#b4005c", "#e81123", "#f7630c", "#ff9900", "#ffd000", "#fff100",
    "#92d050", "#16c60c", "#008a4b", "#00a8c6", "#0055ff", "#6b00d7",
    "#7b00d4", "#5c007a", "#f4d1bc", "#b88e64", "#8e552e", "#5b3522",
    "#ff8ce2", "#ffbe73", "#ffff7a", "#17c694", "#7fd3ff", "#b8b0ff",
]

DRAW_STYLES = (
    ("free", "draw_free"),
    ("free_arrow", "draw_free_arrow"),
    ("free_darrow", "draw_free_darrow"),
    ("line", "draw_line"),
    ("arrow", "draw_arrow"),
    ("darrow", "draw_darrow"),
)


def _draw_arrow_head(p: QPainter, tip: QPointF, prev: QPointF, width: float):
    dx, dy = tip.x() - prev.x(), tip.y() - prev.y()
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    head = max(width * 2.8, 10.0)
    wing = head * 0.58
    bx, by = tip.x() - ux * head, tip.y() - uy * head
    p1 = QPointF(bx - uy * wing, by + ux * wing)
    p2 = QPointF(bx + uy * wing, by - ux * wing)
    p.drawLine(p1, tip)
    p.drawLine(p2, tip)


def paint_strokes(p: QPainter, strokes: list, target: QRectF):
    """Normalleştirilmiş [0..1] koordinatlı çizimleri verilen dikdörtgene (önizleme ya da tam çıktı) çizer."""
    if not strokes or target.width() <= 0 or target.height() <= 0:
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    ref = max(target.width(), target.height())
    for st in strokes:
        pts = st.get("pts") or []
        if not pts:
            continue
        col = QColor(st.get("color", "#e81123"))
        is_hi = st.get("tool") == "highlighter"
        if is_hi:
            col.setAlpha(110)
        # Kalınlık: 1000 px referansa göre ölçeklenir (küçük önizlemede de tam çözünürlükte de aynı oran)
        w = max(1.2, float(st.get("size", 6)) * ref / 1000.0)
        pen = QPen(col, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        mapped = [QPointF(target.left() + x * target.width(), target.top() + y * target.height()) for x, y in pts]
        style = st.get("style", "free")
        if style in ("line", "arrow", "darrow") and len(mapped) >= 2:
            a, b = mapped[0], mapped[-1]
            p.drawLine(a, b)
            if style in ("arrow", "darrow"):
                _draw_arrow_head(p, b, a, w)
            if style == "darrow":
                _draw_arrow_head(p, a, b, w)
        elif len(mapped) == 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(mapped[0], w / 2, w / 2)
        else:
            path = QPainterPath(mapped[0])
            for pt in mapped[1:]:
                path.lineTo(pt)
            p.drawPath(path)
            if style in ("free_arrow", "free_darrow"):
                # Ok yönü: sondan biraz gerideki noktadan uca
                prev = mapped[max(0, len(mapped) - 4)]
                _draw_arrow_head(p, mapped[-1], prev, w)
            if style == "free_darrow":
                nxt = mapped[min(len(mapped) - 1, 3)]
                _draw_arrow_head(p, mapped[0], nxt, w)
    p.restore()


def hit_test_stroke(stroke: dict, nx: float, ny: float, radius: float = 0.018) -> bool:
    """Silgi için normalleştirilmiş noktada çizgiye temas kontrolü."""
    pts = stroke.get("pts") or []
    if not pts:
        return False
    style = stroke.get("style", "free")
    if style in ("line", "arrow", "darrow") and len(pts) >= 2:
        segs = [(pts[0], pts[-1])]
    elif len(pts) == 1:
        x0, y0 = pts[0]
        return math.hypot(nx - x0, ny - y0) <= radius
    else:
        segs = list(zip(pts, pts[1:]))
    r2 = radius * radius
    for (x1, y1), (x2, y2) in segs:
        dx, dy = x2 - x1, y2 - y1
        l2 = dx * dx + dy * dy
        if l2 <= 1e-12:
            d2 = (nx - x1) ** 2 + (ny - y1) ** 2
        else:
            u = max(0.0, min(1.0, ((nx - x1) * dx + (ny - y1) * dy) / l2))
            px, py = x1 + u * dx, y1 + u * dy
            d2 = (nx - px) ** 2 + (ny - py) ** 2
        if d2 <= r2:
            return True
    return False


class _WavePreview(QWidget):
    """Fotoğraflar'daki canlı kalınlık ve renk önizleme dalgası."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(46)
        self.stroke_color = "#e81123"
        self.stroke_size = 8
        self.is_highlighter = False

    def set_params(self, col: str, size: int, is_hi: bool):
        self.stroke_color = col
        self.stroke_size = size
        self.is_highlighter = is_hi
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        col = QColor(self.stroke_color)
        if self.is_highlighter:
            col.setAlpha(135)
        lw = max(1.5, min(22.0, self.stroke_size * 0.45))
        p.setPen(QPen(col, lw, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath()
        pad = 16.0
        steps = 40
        for i in range(steps + 1):
            t_ = i / steps
            x = pad + (w - 2 * pad) * t_
            y = h / 2.0 - math.sin(t_ * math.pi * 2.0 - 0.8) * (h * 0.24)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        p.drawPath(path)
        p.end()


class _SwatchBtn(QPushButton):
    def __init__(self, hex_col: str, parent=None):
        super().__init__(parent)
        self.hex_col = hex_col
        self.setCheckable(True)
        self.setFixedSize(32, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self.isChecked():
            p.setPen(QPen(QColor("#ffffff"), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 14.0, 14.0)
        p.setPen(QPen(QColor(255, 255, 255, 35), 1.0))
        p.setBrush(QColor(self.hex_col))
        p.drawEllipse(QPointF(cx, cy), 11.0, 11.0)
        p.end()


class MarkupPopover(QWidget):
    """Kalem / Fosforlu kalem için açılır ayar penceresi: Renkler (5×6), Kalınlık (dalgalı önizleme), Çizim stili."""
    changed = pyqtSignal(str, int, str)     # color, size, style

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._color = "#e81123"
        self._size = 8
        self._style = "free"
        self._is_hi = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QWidget(self)
        card.setObjectName("EditCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(10)

        lbl_c = QLabel(t("markup_colors"))
        lbl_c.setStyleSheet("font-size: 12px; font-weight: 500;")
        lay.addWidget(lbl_c)

        grid = QGridLayout()
        grid.setSpacing(6)
        self._col_group = QButtonGroup(self)
        self._swatches = {}
        for idx, hx in enumerate(MARKUP_COLORS):
            b = _SwatchBtn(hx, card)
            self._col_group.addButton(b)
            b.clicked.connect(lambda _=False, c=hx: self._pick_color(c))
            grid.addWidget(b, idx // 6, idx % 6)
            self._swatches[hx] = b
        lay.addLayout(grid)

        lbl_s = QLabel(t("markup_size"))
        lbl_s.setStyleSheet("font-size: 12px; font-weight: 500;")
        lay.addWidget(lbl_s)

        self.wave = _WavePreview(card)
        lay.addWidget(self.wave)

        self.sl_size = QSlider(Qt.Orientation.Horizontal, card)
        self.sl_size.setRange(2, 44)
        self.sl_size.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.sl_size.valueChanged.connect(self._pick_size)
        lay.addWidget(self.sl_size)

        lbl_st = QLabel(t("markup_style"))
        lbl_st.setStyleSheet("font-size: 12px; font-weight: 500;")
        lay.addWidget(lbl_st)

        srow = QHBoxLayout()
        srow.setSpacing(6)
        self._style_group = QButtonGroup(self)
        self._style_btns = {}
        for key, ic in DRAW_STYLES:
            b = QPushButton(card)
            b.setObjectName("RatioTile")
            b.setCheckable(True)
            b.setFixedSize(36, 34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            theme.icon(b, ic, "text", 18)
            self._style_group.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self._pick_style(k))
            srow.addWidget(b)
            self._style_btns[key] = b
        lay.addLayout(srow)

    def configure(self, col: str, size: int, style: str, is_highlighter: bool):
        self._color = col
        self._size = size
        self._style = style
        self._is_hi = is_highlighter
        self.sl_size.blockSignals(True)
        self.sl_size.setRange(10, 64) if is_highlighter else self.sl_size.setRange(2, 40)
        self.sl_size.setValue(size)
        self.sl_size.blockSignals(False)
        if col in self._swatches:
            self._swatches[col].setChecked(True)
        if style in self._style_btns:
            self._style_btns[style].setChecked(True)
        self.wave.set_params(col, size, is_highlighter)

    def _pick_color(self, col: str):
        self._color = col
        self.wave.set_params(col, self._size, self._is_hi)
        self.changed.emit(self._color, self._size, self._style)

    def _pick_size(self, v: int):
        self._size = int(v)
        self.wave.set_params(self._color, self._size, self._is_hi)
        self.changed.emit(self._color, self._size, self._style)

    def _pick_style(self, st: str):
        self._style = st
        self.changed.emit(self._color, self._size, self._style)
