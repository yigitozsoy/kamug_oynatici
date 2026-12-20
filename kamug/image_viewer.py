"""Resim görüntüleyici: yakınlaştırma, kaydırma, animasyon (GIF/WebP/APNG) ve kırpma çerçevesi."""
import math
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QRectF, QPointF
from PyQt6.QtGui import QPainter, QPixmap, QColor, QPen, QImage, QBrush, QPainterPath
from PyQt6.QtWidgets import QWidget

from .theme import media_bg


def _checker():
    pm = QPixmap(16, 16)
    pm.fill(QColor("#cfcfcf"))
    p = QPainter(pm)
    p.fillRect(0, 0, 8, 8, QColor("#9f9f9f"))
    p.fillRect(8, 8, 8, 8, QColor("#9f9f9f"))
    p.end()
    return pm


class ImageViewer(QWidget):
    zoom_changed = pyqtSignal(int)
    mouse_moved = pyqtSignal()
    crop_changed = pyqtSignal(QRectF)
    double_clicked = pyqtSignal()
    picked = pyqtSignal(QPointF)     # damlalık: görsel koordinatı
    context_requested = pyqtSignal(object)
    wheel_nav = pyqtSignal(int)
    text_selected = pyqtSignal(str)   # yazı modu: sürükleyerek seçilen kelimeler
    text_box_clicked = pyqtSignal(int)  # yazı modu: QR kutusuna tıklandı (kutu sırası)
    brush_changed = pyqtSignal()      # silme fırçası: maske değişti
    stroke_committed = pyqtSignal(list)  # çizim (Markup): güncellenmiş çizgi listesi
    pixel_hover = pyqtSignal(object)  # imlecin altındaki renk (QColor) ya da None

    HANDLE = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._frames = []        # QImage listesi
        self._pix = []           # QPixmap önbelleği
        self._durations = []
        self._frame = 0
        self._has_alpha = False
        self._fit = True
        self._scale = 1.0
        self._pan = QPointF(0, 0)
        self._rot = 0
        self._drag = None
        self._checker = None
        self.bg_override = None   # video düzenleyicide siyah arka plan için
        self.alpha_bg = "checker"  # saydam görsellerin altı: "checker" (dama) ya da "#rrggbb"
        self.allow_zoom = True
        # Kırpma
        self.crop_mode = False
        self.crop = QRectF()
        self.crop_ratio = None
        self._crop_drag = None
        # Yazı modu (görseldeki yazıyı seçip kopyala): [(QRectF görsel koordinatı, metin, tür, satır no)]
        self.text_mode = False
        self.text_boxes = []
        self.text_sel = set()
        self._marquee = None
        # Önce / sonra karşılaştırma: soldaki "önce" görüntüsü, ayırıcı konumu (0..1)
        self.compare_img = None
        self._compare_pm = None
        self.compare_x = 0.5
        self._compare_drag = False
        # Büyüteç
        self.loupe = False
        self._mouse = None
        # Silme fırçası: görsel boyutunda maske (beyaz = silinecek)
        self.brush_mode = False
        self.brush_size = 40         # ekran pikseli (yakınlaştırınca ince fırça)
        self.brush_mask = None
        self._brush_last = None
        # Çizim (Markup): normalleştirilmiş [0..1] vektör çizgileri
        self.markup_mode = False
        self.markup_tool = "pen"
        self.markup_style = "free"
        self.markup_color = "#e81123"
        self.markup_size = 8
        self.markup_strokes = []
        self._active_stroke = None
        self._erasing = False
        self._erase_dirty = False
        self.anim_timer = QTimer(self)
        self.anim_timer.setSingleShot(True)
        self.anim_timer.timeout.connect(self._next_frame)
        # Akıcı (smooth) yakınlaştırma animasyonu (~60 fps üstel yumuşatma)
        self._zoom_target = None
        self._zoom_anchor = None
        self._zoom_to_fit = False
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setInterval(16)
        self._zoom_timer.timeout.connect(self._zoom_step)

    # ---------------------------------------------------------------- içerik
    def set_frames(self, frames, durations=None, keep_view=False):
        self.anim_timer.stop()
        self._stop_zoom_anim()
        self._frames = [f for f in frames if f is not None and not f.isNull()]
        self._pix = [None] * len(self._frames)
        self._durations = durations or []
        self._frame = 0
        self._has_alpha = bool(self._frames) and self._frames[0].hasAlphaChannel()
        if not keep_view:
            self._fit = True
            self._pan = QPointF(0, 0)
            self._rot = 0
        if len(self._frames) > 1:
            self.anim_timer.start(self._durations[0] if self._durations else 100)
        self.update()
        self.zoom_changed.emit(self.zoom_percent())

    def has_alpha(self):
        return self._has_alpha

    def set_alpha_bg(self, value):
        self.alpha_bg = value or "checker"
        self.update()

    def set_image(self, img: QImage, keep_view=False):
        self.set_frames([img] if img is not None else [], keep_view=keep_view)

    def clear(self):
        self.set_frames([])

    def has_image(self):
        return bool(self._frames)

    def image(self) -> QImage:
        return self._frames[self._frame] if self._frames else QImage()

    def is_animated(self):
        return len(self._frames) > 1

    def _next_frame(self):
        if len(self._frames) < 2 or not self.isVisible():
            if len(self._frames) > 1:
                self.anim_timer.start(200)
            return
        self._frame = (self._frame + 1) % len(self._frames)
        d = self._durations[self._frame] if self._frame < len(self._durations) else 100
        self.anim_timer.start(max(16, d))
        self.update()

    def _pixmap(self):
        if not self._frames:
            return None
        pm = self._pix[self._frame]
        if pm is None:
            pm = QPixmap.fromImage(self._frames[self._frame])
            self._pix[self._frame] = pm
        return pm

    # ---------------------------------------------------------------- geometri
    def _img_size(self):
        if not self._frames:
            return 1, 1
        im = self._frames[0]
        return im.width(), im.height()

    def _eff_size(self):
        w, h = self._img_size()
        return (h, w) if self._rot % 180 else (w, h)

    def fit_scale(self):
        ew, eh = self._eff_size()
        aw, ah = max(1, self.width()), max(1, self.height())
        s = min(aw / ew, ah / eh)
        if self.crop_mode:
            s *= 0.92
        return min(s, 1.0) if not self.crop_mode else s

    def scale(self):
        return self.fit_scale() if self._fit else self._scale

    def zoom_percent(self):
        return int(round(self.scale() * 100))

    def _center(self):
        return QPointF(self.width() / 2 + self._pan.x(), self.height() / 2 + self._pan.y())

    def img_to_widget(self, pt: QPointF) -> QPointF:
        w, h = self._img_size()
        s = self.scale()
        c = self._center()
        return QPointF(c.x() + (pt.x() - w / 2) * s, c.y() + (pt.y() - h / 2) * s)

    def widget_to_img(self, pt: QPointF) -> QPointF:
        w, h = self._img_size()
        s = self.scale()
        c = self._center()
        return QPointF((pt.x() - c.x()) / s + w / 2, (pt.y() - c.y()) / s + h / 2)

    def crop_widget_rect(self) -> QRectF:
        return QRectF(self.img_to_widget(self.crop.topLeft()), self.img_to_widget(self.crop.bottomRight()))

    # ---------------------------------------------------------------- yakınlaştırma
    def _stop_zoom_anim(self):
        self._zoom_timer.stop()
        self._zoom_target = None
        self._zoom_to_fit = False

    def _apply_scale(self, s, anchor: QPointF = None):
        s = max(0.02, min(40.0, s))
        old = self.scale()
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        c = self._center()
        rel = anchor - c
        self._fit = False
        self._scale = s
        f = s / max(old, 1e-6)
        newc = anchor - rel * f
        self._pan = QPointF(newc.x() - self.width() / 2, newc.y() - self.height() / 2)
        self._clamp_pan()
        self.update()
        self.zoom_changed.emit(self.zoom_percent())

    def _zoom_step(self):
        if not self._frames or self._zoom_target is None:
            self._stop_zoom_anim()
            return
        cur = max(self.scale(), 1e-6)
        tgt = max(self.fit_scale() if self._zoom_to_fit else self._zoom_target, 1e-6)
        k = 0.28
        close = abs(tgt - cur) / tgt < 0.0025
        if close and (not self._zoom_to_fit or self._pan.manhattanLength() < 0.5):
            if self._zoom_to_fit:
                self._stop_zoom_anim()
                self._fit = True
                self._pan = QPointF(0, 0)
                self.update()
                self.zoom_changed.emit(self.zoom_percent())
            else:
                anchor = self._zoom_anchor
                self._stop_zoom_anim()
                self._apply_scale(tgt, anchor)
            return
        s = math.exp(math.log(cur) + (math.log(tgt) - math.log(cur)) * k)
        if self._zoom_to_fit:
            self._fit = False
            self._scale = s
            self._pan = QPointF(self._pan.x() * (1.0 - k), self._pan.y() * (1.0 - k))
            self.update()
            self.zoom_changed.emit(self.zoom_percent())
        else:
            self._apply_scale(s, self._zoom_anchor)

    def set_zoom(self, s, anchor: QPointF = None, smooth: bool = False):
        if not self._frames or not self.allow_zoom:
            return
        s = max(0.02, min(40.0, s))
        if not smooth:
            self._stop_zoom_anim()
            self._apply_scale(s, anchor)
            return
        self._zoom_to_fit = False
        self._zoom_target = s
        self._zoom_anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        if not self._zoom_timer.isActive():
            self._zoom_timer.start()
        self._zoom_step()

    def zoom_by(self, factor, anchor=None, smooth: bool = True):
        if not self._frames or not self.allow_zoom:
            return
        base = self._zoom_target if (smooth and self._zoom_target is not None and not self._zoom_to_fit) else self.scale()
        self.set_zoom(base * factor, anchor, smooth=smooth)

    def fit(self, smooth: bool = False):
        if not smooth or not self._frames:
            self._stop_zoom_anim()
            self._fit = True
            self._pan = QPointF(0, 0)
            self.update()
            self.zoom_changed.emit(self.zoom_percent())
            return
        self._zoom_to_fit = True
        self._zoom_target = self.fit_scale()
        self._zoom_anchor = QPointF(self.width() / 2, self.height() / 2)
        if not self._zoom_timer.isActive():
            self._zoom_timer.start()
        self._zoom_step()

    def actual_size(self, smooth: bool = False):
        self.set_zoom(1.0, smooth=smooth)

    def rotate_view(self, deg):
        self._rot = (self._rot + deg) % 360
        self.fit()

    def _clamp_pan(self):
        if self._fit:
            self._pan = QPointF(0, 0)
            return
        ew, eh = self._eff_size()
        s = self.scale()
        dw, dh = ew * s, eh * s
        mx = max(0.0, (dw - self.width()) / 2 + 40)
        my = max(0.0, (dh - self.height()) / 2 + 40)
        self._pan = QPointF(max(-mx, min(mx, self._pan.x())), max(-my, min(my, self._pan.y())))

    # ---------------------------------------------------------------- kırpma
    def set_crop_mode(self, on, ratio=None):
        self._stop_zoom_anim()
        self.crop_mode = on
        self.crop_ratio = ratio
        if on:
            self._rot = 0
            w, h = self._img_size()
            self.crop = QRectF(0, 0, w, h)
            if ratio:
                self.apply_ratio(ratio)
            self.fit()
        self.update()

    def apply_ratio(self, ratio):
        self.crop_ratio = ratio
        w, h = self._img_size()
        if not ratio:
            self.update()
            self.crop_changed.emit(self.crop)
            return
        cw, ch = w, w / ratio
        if ch > h:
            ch, cw = h, h * ratio
        self.crop = QRectF((w - cw) / 2, (h - ch) / 2, cw, ch)
        self.update()
        self.crop_changed.emit(self.crop)

    def _hit_handle(self, pos: QPointF):
        r = self.crop_widget_rect()
        pts = {
            "tl": r.topLeft(), "tr": r.topRight(), "bl": r.bottomLeft(), "br": r.bottomRight(),
            "t": QPointF(r.center().x(), r.top()), "b": QPointF(r.center().x(), r.bottom()),
            "l": QPointF(r.left(), r.center().y()), "r": QPointF(r.right(), r.center().y()),
        }
        for k, p in pts.items():
            if abs(p.x() - pos.x()) <= self.HANDLE + 3 and abs(p.y() - pos.y()) <= self.HANDLE + 3:
                return k
        if r.contains(pos):
            return "move"
        return None

    def _apply_crop_drag(self, pos: QPointF):
        kind, start_img, start_rect = self._crop_drag
        cur = self.widget_to_img(pos)
        dx, dy = cur.x() - start_img.x(), cur.y() - start_img.y()
        w, h = self._img_size()
        r = QRectF(start_rect)
        if kind == "move":
            r.translate(dx, dy)
            r.moveLeft(max(0, min(w - r.width(), r.left())))
            r.moveTop(max(0, min(h - r.height(), r.top())))
        else:
            if "l" in kind:
                r.setLeft(min(r.right() - 8, max(0, r.left() + dx)))
            if "r" in kind:
                r.setRight(max(r.left() + 8, min(w, r.right() + dx)))
            if "t" in kind:
                r.setTop(min(r.bottom() - 8, max(0, r.top() + dy)))
            if "b" in kind:
                r.setBottom(max(r.top() + 8, min(h, r.bottom() + dy)))
            if self.crop_ratio:
                ratio = self.crop_ratio
                if kind in ("l", "r"):
                    nh = r.width() / ratio
                    cy = start_rect.center().y()
                    r.setTop(cy - nh / 2)
                    r.setHeight(nh)
                elif kind in ("t", "b"):
                    nw = r.height() * ratio
                    cx = start_rect.center().x()
                    r.setLeft(cx - nw / 2)
                    r.setWidth(nw)
                else:
                    nh = r.width() / ratio
                    if "t" in kind:
                        r.setTop(r.bottom() - nh)
                    else:
                        r.setHeight(nh)
                # sınır dışına taşmayı engelle
                if r.left() < 0 or r.top() < 0 or r.right() > w or r.bottom() > h:
                    return
        self.crop = r.normalized()
        self.update()
        self.crop_changed.emit(self.crop)

    # ---------------------------------------------------------------- olaylar
    def wheelEvent(self, e):
        if not self._frames:
            return
        d = e.angleDelta().y()
        if not self.allow_zoom:
            return
        if d:
            # Fare tekerleği (120) ve hassas dokunmatik yüzey (küçük adımlar) için orantılı akıcı yakınlaştırma
            self.zoom_by(1.20 ** (d / 120.0), e.position(), smooth=True)
        e.accept()

    def start_pick(self):
        self.pick_mode = True
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, e):
        pos = e.position()
        if getattr(self, "pick_mode", False) and e.button() == Qt.MouseButton.LeftButton:
            self.pick_mode = False
            self.unsetCursor()
            self.picked.emit(self.widget_to_img(pos))
            return
        if e.button() == Qt.MouseButton.RightButton:
            self.context_requested.emit(e.globalPosition().toPoint())
            return
        if self.crop_mode and e.button() == Qt.MouseButton.LeftButton:
            k = self._hit_handle(pos)
            if k:
                self._crop_drag = (k, self.widget_to_img(pos), QRectF(self.crop))
            return
        if e.button() == Qt.MouseButton.LeftButton:
            if self.markup_mode:
                nx, ny = self._widget_to_norm(pos)
                if self.markup_tool == "eraser":
                    self._erasing = True
                    self._erase_dirty = self._erase_stroke_at(nx, ny)
                else:
                    self._active_stroke = {
                        "tool": self.markup_tool,
                        "style": self.markup_style,
                        "color": self.markup_color,
                        "size": self.markup_size,
                        "pts": [(nx, ny)],
                    }
                    self.update()
                return
            if self.brush_mode:
                self._brush_last = self.widget_to_img(pos)
                self._brush_paint(self._brush_last, self._brush_last)
                return
            if self.compare_img is not None and abs(pos.x() - self._compare_line_x()) < 14:
                self._compare_drag = True
                return
            if self.text_mode:
                hit = self._text_hit(pos)
                if hit is not None and self.text_boxes[hit][2] == "qr":
                    self.text_box_clicked.emit(hit)
                    return
                self._marquee = (pos, pos)
                self.text_sel = set()
                self.update()
                return
        if e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._stop_zoom_anim()
            self._drag = (pos, QPointF(self._pan))
            if not self._fit:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        self.mouse_moved.emit()
        pos = e.position()
        self._mouse = pos
        if self.loupe or self.brush_mode:
            self.update()
        if self.receivers(self.pixel_hover):
            self.pixel_hover.emit(self.color_at(pos))
        if self.markup_mode:
            if self._active_stroke is not None:
                nx, ny = self._widget_to_norm(pos)
                pts = self._active_stroke["pts"]
                if self._active_stroke["style"] in ("line", "arrow", "darrow"):
                    if len(pts) == 1:
                        pts.append((nx, ny))
                    else:
                        pts[-1] = (nx, ny)
                else:
                    lx, ly = pts[-1]
                    if (nx - lx) ** 2 + (ny - ly) ** 2 > 1e-6:
                        pts.append((nx, ny))
                self.update()
            elif self._erasing:
                nx, ny = self._widget_to_norm(pos)
                if self._erase_stroke_at(nx, ny):
                    self._erase_dirty = True
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self.brush_mode:
            if self._brush_last is not None:
                pt = self.widget_to_img(pos)
                self._brush_paint(self._brush_last, pt)
                self._brush_last = pt
            self.setCursor(Qt.CursorShape.BlankCursor)
            return
        if self._compare_drag:
            r = self._image_widget_rect()
            if r.width() > 0:
                self.compare_x = max(0.0, min(1.0, (pos.x() - r.left()) / r.width()))
            self.update()
            return
        if self.compare_img is not None and abs(pos.x() - self._compare_line_x()) < 14:
            self.setCursor(Qt.CursorShape.SplitHCursor)
        if self.text_mode:
            if self._marquee:
                self._marquee = (self._marquee[0], pos)
                self._select_marquee()
            else:
                hit = self._text_hit(pos)
                if hit is not None and self.text_boxes[hit][2] == "qr":
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                else:
                    self.setCursor(Qt.CursorShape.IBeamCursor)
            return
        if self.crop_mode:
            if self._crop_drag:
                self._apply_crop_drag(pos)
            else:
                k = self._hit_handle(pos)
                cur = {
                    "tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
                    "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
                    "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
                    "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
                    "move": Qt.CursorShape.SizeAllCursor,
                }.get(k)
                if cur:
                    self.setCursor(cur)
                else:
                    self.unsetCursor()
            return
        if self._drag and not self._fit:
            start, pan0 = self._drag
            self._pan = pan0 + (pos - start)
            self._clamp_pan()
            self.update()
        elif not self._fit:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self._crop_drag = None
        self._compare_drag = False
        if self._active_stroke is not None:
            st = self._active_stroke
            self._active_stroke = None
            self.markup_strokes = list(self.markup_strokes) + [st]
            self.update()
            self.stroke_committed.emit(list(self.markup_strokes))
            return
        if self._erasing:
            self._erasing = False
            if self._erase_dirty:
                self._erase_dirty = False
                self.stroke_committed.emit(list(self.markup_strokes))
            return
        if self._brush_last is not None:
            self._brush_last = None
            self.brush_changed.emit()
            return
        if self._marquee is not None:
            self._marquee = None
            self.update()
            txt = self.selected_text()
            if txt:
                self.text_selected.emit(txt)
            return
        if not self.crop_mode:
            if not self._fit:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()

    def mouseDoubleClickEvent(self, e):
        if self.crop_mode or e.button() != Qt.MouseButton.LeftButton:
            return
        # Çift tık: tam ekran aç/kapat (yakınlaştırma tekerlek, +/−, 0 ve 1 tuşlarıyla)
        self.double_clicked.emit()

    def resizeEvent(self, e):
        self._stop_zoom_anim()
        self._clamp_pan()
        super().resizeEvent(e)
        if self._fit:
            self.zoom_changed.emit(self.zoom_percent())

    # ---------------------------------------------------------------- çizim
    def paintEvent(self, e):
        p = QPainter(self)
        from .theme import fluent_style
        bg = QColor(self.bg_override) if self.bg_override else QColor(media_bg() if (not self.crop_mode or fluent_style()) else "#0b0b0b")
        p.fillRect(self.rect(), bg)
        pm = self._pixmap()
        if pm is None:
            return
        w, h = self._img_size()
        s = self.scale()
        c = self._center()
        p.save()
        p.translate(c)
        p.rotate(self._rot)
        target = QRectF(-w * s / 2, -h * s / 2, w * s, h * s)
        if self._has_alpha:
            if self.alpha_bg and self.alpha_bg != "checker":
                p.fillRect(target, QColor(self.alpha_bg))
            else:
                if self._checker is None:
                    self._checker = _checker()
                p.fillRect(target, QBrush(self._checker))
        smooth = s < 1.999
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)
        p.drawPixmap(target, pm, QRectF(pm.rect()))
        if self.markup_strokes or self._active_stroke is not None:
            from .markup import paint_strokes
            all_st = self.markup_strokes + ([self._active_stroke] if self._active_stroke is not None else [])
            paint_strokes(p, all_st, target)
        if self.compare_img is not None:
            self._paint_compare(p, target, smooth)
        p.restore()
        if self.crop_mode:
            self._paint_crop(p)
        if self.text_mode:
            self._paint_text(p)
        if self.brush_mode:
            self._paint_brush(p)
        if self.loupe and self._mouse is not None:
            self._paint_loupe(p, pm)

    # ---------------------------------------------------------------- yardımcı katmanlar
    def _image_widget_rect(self):
        w, h = self._img_size()
        return QRectF(self.img_to_widget(QPointF(0, 0)), self.img_to_widget(QPointF(w, h)))

    def color_at(self, pos):
        """İmlecin altındaki pikselin rengi (görselin dışındaysa None)."""
        if not self._frames or self._rot:
            return None
        pt = self.widget_to_img(pos)
        im = self._frames[self._frame]
        x, y = int(pt.x()), int(pt.y())
        if 0 <= x < im.width() and 0 <= y < im.height():
            return QColor(im.pixel(x, y))
        return None

    # Önce / sonra
    def set_compare(self, img):
        """img: "önce" görüntüsü (gösterilenle aynı boyutta QImage) ya da None (kapat)."""
        self.compare_img = img if img is not None and not img.isNull() else None
        self._compare_pm = QPixmap.fromImage(self.compare_img) if self.compare_img is not None else None
        if self.compare_img is not None:
            self._rot = 0
        self.unsetCursor()
        self.update()

    def _compare_line_x(self):
        r = self._image_widget_rect()
        return r.left() + r.width() * self.compare_x

    def _paint_compare(self, p, target, smooth):
        # Koordinatlar dönmüş/taşınmış (merkez) uzayda: soldaki kısma "önce"yi çiz
        cut = target.left() + target.width() * self.compare_x
        p.save()
        p.setClipRect(QRectF(target.left(), target.top(), cut - target.left(), target.height()))
        if self._has_alpha:
            p.fillRect(target, media_bg())
        p.drawPixmap(target, self._compare_pm, QRectF(self._compare_pm.rect()))
        p.restore()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 230), 2))
        p.drawLine(QPointF(cut, target.top()), QPointF(cut, target.bottom()))
        cy = target.center().y()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawEllipse(QPointF(cut, cy), 15, 15)
        p.setPen(QPen(QColor(30, 30, 30), 2))
        for d in (-1, 1):                               # ‹ › okları
            p.drawLine(QPointF(cut + d * 3, cy - 5), QPointF(cut + d * 8, cy))
            p.drawLine(QPointF(cut + d * 8, cy), QPointF(cut + d * 3, cy + 5))
        f = p.font()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        for txt, left in ((self.compare_labels[0], True), (self.compare_labels[1], False)):
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(txt) + 16
            x = target.left() + 10 if left else target.right() - tw - 10
            rr = QRectF(x, target.top() + 10, tw, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(rr, 12, 12)
            p.setPen(QColor(255, 255, 255))
            p.drawText(rr, Qt.AlignmentFlag.AlignCenter, txt)

    compare_labels = ("", "")

    # Yazı modu
    def set_text_boxes(self, boxes):
        """boxes: [(QRectF görsel koordinatı, metin, "word" | "qr", satır no)] ya da None (yazı modunu kapat)."""
        self.text_mode = boxes is not None
        self.text_boxes = list(boxes or [])
        self.text_sel = set()
        self._marquee = None
        if self.text_mode:
            self._rot = 0
            self.setCursor(Qt.CursorShape.IBeamCursor)
        else:
            self.unsetCursor()
        self.update()

    def _box_widget(self, r):
        return QRectF(self.img_to_widget(r.topLeft()), self.img_to_widget(r.bottomRight()))

    def _text_hit(self, pos):
        for i, (r, _t, _k, _l) in enumerate(self.text_boxes):
            if self._box_widget(r).adjusted(-2, -2, 2, 2).contains(pos):
                return i
        return None

    def _select_marquee(self):
        a, b = self._marquee
        m = QRectF(a, b).normalized()
        if m.width() < 3 and m.height() < 3:          # tek tık: üstündeki kelime
            hit = self._text_hit(b)
            self.text_sel = {hit} if hit is not None else set()
        else:
            self.text_sel = {i for i, (r, _t, k, _l) in enumerate(self.text_boxes)
                             if k == "word" and self._box_widget(r).intersects(m)}
        self.update()

    def select_all_text(self):
        self.text_sel = {i for i, b in enumerate(self.text_boxes) if b[2] == "word"}
        self.update()
        return self.selected_text()

    def selected_text(self):
        """Seçili kelimeler satır satır (satır içinde soldan sağa)."""
        rows = {}
        for i in sorted(self.text_sel):
            r, txt, kind, line = self.text_boxes[i]
            if kind == "word":
                rows.setdefault(line, []).append((r.left(), txt))
        return "\n".join(" ".join(t for _, t in sorted(rows[k])) for k in sorted(rows))

    def _paint_text(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))       # yazılar öne çıksın
        for i, (r, _t, kind, _l) in enumerate(self.text_boxes):
            wr = self._box_widget(r).adjusted(-2, -1, 2, 1)
            if kind == "qr":
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.setBrush(QColor(255, 255, 255, 40))
                p.drawRoundedRect(wr, 6, 6)
                continue
            sel = i in self.text_sel
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(62, 166, 255, 120) if sel else QColor(255, 255, 255, 46))
            p.drawRoundedRect(wr, 3, 3)
        if self._marquee:
            a, b = self._marquee
            p.setPen(QPen(QColor(255, 255, 255, 200), 1, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 255, 255, 25))
            p.drawRect(QRectF(a, b).normalized())

    # Büyüteç
    def _paint_loupe(self, p, pm):
        R = 110
        from .config import prefs
        zoom = float(prefs.get("loupe_zoom", 3))
        c = self._mouse
        src_c = self.widget_to_img(c)
        s = self.scale() * zoom
        half = R / s
        src = QRectF(src_c.x() - half, src_c.y() - half, 2 * half, 2 * half)
        dst = QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addEllipse(dst)
        p.setClipPath(path)
        p.fillRect(dst, QColor(media_bg()))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, s < 4)
        if not self._rot:
            p.drawPixmap(dst, pm, src)
        p.restore()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 90), 4))
        p.drawEllipse(dst.adjusted(1, 1, -1, -1))
        p.setPen(QPen(QColor(255, 255, 255, 235), 2))
        p.drawEllipse(dst)

    # Çizim (Markup)
    def set_markup_mode(self, on: bool):
        self.markup_mode = bool(on)
        self._active_stroke = None
        self._erasing = False
        self._erase_dirty = False
        if self.markup_mode:
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.unsetCursor()
        self.update()

    def set_markup_tool(self, tool: str, col: str, size: int, style: str):
        self.markup_tool = tool
        self.markup_color = col
        self.markup_size = int(size)
        self.markup_style = style

    def set_markup_strokes(self, strokes: list):
        self.markup_strokes = list(strokes or [])
        self._active_stroke = None
        self.update()

    def _widget_to_norm(self, pos: QPointF):
        pt = self.widget_to_img(pos)
        w, h = self._img_size()
        return pt.x() / max(1, w), pt.y() / max(1, h)

    def _erase_stroke_at(self, nx: float, ny: float) -> bool:
        from .markup import hit_test_stroke
        kept = [s for s in self.markup_strokes if not hit_test_stroke(s, nx, ny)]
        if len(kept) != len(self.markup_strokes):
            self.markup_strokes = kept
            self.update()
            return True
        return False

    # Silme fırçası
    def set_brush_mode(self, on):
        self.brush_mode = on
        self._brush_last = None
        if on:
            self._rot = 0
            w, h = self._img_size()
            self.brush_mask = QImage(w, h, QImage.Format.Format_Grayscale8)
            self.brush_mask.fill(0)
            self.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self.brush_mask = None
            self.unsetCursor()
        self.update()

    def clear_brush(self):
        if self.brush_mask is not None:
            self.brush_mask.fill(0)
            self.update()

    def brush_empty(self):
        if self.brush_mask is None:
            return True
        import numpy as np
        b = self.brush_mask.constBits()
        b.setsize(self.brush_mask.sizeInBytes())
        return not np.frombuffer(b, np.uint8).any()

    def _brush_paint(self, a, b):
        if self.brush_mask is None:
            return
        q = QPainter(self.brush_mask)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor(255, 255, 255), max(1.0, self.brush_size / max(self.scale(), 1e-6)), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        if a == b:                      # tek tık: sıfır uzunluklu çizgi hiç çizilmiyor, nokta koy
            r = q.pen().widthF() / 2
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(QColor(255, 255, 255))
            q.drawEllipse(a, r, r)
        else:
            q.drawLine(a, b)
        q.end()
        self.update()

    def _paint_brush(self, p):
        if self.brush_mask is not None:
            tint = QImage(self.brush_mask.size(), QImage.Format.Format_ARGB32_Premultiplied)
            tint.fill(QColor(255, 60, 60))
            tint.setAlphaChannel(self.brush_mask)
            q = QPainter(tint)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            q.fillRect(tint.rect(), QColor(0, 0, 0, 140))
            q.end()
            p.drawImage(self._image_widget_rect(), tint)
        if self._mouse is not None:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = self.brush_size / 2
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 160), 3))
            p.drawEllipse(self._mouse, r, r)
            p.setPen(QPen(QColor(255, 255, 255), 1.5))
            p.drawEllipse(self._mouse, r, r)

    def _paint_crop(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.crop_widget_rect()
        # Yalnızca görselin kırpma dışında kalan kısmını karart; etrafındaki #202020 zemin siyahlaşmasın
        full = self._image_widget_rect()
        shade = QColor(0, 0, 0, 145)
        if r.top() > full.top():
            p.fillRect(QRectF(full.left(), full.top(), full.width(), r.top() - full.top()), shade)
        if r.bottom() < full.bottom():
            p.fillRect(QRectF(full.left(), r.bottom(), full.width(), full.bottom() - r.bottom()), shade)
        if r.left() > full.left():
            p.fillRect(QRectF(full.left(), r.top(), r.left() - full.left(), r.height()), shade)
        if r.right() < full.right():
            p.fillRect(QRectF(r.right(), r.top(), full.right() - r.right(), r.height()), shade)
        # Üçler kuralı kılavuz çizgileri
        p.setPen(QPen(QColor(255, 255, 255, 75), 1))
        for i in (1, 2):
            x = r.left() + r.width() * i / 3
            y = r.top() + r.height() * i / 3
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        # İnce beyaz çerçeve
        p.setPen(QPen(QColor(255, 255, 255, 210), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        # Fotoğraflar tarzı kalın beyaz L köşe tutamakları + kısa kenar çubukları
        arm = min(22.0, r.width() * 0.22, r.height() * 0.22)
        bar = min(24.0, r.width() * 0.22, r.height() * 0.22)
        pen = QPen(QColor("#ffffff"), 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        # 4 köşe L
        for (cx, cy, dx, dy) in (
            (r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
            (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1),
        ):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * arm, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * arm))
        # 4 kenar ortası kısa çubuk
        mx, my = r.center().x(), r.center().y()
        p.drawLine(QPointF(mx - bar / 2, r.top()), QPointF(mx + bar / 2, r.top()))
        p.drawLine(QPointF(mx - bar / 2, r.bottom()), QPointF(mx + bar / 2, r.bottom()))
        p.drawLine(QPointF(r.left(), my - bar / 2), QPointF(r.left(), my + bar / 2))
        p.drawLine(QPointF(r.right(), my - bar / 2), QPointF(r.right(), my + bar / 2))
        # Boyut etiketi: kırpma alanının alt ortasında koyu yuvarlak kapsül
        txt = f"{int(self.crop.width())} × {int(self.crop.height())}"
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(txt) + 18
        lx = r.center().x() - tw / 2
        ly = min(full.bottom() - 32, r.bottom() - 34) if r.height() > 70 else max(4, r.top() - 30)
        lab = QRectF(lx, ly, tw, 24)
        p.setBrush(QColor(28, 28, 28, 215))
        p.setPen(QPen(QColor(255, 255, 255, 28), 1))
        p.drawRoundedRect(lab, 6, 6)
        p.setPen(QColor("#f3f3f3"))
        p.drawText(lab, Qt.AlignmentFlag.AlignCenter, txt)
