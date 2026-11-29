"""Mac görünümünde pencerenin altındaki ince durum çubuğu: sırada kaçıncı, tür, çözünürlük, boyut, yakınlaştırma."""
import os

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel

from .i18n import t
from .library import fmt_time, human_size
from .theme import theme


class StatusBar(QWidget):
    HEIGHT = 26

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setObjectName("StatusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 14, 0)
        lay.setSpacing(18)
        self.lbl_pos = self._label(lay)
        self.lbl_meta = self._label(lay)
        lay.addStretch(1)
        self.lbl_right = self._label(lay)
        self._last = None
        # Boyut/süre gibi bilgiler geç geliyor: görünürken yarım saniyede bir tazele (metin aynıysa dokunmaz)
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.refresh)
        theme.changed.connect(lambda _: self.refresh())

    def _label(self, lay):
        lbl = QLabel(self)
        lbl.setObjectName("StatusText")
        lay.addWidget(lbl)
        return lbl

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
        pos = ""
        if w.lib.folder:
            folder = os.path.basename(os.path.normpath(w.lib.folder)) or w.lib.folder
            if it is not None and it in items:
                pos = f"{items.index(it) + 1} / {len(items)}  ·  {folder}"
            else:
                pos = f"{t('n_items', n=len(items))}  ·  {folder}"
        meta, right = [], ""
        if it is not None:
            meta.append(it.ext.upper().lstrip("."))
            if it.width and it.height:
                meta.append(f"{it.width}×{it.height}")
            if it.size:
                meta.append(human_size(it.size))
            if it.is_playable and it.duration and it.duration > 0:
                meta.append(fmt_time(it.duration))
            if not it.is_stream and it.date_str():
                meta.append(it.date_str())
            if it.is_image:
                z = w.overlay.lbl_zoom.text()
                right = f"{t('sb_zoom')} {z}" if z else ""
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
        txt = self.texts()
        if txt == self._last:
            return
        self._last = txt
        for lbl, s in zip((self.lbl_pos, self.lbl_meta, self.lbl_right), txt):
            lbl.setText(s)
            lbl.setVisible(bool(s))
