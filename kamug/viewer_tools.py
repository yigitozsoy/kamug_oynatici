"""Görüntüleyici araçları (MainWindow'a karışım sınıfı olarak eklenir):

- Yazıyı kopyala (O): görseldeki yazı kelime kutularıyla bulunur, sürükleyerek seçilen panoya gider; QR / barkoda
  tıklayınca içeriği kopyalanır ya da bağlantı açılır.
- Büyüteç (Z basılı tutunca), histogram + imlecin altındaki renk (H).
- Ayıklama modu (C): P tut, X reddet (çöpe), U işareti kaldır, 1-5 yıldız, 0 yıldızı sil; işaretleyince sonrakine geçer.
- Görselle ara (Ctrl+L, visual_search.py): görselin ya da videodaki karenin tamamı / bir bölümü tarayıcıda aranır.
- Benzer fotoğrafları bul, konumu haritada aç, masaüstü arka planı yap.
"""
import os

from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer, QUrl
from PyQt6.QtGui import QColor, QPainter, QPen, QDesktopServices, QImage
from PyQt6.QtWidgets import QApplication, QWidget, QMenu, QMessageBox

from . import thumbs
from .config import prefs
from .i18n import t


class HistogramHUD(QWidget):
    """Görüntüleyicinin sağ üstünde: RGB histogramı + imlecin altındaki rengin kodu."""
    W, H = 260, 150

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(self.W, self.H)
        self.hist = None          # (r, g, b, l) her biri 64 kutulu, 0..1
        self.color = None
        self.hide()

    def set_image(self, img: QImage):
        import numpy as np
        if img is None or img.isNull():
            self.hist = None
            self.update()
            return
        small = img.scaled(400, 400, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.FastTransformation).convertToFormat(QImage.Format.Format_RGB32)
        ptr = small.constBits()
        ptr.setsize(small.sizeInBytes())
        a = np.frombuffer(ptr, np.uint8).reshape(small.height(), small.bytesPerLine() // 4, 4)[:, :small.width()]
        b, g, r = a[..., 0], a[..., 1], a[..., 2]
        lum = (0.299 * r + 0.587 * g + 0.114 * b).astype(np.uint8)
        hs = [np.bincount((c >> 2).ravel(), minlength=64).astype(float) for c in (r, g, b, lum)]
        top = max(h.max() for h in hs) or 1.0
        self.hist = [h / top for h in hs]
        self.update()

    def set_color(self, c):
        if c != self.color:
            self.color = c
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 15, 15, 205))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        area = QRectF(10, 10, self.W - 20, self.H - 50)
        if self.hist:
            from PyQt6.QtGui import QPainterPath
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            for h, col in zip(self.hist[:3], (QColor(255, 70, 70, 150), QColor(70, 220, 90, 150),
                                              QColor(70, 140, 255, 150))):
                path = QPainterPath(QPointF(area.left(), area.bottom()))
                for i, v in enumerate(h):
                    path.lineTo(area.left() + area.width() * i / 63, area.bottom() - area.height() * v)
                path.lineTo(area.right(), area.bottom())
                path.closeSubpath()
                p.setBrush(col)
                p.drawPath(path)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawLine(QPointF(area.left(), area.bottom()), QPointF(area.right(), area.bottom()))
        # imlecin altındaki renk
        y = self.H - 32
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        if self.color is not None:
            c = self.color
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            p.setBrush(c)
            p.drawRoundedRect(QRectF(10, y, 22, 22), 5, 5)
            p.setPen(QColor(235, 235, 235))
            p.drawText(QRectF(40, y, self.W - 50, 22), Qt.AlignmentFlag.AlignVCenter,
                       f"#{c.red():02X}{c.green():02X}{c.blue():02X}   RGB {c.red()}, {c.green()}, {c.blue()}")
        else:
            p.setPen(QColor(170, 170, 170))
            p.drawText(QRectF(10, y, self.W - 20, 22), Qt.AlignmentFlag.AlignVCenter, t("hist_hover"))


class CullBadge(QWidget):
    """Görüntüleyicinin sol üstünde: yıldızlar + işaret (ayıklama modunda ya da puanlı fotoğrafta)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.stars, self.flag, self.mode = 0, None, False
        self.setFixedHeight(34)
        self.hide()

    def set_state(self, stars, flag, mode):
        self.stars, self.flag, self.mode = stars, flag, mode
        self.setVisible(mode or bool(stars) or bool(flag))
        fm = self.fontMetrics()
        w = 14 + 5 * 18 + 10
        if self.flag:
            w += fm.horizontalAdvance(t("cull_" + self.flag)) + 30
        if self.mode:
            w += fm.horizontalAdvance(t("cull_mode_short")) + 24
        self.setFixedWidth(w)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 15, 15, 190))
        p.drawRoundedRect(QRectF(self.rect()), 17, 17)
        x = 14.0
        if self.mode:
            p.setPen(QColor(200, 200, 200))
            tw = self.fontMetrics().horizontalAdvance(t("cull_mode_short"))
            p.drawText(QRectF(x, 0, tw, self.height()), Qt.AlignmentFlag.AlignVCenter, t("cull_mode_short"))
            x += tw + 14
        f = p.font()
        f.setPixelSize(16)
        p.setFont(f)
        for i in range(5):
            p.setPen(QColor("#ffd54a") if i < self.stars else QColor(255, 255, 255, 70))
            p.drawText(QRectF(x, 0, 18, self.height()), Qt.AlignmentFlag.AlignCenter, "★")
            x += 18
        if self.flag:
            f.setPixelSize(13)
            f.setBold(True)
            p.setFont(f)
            txt = t("cull_" + self.flag)
            col = QColor("#5ad17a") if self.flag == "pick" else QColor("#ff6b6b")
            tw = p.fontMetrics().horizontalAdvance(txt) + 18
            rr = QRectF(x + 10, 6, tw, self.height() - 12)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 60))
            p.drawRoundedRect(rr, 11, 11)
            p.setPen(col)
            p.drawText(rr, Qt.AlignmentFlag.AlignCenter, txt)


class ViewerToolsMixin:
    """MainWindow'a eklenir; self.viewer, self.current, self.osd, self.info, self.lib kullanır."""

    def _vt_init(self):
        self._cull = False
        self._loupe_key = False
        self._text_job = None
        self._gps = None
        self.hist_hud = HistogramHUD(self.viewer)
        self.cull_badge = CullBadge(self.viewer)
        self.viewer.text_selected.connect(self._text_copied)
        self.viewer.text_box_clicked.connect(self._code_clicked)
        self.viewer.pixel_hover.connect(self.hist_hud.set_color)
        self.viewer.installEventFilter(self)
        from . import visual_search
        QTimer.singleShot(8000, visual_search.cleanup)      # önceki oturumdan kalan arama sayfaları

    def _vt_place(self):
        v = self.viewer
        self.hist_hud.move(v.width() - self.hist_hud.width() - 16, 16)
        self.cull_badge.move(16, 16)

    def _vt_item_changed(self, item):
        """Yeni dosya açılınca: yazı modu kapanır, histogram / rozet / konum düğmesi tazelenir."""
        if self.viewer.text_mode:
            self.viewer.set_text_boxes(None)
        is_img = item is not None and item.is_image and not item.is_stream
        self._gps = None
        if is_img:
            from .photo_tools import gps
            self._gps = gps(item.path)
        self.info.set_location(self._gps is not None)
        self._vt_badge()
        self.hist_hud.setVisible(is_img and bool(prefs.get("img_histogram", False)))
        self._vt_place()

    def _vt_image_shown(self):
        if self.hist_hud.isVisible():
            self.hist_hud.set_image(self.viewer.image())

    # ---------------------------------------------------------------- yazıyı kopyala
    def toggle_image_text(self):
        v = self.viewer
        if self.current is None or not self.current.is_image or not v.has_image():
            return
        if v.text_mode:
            v.set_text_boxes(None)
            return
        if self._text_job is not None:
            return
        from .image_text import find_all
        path = self.current.path
        self.osd(t("ocr_img_working"))

        def done(res, path=path):
            self._text_job = None
            if self.current is None or self.current.path != path:
                return
            lines, codes = res
            boxes = []
            for n, ln in enumerate(lines):
                for word, x, y, w, h in ln:
                    boxes.append((QRectF(x, y, w, h), word, "word", n))
            for txt, x, y, w, h in codes:
                boxes.append((QRectF(x, y, w, h), txt, "qr", -1))
            if not boxes:
                self.osd(t("ocr_img_none"))
                return
            v.set_text_boxes(boxes)
            if codes and not lines:
                self.osd(t("ocr_img_codes", n=len(codes)))
            else:
                self.osd(t("ocr_img_found", n=len(lines)))

        def fail(msg):
            self._text_job = None
            self.osd(t("ocr_no_language") if msg == "no-ocr-language" else t("ocr_img_failed") + " " + msg)
        self._text_job = thumbs.run_async(find_all, v.image(), on_done=done, on_fail=fail)

    def _text_copied(self, txt):
        QApplication.clipboard().setText(txt)
        self.osd(t("ocr_img_copied", n=len(txt)))

    def copy_all_text(self):
        txt = self.viewer.select_all_text()
        if txt:
            self._text_copied(txt)

    def _code_clicked(self, i):
        txt = self.viewer.text_boxes[i][1]
        m = QMenu(self)
        m.addAction(t("ocr_code_copy"), lambda: (QApplication.clipboard().setText(txt), self.osd(t("copied"))))
        if txt.lower().startswith(("http://", "https://")):
            m.addAction(t("ocr_code_open"), lambda: QDesktopServices.openUrl(QUrl(txt)))
        m.addSeparator()
        a = m.addAction(txt if len(txt) < 70 else txt[:67] + "…")
        a.setEnabled(False)
        from PyQt6.QtGui import QCursor
        m.exec(QCursor.pos())

    # ---------------------------------------------------------------- büyüteç, histogram
    def set_loupe(self, on):
        self.viewer.loupe = on
        if on:
            from PyQt6.QtGui import QCursor
            self.viewer._mouse = QPointF(self.viewer.mapFromGlobal(QCursor.pos()))
        self.viewer.update()

    def toggle_histogram(self):
        on = not prefs.get("img_histogram", False)
        prefs.set("img_histogram", on)
        self.hist_hud.setVisible(on and self.current is not None and self.current.is_image)
        self._vt_place()
        if on:
            self.hist_hud.set_image(self.viewer.image())
            self.hist_hud.raise_()

    # ---------------------------------------------------------------- ayıklama
    def toggle_cull(self):
        self._cull = not self._cull
        self.osd(t("cull_on") if self._cull else t("cull_off"))
        self._vt_badge()

    def _vt_badge(self):
        from .photo_tools import ratings
        it = self.current
        if it is None or not it.is_image or it.is_stream:
            self.cull_badge.hide()
            return
        r = ratings()
        self.cull_badge.set_state(r.stars(it.path), r.flag(it.path), self._cull)
        self.cull_badge.raise_()

    def cull_key(self, k, text):
        """Ayıklama modunda tuşlar. True: tuş kullanıldı."""
        from .photo_tools import ratings
        it = self.current
        if not self._cull or it is None or not it.is_image:
            return False
        K = Qt.Key
        r = ratings()
        if k == K.Key_P:
            r.set(it.path, flag="pick")
            self.osd(t("cull_pick"))
            self._vt_badge()
            if prefs.get("cull_auto_next", True):
                self._cull_next()
        elif k == K.Key_X:
            r.set(it.path, flag="reject")
            self._vt_badge()
            if prefs.get("cull_reject_trash", True):
                self._cull_reject(it)
            else:
                self.osd(t("cull_reject"))
                if prefs.get("cull_auto_next", True):
                    self._cull_next()
        elif k == K.Key_U:
            r.set(it.path, flag=None)
            self._vt_badge()
        elif K.Key_0 <= k <= K.Key_5:
            n = k - K.Key_0
            r.set(it.path, stars=n)
            self.osd("★" * n if n else t("cull_stars_cleared"))
            self._vt_badge()
            self.sidebar.view.viewport().update()
        else:
            return False
        self.sidebar.view.viewport().update()
        return True

    def _cull_next(self):
        nxt = self.lib.neighbor(1)
        if nxt is not None:
            self.load_item(nxt)

    def _cull_reject(self, item):
        """Reddedilen fotoğraf onay sormadan Geri Dönüşüm Kutusu'na (oradan geri alınabilir)."""
        self.trash_item(item, confirm=False)
        self.osd(t("cull_rejected"))

    # ---------------------------------------------------------------- benzer, konum, arka plan
    # ---------------------------------------------------------------- görselle ara
    def _add_lens_menu(self, m):
        from .visual_search import engine_name
        m.addAction(t("vs_whole", site=engine_name()) + "\tCtrl+L", self.visual_search)
        m.addAction(t("vs_part") + "\tCtrl+Shift+L", lambda: self.visual_search(region=True))

    def visual_search(self, region=False):
        """Gösterilen görseli ya da videonun o anki karesini arar; region: önce bir bölüm seçtirir."""
        it = self.current
        if it is None:
            return
        if it.is_image:
            if self.viewer.has_image():
                self._vs_go(self.viewer.image(), region)
        elif it.is_video and self.engine is not None:
            if self.engine.is_playing():
                self.toggle_play()
            import tempfile
            import uuid
            path = os.path.join(tempfile.gettempdir(), f"kamug_{uuid.uuid4().hex}.png")
            if self.engine.snapshot(path):
                QTimer.singleShot(150, lambda: self._vs_frame(path, region, it))
            else:
                self.osd(t("vs_failed"))

    def _vs_frame(self, path, region, item, tries=0):
        """VLC kareyi arka planda yazar: tam okunana kadar bekle, sonra geçici dosyayı sil."""
        img = QImage(path)
        if img.isNull() and tries < 15:
            QTimer.singleShot(150, lambda: self._vs_frame(path, region, item, tries + 1))
            return
        try:
            os.remove(path)
        except OSError:
            pass
        if self.current is not item:
            return
        if img.isNull():
            self.osd(t("vs_failed"))
        else:
            self._vs_go(img, region)

    def _vs_go(self, img, region):
        from . import visual_search as vs
        if region:
            from PyQt6.QtGui import QPixmap
            from .transcript_panel import RegionDialog
            d = RegionDialog(QPixmap.fromImage(img), self, "vs_region_title vs_region_hint vs_region_all vs_region_use")
            if not d.exec():
                return
            img = vs.crop(img, d.region)
        site = vs.engine_name()
        if not prefs.get("vs_ok", False):
            if QMessageBox.question(self, t("act_lens"), t("vs_confirm", site=site)) != QMessageBox.StandardButton.Yes:
                return
            prefs.set("vs_ok", True)
        try:
            ok = vs.open_page(vs.write_page(img, t("vs_page")))
        except OSError:
            ok = False
        self.osd(t("vs_opening", site=site) if ok else t("vs_failed"))
        QTimer.singleShot((vs.KEEP_SEC + 1) * 1000, vs.cleanup)

    def find_similar(self):
        from .similar_dialog import SimilarDialog
        items = [i for i in self.lib.all_items if i.is_image]
        if len(items) < 2:
            self.osd(t("sim_none"))
            return
        SimilarDialog(self, [i.path for i in items]).exec()

    def open_location(self):
        if self._gps is None:
            return
        from .photo_tools import map_url
        QDesktopServices.openUrl(QUrl(map_url(*self._gps)))

    def set_as_wallpaper(self):
        it = self.current
        if it is None or not it.is_image:
            return
        from . import image_io, photo_tools

        def work(path=it.path):
            img = image_io.open_pil(path)
            f = photo_tools.wallpaper_file(img)
            photo_tools.set_wallpaper(f)
            return f
        thumbs.run_async(work, on_done=lambda _f: self.osd(t("wallpaper_set")),
                         on_fail=lambda msg: QMessageBox.warning(self, t("wallpaper"), t("wallpaper_failed") + "\n" + msg))

    def trash_hook(self, item):
        """Çöpe atılan dosyanın yıldız kaydı da silinsin."""
        from .photo_tools import ratings
        ratings().forget(item.path)

    def similar_trashed(self, paths):
        """Benzerler penceresinde silinenler: liste tazelenir, açık dosyaysa sonrakine geçilir."""
        from .photo_tools import ratings
        cur = self.current.path if self.current else None
        for p in paths:
            ratings().forget(p)
            self._image_cache.pop(p, None)
        self.lib.refresh()
        self._refresh_sidebar()
        if cur and not os.path.exists(cur):
            nxt = self.lib.items[0] if self.lib.items else None
            if nxt is not None:
                self.load_item(nxt)
