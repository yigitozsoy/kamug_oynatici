"""Üst çubuk: solda logo, ortada (isteğe bağlı) arama, sağda işlem düğmeleri ve pencere kontrolleri."""
from PyQt6.QtCore import Qt, pyqtSignal, QRectF, QPointF, QEvent
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QLineEdit, QToolButton, QSizePolicy

from .i18n import t
from .theme import theme, tinted_logo
from .widgets import IconButton


class TrafficLights(QWidget):
    """Mac görünümünde pencere düğmeleri: kapat / küçült / büyüt (üzerine gelince simgeler)."""
    clicked = pyqtSignal(str)
    D, GAP = 12, 8
    COLORS = {"close": ("#ff5f57", "#e0443e"), "min": ("#febc2e", "#dea123"), "max": ("#28c840", "#1aab29")}
    ORDER = ("close", "min", "max")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(3 * self.D + 2 * self.GAP + 4, self.D + 8)
        self.setMouseTracking(True)
        self._hover = False
        self._down = None

    def _at(self, x):
        for i, k in enumerate(self.ORDER):
            x0 = 2 + i * (self.D + self.GAP)
            if x0 - 3 <= x <= x0 + self.D + 3:
                return k
        return None

    def event(self, e):
        if e.type() == QEvent.Type.Enter:
            self._hover = True
            self.update()
        elif e.type() == QEvent.Type.Leave:
            self._hover = False
            self.update()
        return super().event(e)

    def mousePressEvent(self, e):
        self._down = self._at(e.position().x())
        self.update()

    def mouseReleaseEvent(self, e):
        k, self._down = self._down, None
        self.update()
        if k and k == self._at(e.position().x()):
            self.clicked.emit(k)

    def paintEvent(self, _e):
        from .theme import current_name
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        win = self.window()
        active = win.isActiveWindow() or self._hover or not win.isVisible() or win.pos().x() < -10000
        dark = current_name() == "dark"
        y = (self.height() - self.D) / 2
        for i, k in enumerate(self.ORDER):
            r = QRectF(2 + i * (self.D + self.GAP), y, self.D, self.D)
            fill, edge = self.COLORS[k]
            if not active:
                fill, edge = ("#3a3a3c", "#4a4a4c") if dark else ("#dcdcdc", "#c8c8c8")
            c = QColor(fill)
            if self._down == k:
                c = c.darker(125)
            p.setPen(QPen(QColor(edge), 0.6))
            p.setBrush(c)
            p.drawEllipse(r)
            if self._hover:
                p.setPen(QPen(QColor(0, 0, 0, 150), 1.3, cap=Qt.PenCapStyle.RoundCap))
                cx, cy, h = r.center().x(), r.center().y(), 3.0
                if k == "close":
                    p.drawLine(QPointF(cx - h, cy - h), QPointF(cx + h, cy + h))
                    p.drawLine(QPointF(cx - h, cy + h), QPointF(cx + h, cy - h))
                elif k == "min":
                    p.drawLine(QPointF(cx - h - 0.5, cy), QPointF(cx + h + 0.5, cy))
                else:
                    p.drawLine(QPointF(cx - h - 0.5, cy), QPointF(cx + h + 0.5, cy))
                    p.drawLine(QPointF(cx, cy - h - 0.5), QPointF(cx, cy + h + 0.5))
        p.end()


class DownloadChip(QWidget):
    """Başlık çubuğunda, "kamug •••" yanında "İndirmeler" sekmesi: sırada iş oldukça görünür; inerken halka +
    toplam yüzde, bitince kaç tanesinin indiği. Tıklayınca indirme penceresi (sırası) açılır."""
    clicked = pyqtSignal()
    R = 8
    SEP = "  ·  "

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.frac = 0.0
        self.state = ""                 # "" | run | done | fail
        self.text = ""
        self._hover = False
        self.label = t("dl_chip_label")
        self.setFixedHeight(30)
        self.hide()

    def set_progress(self, frac, running, done, failed, total, items=None):
        """İndirmeler sekmesi: sırada iş oldukça görünür ("İndirmeler · %43" / "· 3 indi"); sıra boşalınca gizlenir.
        running: inen + bekleyen; done / failed: bu turda bitenler; total: bu turun iş sayısı; items: sıradaki tüm iş."""
        from .config import prefs
        items = total if items is None else items
        if running:
            self.state = "run"
            p = int(max(0.0, min(1.0, frac)) * 100)
            self.frac = frac
            self.text = f"%{p}" if prefs.get("language", "tr") == "tr" else f"{p}%"
            self.setToolTip(t("dl_chip_tip", done=done, n=total, p=p))
        elif items:
            self.state = "fail" if failed and not done else "done"
            self.frac = 1.0
            if done and failed:
                self.text = t("dl_chip_partial", ok=done, fail=failed)
            elif failed:
                self.text = t("dl_chip_failed", n=failed)
            elif done:
                self.text = t("dl_chip_done", n=done)
            else:
                self.text = ""
            self.setToolTip(t("dl_chip_done_tip"))
        else:
            self.state = ""
        self.setVisible(bool(running or items))
        fm = QFontMetrics(self._font())
        w = 10 + 20 + 7 + fm.horizontalAdvance(self.label)
        if self.text:
            w += fm.horizontalAdvance(self.SEP + self.text)
        self.setFixedWidth(w + 12)
        self.update()

    def _font(self):
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold)
        return f

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _e):
        from . import icons
        from .theme import color, qcolor
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(color("hover")))
            p.drawRoundedRect(QRectF(self.rect()), self.R, self.R)
        h = self.height()
        cx, cy, r = 10 + 10, h / 2, 9.0
        ring = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        track = QColor(qcolor(color("text")))
        track.setAlpha(55)
        p.setPen(QPen(track, 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(ring)
        fg = qcolor(color("text"))
        if self.state == "run":
            pen = QPen(fg, 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(ring, 90 * 16, -int(360 * 16 * max(0.02, min(1.0, self.frac))))
        name = {"done": "check", "fail": "error"}.get(self.state, "download")
        ic = icons.icon(name, color("text"), 12).pixmap(12, 12)
        p.drawPixmap(int(cx - 6), int(cy - 6), ic)
        f = self._font()
        p.setFont(f)
        p.setPen(fg)
        x = cx + r + 7
        p.drawText(QRectF(x, 0, self.width(), h), Qt.AlignmentFlag.AlignVCenter, self.label)
        if self.text:
            x += QFontMetrics(f).horizontalAdvance(self.label)
            p.setPen(qcolor(color("text2")))
            p.drawText(QRectF(x, 0, self.width(), h), Qt.AlignmentFlag.AlignVCenter, self.SEP + self.text)
        p.end()


class TitleBar(QWidget):
    search_changed = pyqtSignal(str)
    open_file = pyqtSignal()
    open_folder = pyqtSignal()
    theme_clicked = pyqtSignal()
    pin_clicked = pyqtSignal()
    download_clicked = pyqtSignal()
    downloads_clicked = pyqtSignal()        # indirme göstergesi (sıra sürerken)
    update_clicked = pyqtSignal()
    prefs_clicked = pyqtSignal()
    sidebar_clicked = pyqtSignal()
    home_clicked = pyqtSignal()
    minimize = pyqtSignal()
    maximize = pyqtSignal()
    close = pyqtSignal()

    HEIGHT = 56

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(4)
        self._lay = lay
        # Mac görünümü: pencere düğmeleri solda trafik ışıkları
        self.lights = TrafficLights(self)
        self.lights.clicked.connect(lambda k: {"close": self.close, "min": self.minimize,
                                               "max": self.maximize}[k].emit())
        lay.addWidget(self.lights)
        lay.addSpacing(6)

        brand = QWidget(self)
        brand.setCursor(Qt.CursorShape.PointingHandCursor)
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(8, 0, 4, 0)
        bl.setSpacing(5)
        self.logo = QLabel()
        theme.bind(self.logo, lambda l: l.setPixmap(tinted_logo(24, l.devicePixelRatioF())))
        bl.addWidget(self.logo)
        self.wordmark = QLabel("kamug")
        self.wordmark.setObjectName("Wordmark")
        bl.addWidget(self.wordmark)
        brand.mousePressEvent = lambda e: self.home_clicked.emit()
        self.brand = brand
        lay.addWidget(brand)
        # Seçenekler: oynatıcının ⚙ düğmesiyle karışmasın diye ayar sürgüleri simgesi
        self.btn_prefs = IconButton("more_horiz", t("preferences"), 36, 24)
        self.btn_prefs.clicked.connect(self.prefs_clicked.emit)
        self.left_box = QHBoxLayout()
        self.left_box.setSpacing(4)
        # "kamug" küçük harflerinin görsel ortasıyla aynı hizada dursun
        self.left_box.setContentsMargins(0, 6, 0, 0)
        lay.addLayout(self.left_box)
        # indirme sırası sürerken: halka + yüzde (tıklayınca indirme penceresi)
        self.dl_chip = DownloadChip(self)
        self.dl_chip.clicked.connect(self.downloads_clicked.emit)
        self.dl_box = QHBoxLayout()
        self.dl_box.setContentsMargins(4, 6, 0, 0)
        self.dl_box.addWidget(self.dl_chip)
        lay.addLayout(self.dl_box)

        lay.addStretch(1)
        self.search = QLineEdit(self)
        self.search.setObjectName("SearchBox")
        self.search.setPlaceholderText(t("search_placeholder"))
        self.search.setFixedHeight(40)
        self.search.setMinimumWidth(180)
        self.search.setMaximumWidth(540)
        self.search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.search.setClearButtonEnabled(True)
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.textChanged.connect(self.search_changed.emit)
        lay.addWidget(self.search, 3)
        self.btn_search = QToolButton(self)
        self.btn_search.setObjectName("SearchBtn")
        self.btn_search.setFixedSize(64, 40)
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_search.setToolTip(t("search"))
        theme.icon(self.btn_search, "search", "text", 22)
        self.btn_search.clicked.connect(lambda: self.search_changed.emit(self.search.text()))
        lay.addWidget(self.btn_search)
        lay.addStretch(1)

        self.btn_open = IconButton("file_open", t("open_file_tip"), 40, 22)
        self.btn_open.clicked.connect(self.open_file.emit)
        self.btn_folder = IconButton("folder_open", t("open_folder_tip"), 40, 22)
        self.btn_folder.clicked.connect(self.open_folder.emit)
        self.btn_download = IconButton("download", t("yt_title"), 40, 22)
        self.btn_download.clicked.connect(self.download_clicked.emit)
        self.btn_update = IconButton("upgrade", t("up_title"), 40, 22, role="accent")
        self.btn_update.clicked.connect(self.update_clicked.emit)
        self.update_ready = False           # yeni sürüm bulununca set_update ile açılır
        self.btn_theme = IconButton("moon", t("theme_tip"), 40, 22)
        self.btn_theme.clicked.connect(self.theme_clicked.emit)
        self.btn_pin = IconButton("pin_outline", t("pin_tip"), 40, 21, checkable=True)
        self.btn_pin.clicked.connect(self.pin_clicked.emit)
        self.btn_menu = IconButton("queue", t("toggle_panel"), 40, 22, checkable=True)
        self.btn_menu.clicked.connect(self.sidebar_clicked.emit)
        self.right_box = QHBoxLayout()
        self.right_box.setSpacing(4)
        lay.addLayout(self.right_box)
        self._tb_widgets = {"prefs": self.btn_prefs, "open_file": self.btn_open, "open_folder": self.btn_folder,
                            "download": self.btn_download, "update": self.btn_update,
                            "theme": self.btn_theme, "pin": self.btn_pin, "panel": self.btn_menu}
        self._pin_allowed = True
        lay.addSpacing(10)

        self.btn_min = self._win_btn("win_min", "WinBtn", self.minimize)
        self.btn_max = self._win_btn("win_max", "WinBtn", self.maximize)
        self.btn_close = self._win_btn("close", "WinClose", self.close)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
        self.update_theme_icon()
        theme.changed.connect(lambda _: self.update_theme_icon())
        theme.changed.connect(lambda _: self.apply_style())
        self.apply_style()
        from .config import prefs
        self.set_search_visible(bool(prefs.get("show_search", False)))
        self.apply_personalization()

    def apply_personalization(self):
        """Düğmelerin sol/sağ grup, sıra ve görünürlüğünü tercihlerden uygular."""
        from . import layout_prefs as lp
        for box in (self.left_box, self.right_box):
            while box.count():
                box.takeAt(0)
        box = self.left_box
        for key, vis in lp.layout("titlebar"):
            if key == lp.SEP:
                box = self.right_box
                continue
            w = self._tb_widgets.get(key)
            if w is None:
                continue
            box.addWidget(w)
            show = bool(vis) and (key != "pin" or self._pin_allowed)
            if key == "download":                 # yalnızca Linkten indir açıksa
                from .config import prefs
                show = show and bool(prefs.get("yt_enabled", False))
            if key == "update":                   # yalnızca yeni sürüm varken
                show = show and self.update_ready
            w.setVisible(show)

    def apply_style(self):
        """YouTube (Windows düğmeleri sağda) ya da Mac görünümü (trafik ışıkları solda, daha alçak çubuk)."""
        from .theme import mac_style, fluent_style
        from .config import prefs
        fluent = fluent_style()
        mac = mac_style() or fluent
        # Mac görünümünde de pencere düğmeleri varsayılan olarak Windows'taki gibi sağda
        lights = mac_style() and prefs.get("window_buttons", "windows") == "mac"
        self.lights.setVisible(lights)
        # Windows 11: Fotoğraflar uygulaması gibi 48 px komut çubuğu, 40x36 düğmeler, pencere düğmeleri tam boy
        h = 48 if fluent else 46 if mac else self.HEIGHT
        for b in (self.btn_min, self.btn_max, self.btn_close):
            b.setVisible(not lights)
            b.setFixedSize(46, h if mac else 34)
        self.setFixedHeight(h)
        self._lay.setContentsMargins(12 if fluent else 16 if mac else 12, 0, 10 if lights else 0, 0)
        self.left_box.setContentsMargins(0, 0 if mac else 6, 0, 0)
        self.dl_box.setContentsMargins(4, 0 if mac else 6, 0, 0)
        for w in self._tb_widgets.values():
            if fluent:
                w.setFixedSize(40, 36)
                continue
            n = 32 if mac else (36 if w is self.btn_prefs else 40)
            w.setFixedSize(n, n)

    def paintEvent(self, e):
        super().paintEvent(e)
        from .theme import compact_style, side_bg, qcolor
        side = getattr(self.window(), "right", None)
        if not compact_style() or side is None or not side.isVisible():
            return
        x = side.mapTo(self.window(), side.rect().topLeft()).x() - self.mapTo(self.window(), self.rect().topLeft()).x()
        p = QPainter(self)
        p.fillRect(x, 0, side.width(), self.height(), QColor(side_bg()))
        p.fillRect(x, 0, 1, self.height(), qcolor("divider"))
        p.end()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange:
            self.lights.update()
        super().changeEvent(e)

    def set_update(self, version):
        """Yeni sürüm bulundu (version) ya da güncelleme düğmesi gizlensin (None)."""
        self.update_ready = bool(version)
        if version:
            self.btn_update.setToolTip(t("up_tip", v=version))
        self.apply_personalization()

    def set_search_visible(self, on):
        self.search.setVisible(on)
        self.btn_search.setVisible(on)
        if not on and self.search.text():
            self.search.clear()

    def set_sidebar_checked(self, on):
        self.btn_menu.setChecked(on)

    def is_drag_area(self, widget):
        """Pencereyi sürüklemek / Windows Snap için başlık çubuğunun boş alanı mı?"""
        return widget is self or widget is None

    def _win_btn(self, icon_name, obj, sig):
        b = QToolButton(self)
        b.setObjectName(obj)
        b.setFixedSize(46, 34)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.icon(b, icon_name, "text", 16)
        b.clicked.connect(sig.emit)
        return b

    def update_theme_icon(self):
        from .theme import current_name
        dark = current_name() == "dark"
        self.btn_theme.set_icon_name("sun" if dark else "moon")
        self.btn_theme.setToolTip(t("light_mode") if dark else t("dark_mode"))

    def set_pinned(self, on):
        self.btn_pin.setChecked(on)
        self.btn_pin.set_icon_name("pin" if on else "pin_outline")
        self.btn_pin.setToolTip(t("unpin_tip") if on else t("pin_tip"))

    def set_pin_allowed(self, allowed):
        self._pin_allowed = allowed
        self.apply_personalization()

    def set_maximized(self, on):
        theme.icon(self.btn_max, "win_restore" if on else "win_max", "text", 16)

    # Sürükleme, çift tıkla büyütme ve kenara yaslama (Snap) normalde Windows tarafından yapılır:
    # MainWindow.nativeEvent bu alan için HTCAPTION döndürür. Olay yine de buraya ulaşırsa
    # (ör. başlık ayrı bir yerel pencere olursa) aynı işi Qt üzerinden yap.
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.window().isFullScreen():
            h = self.window().windowHandle()
            if h:
                h.startSystemMove()
                return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.maximize.emit()
            return
        super().mouseDoubleClickEvent(e)
