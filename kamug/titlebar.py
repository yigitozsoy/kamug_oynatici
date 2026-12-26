"""Üst çubuk: solda logo, ortada (isteğe bağlı) arama, sağda işlem düğmeleri ve pencere kontrolleri."""
from PyQt6.QtCore import Qt, pyqtSignal, QRectF, QPointF, QEvent, QTimer
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QLineEdit, QToolButton, QPushButton, QSizePolicy, QMenu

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
    media_action = pyqtSignal(str)          # Fluent üst çubuk: edit, rotate, delete, reveal, ...
    edit_action = pyqtSignal(str)           # Fluent düzenleme modu: back, compare, revert, undo, redo, markup, save, save_as, copy_image
    markup_changed = pyqtSignal(str, str, int, str)  # tool, color, size, style
    markup_clear = pyqtSignal()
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

        # Windows 11 (Fluent) görünümünde açık medyanın üst komut düğmeleri (Fotoğraflar uygulaması gibi)
        self.fluent_bar = QWidget(self)
        fl = QHBoxLayout(self.fluent_bar)
        fl.setContentsMargins(4, 0, 0, 0)
        fl.setSpacing(2)
        self.btn_f_edit = QPushButton(" " + t("act_edit_image"), self.fluent_bar)
        self.btn_f_edit.setObjectName("FluentEditBtn")
        self.btn_f_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_f_edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.icon(self.btn_f_edit, "edit", "text", 16)
        self.btn_f_edit.clicked.connect(lambda: self.media_action.emit("edit"))
        fl.addWidget(self.btn_f_edit)
        self._f_btns = {"edit": self.btn_f_edit}
        for key, ic, tip_key, chk in (
            ("rotate", "rotate_fluent", "rotate", False),
            ("delete", "delete_fluent", "act_delete", False),
            ("print", "print_fluent", "act_print", False),
            ("folder_panel", "folder_open", "toggle_panel", True),
            ("pin", "pin_outline", "pin_tip", True),
            ("series", "tv", "act_series", False),
            ("transcript", "notes", "act_transcript", False),
            ("download", "download", "act_download", False),
            ("more", "more_horiz", "more", False),
        ):
            b = IconButton(ic, t(tip_key), 34, 18, checkable=chk)
            b.setFixedSize(34, 30)
            if key == "pin":
                b.clicked.connect(self.pin_clicked.emit)
            else:
                b.clicked.connect(lambda _=False, k=key: self.media_action.emit(k))
            fl.addWidget(b)
            self._f_btns[key] = b
        self.fluent_bar.hide()
        lay.addWidget(self.fluent_bar)

        # Windows 11 (Fluent) düzenleme modu üst çubuğu: ←, karşılaştır, Sıfırla, geri al, yinele
        self.edit_left_bar = QWidget(self)
        el = QHBoxLayout(self.edit_left_bar)
        el.setContentsMargins(0, 0, 0, 0)
        el.setSpacing(2)
        self.btn_ed_back = IconButton("back", t("close"), 34, 18)
        self.btn_ed_back.setFixedSize(34, 30)
        self.btn_ed_back.clicked.connect(lambda: self.edit_action.emit("back"))
        self.btn_ed_compare = IconButton("compare", t("compare_tip"), 34, 18, checkable=True)
        self.btn_ed_compare.setFixedSize(34, 30)
        self.btn_ed_compare.clicked.connect(lambda: self.edit_action.emit("compare"))
        self.btn_ed_revert = QPushButton(t("reset"), self.edit_left_bar)
        self.btn_ed_revert.setObjectName("FluentRevertBtn")
        self.btn_ed_revert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ed_revert.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_ed_revert.clicked.connect(lambda: self.edit_action.emit("revert"))
        self.btn_ed_undo = IconButton("undo", t("undo") + " (Ctrl+Z)", 34, 18)
        self.btn_ed_undo.setFixedSize(34, 30)
        self.btn_ed_undo.clicked.connect(lambda: self.edit_action.emit("undo"))
        self.btn_ed_redo = IconButton("redo", t("redo") + " (Ctrl+Y)", 34, 18)
        self.btn_ed_redo.setFixedSize(34, 30)
        self.btn_ed_redo.clicked.connect(lambda: self.edit_action.emit("redo"))
        self.btn_ed_markup = IconButton("markup", t("markup_tip"), 34, 18, checkable=True)
        self.btn_ed_markup.setFixedSize(34, 30)
        self.btn_ed_markup.clicked.connect(lambda: self.edit_action.emit("markup"))
        self.btn_ed_compare.hide()
        for w in (self.btn_ed_back, self.btn_ed_revert, self.btn_ed_undo, self.btn_ed_redo, self.btn_ed_markup):
            el.addWidget(w)
        self.edit_left_bar.hide()
        lay.addWidget(self.edit_left_bar)

        # Çizim (Markup) modunda üst çubuğun ortasında Kalem / Fosforlu / Silgi araçları
        self._markup_mode = False
        self._mk_tool = "pen"
        self._mk_state = {
            "pen": ["#e81123", 8, "free"],
            "highlighter": ["#fff100", 28, "free"],
        }
        self._mk_pop = None
        self.markup_bar = QWidget(self)
        ml = QHBoxLayout(self.markup_bar)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(4)
        self.btn_mk_pen = IconButton("pen_tip", t("markup_pen"), 36, 18, checkable=True)
        self.btn_mk_pen.setFixedSize(38, 32)
        self.btn_mk_pen.clicked.connect(lambda: self._select_markup_tool("pen"))
        self.btn_mk_hi = IconButton("highlighter", t("markup_highlighter"), 36, 18, checkable=True)
        self.btn_mk_hi.setFixedSize(38, 32)
        self.btn_mk_hi.clicked.connect(lambda: self._select_markup_tool("highlighter"))
        self.btn_mk_eraser = IconButton("eraser", t("markup_eraser"), 36, 18, checkable=True)
        self.btn_mk_eraser.setFixedSize(38, 32)
        self.btn_mk_eraser.clicked.connect(lambda: self._select_markup_tool("eraser"))
        for b in (self.btn_mk_pen, self.btn_mk_hi, self.btn_mk_eraser):
            ml.addWidget(b)
        self.btn_mk_pen.setChecked(True)
        self.markup_bar.hide()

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
        self.btn_ed_save = QPushButton(t("save") + "  ⌄", self)
        self.btn_ed_save.setObjectName("FluentSaveBtn")
        self.btn_ed_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ed_save.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_ed_save.clicked.connect(self._open_edit_save_menu)
        self.btn_ed_save.hide()
        lay.addWidget(self.btn_ed_save)
        self._tb_widgets = {"prefs": self.btn_prefs, "open_file": self.btn_open, "open_folder": self.btn_folder,
                            "download": self.btn_download, "update": self.btn_update,
                            "theme": self.btn_theme, "pin": self.btn_pin, "panel": self.btn_menu}
        self._pin_allowed = True
        self._edit_mode = False
        self._item_name = ""
        self._item_kind = None
        self._item_stream = False
        self._item_printable = False
        self._series_mode = None
        self.lbl_filename = QLabel("", self)
        self.lbl_filename.setObjectName("TitleFilename")
        self.lbl_filename.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_filename.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl_filename.hide()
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
        from .theme import fluent_style
        from .config import prefs
        fluent = fluent_style()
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
            # Fluent'te tüm araç düğmeleri solda; sağ tarafta yalnızca pencere düğmeleri (— □ ×) kalır
            target_box = self.left_box if (fluent and key in ("prefs", "pin", "download")) else box
            target_box.addWidget(w)
            show = bool(vis) and (key != "pin" or self._pin_allowed)
            if key == "download":                 # yalnızca Linkten indir açıksa
                show = show and bool(prefs.get("yt_enabled", False))
            if key == "update":                   # yalnızca yeni sürüm varken
                show = show and self.update_ready
            # Fluent'te aydınlık/karanlık değiştirici ayarlarda, sağ panel düğmesi yok (soldaki klasör simgesi açar)
            if fluent and key in ("theme", "panel"):
                show = False
            # Medya açıkken pin ve ••• zaten fluent_bar içinde; tekrar etmesin
            if fluent and self._item_kind is not None and key in ("prefs", "pin"):
                show = False
            w.setVisible(show)
        self._update_fluent_bar()
        self._place_filename()
        QTimer.singleShot(0, self._place_filename)

    def set_item(self, item):
        """Açık medyaya göre Fluent üst çubuktaki dosya adını ve işlem düğmelerini günceller."""
        self._item_name = item.name if item else ""
        self._item_kind = item.kind if item else None
        self._item_stream = bool(item is not None and item.is_stream)
        from .formats import IMAGE_EXT, PDF_EXT, TEXT_EXT, ext_of
        self._item_printable = bool(item is not None and not item.is_stream and ext_of(item.path) in (IMAGE_EXT | PDF_EXT | TEXT_EXT))
        if item is None:
            self._series_mode = None
        is_img = self._item_kind == "image"
        self.btn_f_edit.setText(" " + (t("act_edit_image") if is_img else t("act_edit")))
        self.btn_f_edit.setToolTip(t("act_edit_image") if is_img else t("act_edit"))
        theme.icon(self.btn_f_edit, "edit" if is_img else "cut", "text", 16)
        self.apply_personalization()

    def set_series_mode(self, mode):
        self._series_mode = mode
        b = self._f_btns["series"]
        b.setToolTip(t("act_movie") if mode == "movie" else t("act_series"))
        b.set_icon_name("movie" if mode == "movie" else "tv")
        self._update_fluent_bar()

    def _open_edit_save_menu(self):
        m = QMenu(self)
        m.addAction(t("save"), lambda: self.edit_action.emit("save"))
        m.addAction(t("save_as"), lambda: self.edit_action.emit("save_as"))
        m.addAction(t("copy_image"), lambda: self.edit_action.emit("copy_image"))
        pos = self.btn_ed_save.mapToGlobal(self.btn_ed_save.rect().bottomLeft())
        m.exec(pos)

    def set_edit_mode(self, on: bool):
        """Görsel düzenleyici açıkken Fluent üst çubuğu Fotoğraflar düzenleme şeridine dönüştürür."""
        self._edit_mode = bool(on)
        if not self._edit_mode:
            self.set_markup_mode(False)
        self.apply_personalization()

    def set_markup_mode(self, on: bool):
        self._markup_mode = bool(on) and self._edit_mode
        self.btn_ed_markup.setChecked(self._markup_mode)
        self.markup_bar.setVisible(self._markup_mode)
        if self._markup_mode:
            self._sync_markup_icons()
            col, sz, st = self._mk_state.get(self._mk_tool, ["#e81123", 8, "free"])
            self.markup_changed.emit(self._mk_tool, col, sz, st)
        self._place_filename()

    def _sync_markup_icons(self):
        self.btn_mk_pen.setChecked(self._mk_tool == "pen")
        self.btn_mk_hi.setChecked(self._mk_tool == "highlighter")
        self.btn_mk_eraser.setChecked(self._mk_tool == "eraser")
        from . import icons
        from PyQt6.QtCore import QSize
        self.btn_mk_pen.setIcon(icons.icon("pen_tip", self._mk_state["pen"][0], 18))
        self.btn_mk_pen.setIconSize(QSize(18, 18))
        self.btn_mk_hi.setIcon(icons.icon("highlighter", self._mk_state["highlighter"][0], 18))
        self.btn_mk_hi.setIconSize(QSize(18, 18))

    def _select_markup_tool(self, tool: str):
        was_same = (self._mk_tool == tool)
        self._mk_tool = tool
        self._sync_markup_icons()
        if tool == "eraser":
            self.markup_changed.emit("eraser", "#000000", 16, "free")
            if was_same:
                m = QMenu(self)
                m.addAction(t("markup_clear_all"), self.markup_clear.emit)
                m.exec(self.btn_mk_eraser.mapToGlobal(self.btn_mk_eraser.rect().bottomLeft()))
            return
        col, sz, st = self._mk_state[tool]
        self.markup_changed.emit(tool, col, sz, st)
        if was_same:
            self._open_markup_popover(tool)

    def _open_markup_popover(self, tool: str):
        from .markup import MarkupPopover
        if self._mk_pop is None:
            self._mk_pop = MarkupPopover(self)
            self._mk_pop.changed.connect(self._on_markup_pop_changed)
        col, sz, st = self._mk_state[tool]
        self._mk_pop.configure(col, sz, st, tool == "highlighter")
        btn = self.btn_mk_pen if tool == "pen" else self.btn_mk_hi
        sh = self._mk_pop.sizeHint()
        pt = btn.mapToGlobal(btn.rect().bottomLeft())
        x = pt.x() + (btn.width() - sh.width()) // 2
        self._mk_pop.move(max(8, x), pt.y() + 6)
        self._mk_pop.show()

    def _on_markup_pop_changed(self, col: str, sz: int, st: str):
        if self._mk_tool in self._mk_state:
            self._mk_state[self._mk_tool] = [col, sz, st]
            self._sync_markup_icons()
            self.markup_changed.emit(self._mk_tool, col, sz, st)

    def set_edit_state(self, can_undo: bool, can_redo: bool, dirty: bool, comparing: bool, saving: bool = False):
        self.btn_ed_undo.setEnabled(can_undo and not saving)
        self.btn_ed_redo.setEnabled(can_redo and not saving)
        self.btn_ed_revert.setEnabled(dirty and not saving)
        self.btn_ed_compare.setChecked(comparing)
        self.btn_ed_compare.setEnabled(not saving)
        self.btn_ed_save.setEnabled(not saving)

    def _update_fluent_bar(self):
        from .theme import fluent_style
        from .config import prefs
        fluent = fluent_style()
        editing = fluent and self._edit_mode
        has_item = self._item_kind is not None
        self.brand.setVisible(not editing)
        self.edit_left_bar.setVisible(editing)
        self.btn_ed_save.setVisible(editing)
        if editing:
            for w in self._tb_widgets.values():
                w.hide()
            self.fluent_bar.hide()
            return
        self.wordmark.setVisible(not (fluent and has_item))
        self.fluent_bar.setVisible(fluent and has_item)
        if not (fluent and has_item):
            return
        k = self._item_kind
        stream = self._item_stream
        vis = {
            "edit": (k not in ("model", "doc")) and not stream,
            "rotate": k == "model",
            "delete": not stream,
            "print": self._item_printable,
            "folder_panel": not stream,
            "pin": self._pin_allowed,
            "series": k == "video" and self._series_mode is not None and not stream,
            "transcript": k in ("video", "audio") and bool(prefs.get("transcript_enabled", False)) and not stream,
            "download": stream,
            "more": True,
        }
        for key, on in vis.items():
            self._f_btns[key].setVisible(on)

    def _place_filename(self):
        """Fluent görünümünde dosya adını (ya da çizim modunda Kalem/Fosforlu/Silgi araçlarını) ortaya yerleştirir."""
        from .theme import fluent_style
        if fluent_style() and self._markup_mode:
            self.lbl_filename.hide()
            mw = self.markup_bar.sizeHint().width()
            mh = self.markup_bar.sizeHint().height()
            self.markup_bar.setGeometry((self.width() - mw) // 2, (self.height() - mh) // 2, mw, mh)
            self.markup_bar.show()
            self.markup_bar.raise_()
            return
        self.markup_bar.hide()
        show = fluent_style() and bool(self._item_name) and not self.search.isVisible()
        self.lbl_filename.setVisible(show)
        if not show:
            return
        left_end = 12
        for w in (self.brand, self.fluent_bar, self.edit_left_bar, self.dl_chip):
            if w.isVisible():
                left_end = max(left_end, w.geometry().right() + 10)
        for i in range(self.left_box.count()):
            w = self.left_box.itemAt(i).widget()
            if w and w.isVisible():
                left_end = max(left_end, w.geometry().right() + 10)
        right_start = self.width() - 12
        for w in (self.btn_ed_save, self.btn_min, self.btn_max, self.btn_close):
            if w.isVisible():
                right_start = min(right_start, w.geometry().left() - 10)
        for i in range(self.right_box.count()):
            w = self.right_box.itemAt(i).widget()
            if w and w.isVisible():
                right_start = min(right_start, w.geometry().left() - 10)
        avail = max(0, right_start - left_end)
        if avail < 60:
            self.lbl_filename.hide()
            return
        fm = QFontMetrics(self.lbl_filename.font())
        elided = fm.elidedText(self._item_name, Qt.TextElideMode.ElideMiddle, min(avail, 480))
        self.lbl_filename.setText(elided)
        tw = min(avail, fm.horizontalAdvance(elided) + 16)
        cx = self.width() // 2
        x = max(left_end, min(right_start - tw, cx - tw // 2))
        self.lbl_filename.setGeometry(x, 0, tw, self.height())
        self.lbl_filename.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_filename()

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
        for k, w in self._tb_widgets.items():
            if fluent:
                w.setFixedSize(36, 32)
                if hasattr(w, "_ticon"):
                    theme.icon(w, w._ticon[0], w._ticon[1], 18)
                continue
            n = 32 if mac else (36 if w is self.btn_prefs else 40)
            w.setFixedSize(n, n)
            if hasattr(w, "_ticon"):
                sz = 24 if k == "prefs" else (21 if k == "pin" else 22)
                theme.icon(w, w._ticon[0], w._ticon[1], sz)
        self.apply_personalization()

    def paintEvent(self, e):
        super().paintEvent(e)
        from .theme import mac_style, side_bg, qcolor
        side = getattr(self.window(), "right", None)
        if not mac_style() or side is None or not side.isVisible():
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
        self._place_filename()

    def set_sidebar_checked(self, on):
        self.btn_menu.setChecked(on)
        if "folder_panel" in self._f_btns:
            self._f_btns["folder_panel"].setChecked(on)

    def is_drag_area(self, widget):
        """Pencereyi sürüklemek / Windows Snap için başlık çubuğunun boş alanı mı?"""
        return widget is self or widget is None or widget is self.lbl_filename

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
        for b in (self.btn_pin, self._f_btns.get("pin")):
            if b is None:
                continue
            b.setChecked(on)
            b.set_icon_name("pin" if on else "pin_outline")
            b.setToolTip(t("unpin_tip") if on else t("pin_tip"))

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
