"""Alt çubuk: Mac görünümünde ince metin çubuğu, Windows 11 (Fluent) görünümünde Fotoğraflar tarzı
çizgisiz bilgi ve yakınlaştırma çubuğu."""
import os

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QToolButton, QMenu

from .i18n import t
from .library import fmt_time, human_size
from .theme import theme, fluent_style, color


class StatusBar(QWidget):
    HEIGHT = 26
    FLUENT_HEIGHT = 40

    info_clicked = pyqtSignal()
    slideshow_clicked = pyqtSignal()
    fit_clicked = pyqtSignal()
    zoom_in_clicked = pyqtSignal()
    zoom_out_clicked = pyqtSignal()
    zoom_preset = pyqtSignal(float)     # 0.0 = sığdır, >0 = ölçek (1.0 = %100)
    fullscreen_clicked = pyqtSignal()

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("StatusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.FLUENT_HEIGHT if fluent_style() else self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(10)
        self._lay = lay

        # Fluent sol: (i) bilgi düğmesi
        self.btn_info = self._icon_btn("info", t("act_info"), 30, 17, self.info_clicked.emit)
        lay.addWidget(self.btn_info)

        self.lbl_pos = self._label(lay)
        self.lbl_fmt = QLabel(self)
        self.lbl_fmt.setObjectName("StatusFmt")
        self.lbl_fmt.setFixedHeight(20)
        self.lbl_fmt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_fmt, 0, Qt.AlignmentFlag.AlignVCenter)
        self.lbl_meta = self._label(lay)
        lay.addStretch(1)
        self.lbl_right = self._label(lay)

        # Fluent sağ: görsel / 3D kontrolleri (slayt, sığdır, -, %39 ⌄, +, tam ekran)
        self.fluent_zoom_box = QWidget(self)
        zl = QHBoxLayout(self.fluent_zoom_box)
        zl.setContentsMargins(0, 0, 0, 0)
        zl.setSpacing(4)
        self.btn_slide = self._icon_btn("slideshow", t("slideshow"), 30, 17, self.slideshow_clicked.emit)
        self.btn_fit = self._icon_btn("fit", t("fit"), 30, 17, self.fit_clicked.emit)
        self.btn_zoom_out = self._icon_btn("remove", t("zoom_out"), 28, 16, self.zoom_out_clicked.emit)
        self.btn_zoom = QPushButton("100%", self.fluent_zoom_box)
        self.btn_zoom.setObjectName("StatusZoomBtn")
        self.btn_zoom.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_zoom.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_zoom.setMinimumWidth(56)
        self.btn_zoom.setToolTip(t("sb_zoom"))
        self.btn_zoom.clicked.connect(self._open_zoom_menu)
        self.btn_zoom_in = self._icon_btn("add", t("zoom_in"), 28, 16, self.zoom_in_clicked.emit)
        self.btn_full = self._icon_btn("fullscreen", t("fullscreen_tip"), 30, 17, self.fullscreen_clicked.emit)
        for w in (self.btn_slide, self.btn_fit, self.btn_zoom_out, self.btn_zoom, self.btn_zoom_in, self.btn_full):
            zl.addWidget(w)
        lay.addWidget(self.fluent_zoom_box)

        self._zoom_pct = 100
        self._last = None
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        theme.changed.connect(lambda _: self.apply_style())
        self.apply_style()

    def _icon_btn(self, ic, tip, box_size, ic_size, slot):
        b = QToolButton(self)
        b.setObjectName("StatusIconBtn")
        b.setFixedSize(box_size, 28)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setToolTip(tip)
        theme.icon(b, ic, "text2", ic_size)
        b.clicked.connect(slot)
        return b

    def _label(self, lay):
        lbl = QLabel(self)
        lbl.setObjectName("StatusText")
        lay.addWidget(lbl)
        return lbl

    def _open_zoom_menu(self):
        m = QMenu(self)
        a_fit = m.addAction(t("fit"))
        a_fit.triggered.connect(lambda: self.zoom_preset.emit(0.0))
        m.addSeparator()
        for pct in (25, 50, 75, 100, 150, 200, 300, 400):
            a = m.addAction(f"{pct}%")
            a.triggered.connect(lambda _=False, s=pct / 100.0: self.zoom_preset.emit(s))
        from PyQt6.QtCore import QPoint
        pos = self.btn_zoom.mapToGlobal(self.btn_zoom.rect().topLeft())
        m.exec(pos - QPoint(0, m.sizeHint().height() + 4))

    def set_zoom(self, pct: int):
        self._zoom_pct = int(pct)
        self.btn_zoom.setText(f"{self._zoom_pct}%")

    def set_slideshow(self, on: bool):
        theme.icon(self.btn_slide, "pause" if on else "slideshow", "text" if on else "text2", 17)

    def set_model_mode(self, on: bool):
        if on:
            theme.icon(self.btn_slide, "rotate_360", "text2", 17)
            self.btn_slide.setToolTip(t("autorotate"))
            self.btn_fit.setToolTip(t("reset_view"))
            self.btn_zoom.hide()
        else:
            theme.icon(self.btn_slide, "slideshow", "text2", 17)
            self.btn_slide.setToolTip(t("slideshow"))
            self.btn_fit.setToolTip(t("fit"))
            self.btn_zoom.show()

    def apply_style(self):
        fluent = fluent_style()
        self.setFixedHeight(self.FLUENT_HEIGHT if fluent else self.HEIGHT)
        self._lay.setContentsMargins(12 if fluent else 14, 0, 12 if fluent else 14, 0)
        self._lay.setSpacing(10 if fluent else 18)
        self.lbl_fmt.setStyleSheet(
            f"background: {color('surface_hover')}; color: {color('text')}; "
            "border-radius: 4px; padding: 1px 6px; font-size: 11px; font-weight: 600;"
        )
        self._last = None
        self.refresh()

    def showEvent(self, e):
        self._timer.start()
        self.refresh()
        super().showEvent(e)

    def hideEvent(self, e):
        self._timer.stop()
        super().hideEvent(e)

    def texts(self):
        """(sol, orta, sağ) metinleri; testte de kullanılır."""
        w = self.win
        it = w.current
        items = w.lib.items
        fluent = fluent_style()
        pos = ""
        if w.lib.folder:
            folder = os.path.basename(os.path.normpath(w.lib.folder)) or w.lib.folder
            if it is not None and it in items:
                pos = f"{items.index(it) + 1} / {len(items)}" if fluent else f"{items.index(it) + 1} / {len(items)}  ·  {folder}"
            else:
                pos = f"{t('n_items', n=len(items))}  ·  {folder}"
        meta, right = [], ""
        if it is not None:
            if not fluent:
                meta.append(it.ext.upper().lstrip("."))
            if it.width and it.height:
                meta.append(f"{it.width} × {it.height}" if fluent else f"{it.width}×{it.height}")
            if it.size:
                meta.append(human_size(it.size))
            if it.is_playable and it.duration and it.duration > 0:
                meta.append(fmt_time(it.duration))
            if not fluent and not it.is_stream and it.date_str():
                meta.append(it.date_str())
            if it.is_image:
                z = w.overlay.lbl_zoom.text()
                right = "" if fluent else (f"{t('sb_zoom')} {z}" if z else "")
            elif it.is_playable and w.engine is not None:
                try:
                    rate = w.engine.rate()
                except Exception:
                    rate = 1.0
                right = f"{t('sb_speed')} {rate:g}x" if rate and abs(rate - 1.0) > 0.01 else ""
        return pos, "  ·  ".join(m for m in meta if m), right

    def refresh(self):
        if not self.isVisible():
            return
        fluent = fluent_style()
        it = self.win.current
        self.btn_info.setVisible(fluent and it is not None and not it.is_stream)
        show_zoom = fluent and it is not None and (it.is_image or it.is_model)
        self.fluent_zoom_box.setVisible(show_zoom)
        if show_zoom:
            self.set_model_mode(it.is_model)
        fmt_txt = it.ext.upper().lstrip(".") if (fluent and it is not None and not it.is_stream and it.ext) else ""
        self.lbl_fmt.setText(fmt_txt)
        self.lbl_fmt.setVisible(bool(fmt_txt))
        txt = self.texts()
        if txt == self._last:
            return
        self._last = txt
        for lbl, s in zip((self.lbl_pos, self.lbl_meta, self.lbl_right), txt):
            lbl.setText(s)
            lbl.setVisible(bool(s))
