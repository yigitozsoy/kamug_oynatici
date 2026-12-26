"""Tercihler, medya bilgisi ve kısayollar pencereleri."""
import os
import shutil
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, QSize
from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QSpinBox, QScrollArea, QLineEdit,
                             QWidget, QFileDialog, QPlainTextEdit, QGridLayout, QMessageBox, QApplication,
                             QListWidget, QListWidgetItem, QStackedWidget, QFrame)

from . import __version__
from .config import prefs, CACHE_DIR, THUMB_DIR
from .i18n import t
from .library import human_size, fmt_time
from .theme import theme, color
from .widgets import ThemedDialog, ToggleSwitch
from . import thumbs


def _row(label, control, desc=""):
    from .theme import fluent_style
    fluent = fluent_style()
    w = QWidget()
    if fluent:
        w.setObjectName("PrefRowCard")
        w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*((16, 12, 16, 12) if fluent else (0, 6, 0, 6)))
    col = QVBoxLayout()
    col.setSpacing(2 if fluent else 1)
    lbl = QLabel(label)
    lbl.setStyleSheet("font-size: 13px; font-weight: 500;" if fluent else "font-size: 14px;")
    col.addWidget(lbl)
    if desc:
        d = QLabel(desc)
        d.setObjectName("Secondary")
        d.setWordWrap(True)
        d.setMinimumWidth(120)
        col.addWidget(d)
    lay.addLayout(col, 1)
    lay.addSpacing(16)
    if isinstance(control, (list, tuple)):
        for c in control:
            lay.addWidget(c)
    else:
        lay.addWidget(control)
    return w


def _subsection(title, desc=""):
    from .theme import fluent_style
    fluent = fluent_style()
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(2 if fluent else 0, 14 if fluent else 18, 0, 4 if fluent else 6)
    v.setSpacing(2)
    a = QLabel(title)
    a.setStyleSheet("font-size: 13px; font-weight: 600;" if fluent else "font-size: 14px; font-weight: 700;")
    v.addWidget(a)
    if desc:
        b = QLabel(desc)
        b.setObjectName("Secondary")
        b.setWordWrap(True)
        v.addWidget(b)
    return w


def _section(title):
    from .theme import fluent_style
    lbl = QLabel(title)
    lbl.setObjectName("PrefPageTitle" if fluent_style() else "SectionTitle")
    lbl.setContentsMargins(2 if fluent_style() else 0, 4 if fluent_style() else 14, 0, 10 if fluent_style() else 2)
    return lbl


LAYOUT_LABELS = {
    "titlebar": {
        "prefs": ("Seçenekler", "Preferences"), "open_file": ("Dosya aç", "Open file"),
        "open_folder": ("Klasör aç", "Open folder"), "theme": ("Karanlık/aydınlık tema", "Dark/light theme"),
        "download": ("Linkten indir (Tercihler › Dosyalar'da açıksa)", "Download from link (when enabled in Preferences › Files)"),
        "pin": ("Her zaman üstte", "Always on top"), "panel": ("Yan paneli aç/kapat", "Toggle side panel"),
        "update": ("Güncelleme (yalnızca yeni sürüm varken)", "Update (only when a new version is out)"),
    },
    "player": {
        "prev": ("Önceki", "Previous"), "play": ("Oynat / duraklat (her zaman görünür)", "Play / pause (always shown)"),
        "next": ("Sonraki", "Next"), "loop": ("Döngü", "Loop"), "volume": ("Ses", "Volume"),
        "time": ("Süre", "Time"), "autoplay": ("Otomatik oynatma anahtarı", "Autoplay switch"),
        "snapshot": ("Ekran görüntüsü", "Snapshot"), "stretch": ("16:9'a uzat", "Stretch to 16:9"),
        "cc": ("Altyazı (CC)", "Subtitles (CC)"), "settings": ("Ayarlar ⚙", "Settings ⚙"),
        "pip": ("Mini oynatıcı", "Miniplayer"), "theater": ("Sinema modu", "Theater mode"),
        "fullscreen": ("Tam ekran", "Full screen"),
        "dock": ("Çubuğu alta sabitle (raptiye)", "Dock the bar below (pin)"),
    },
    "infobar": {
        "series": ("Dizi / film (yalnızca algılanınca)", "Series / movie (only when detected)"),
        "transcript": ("Transkript (Tercihler › Transkript açıksa)", "Transcript (when enabled in Preferences)"),
        "edit": ("Kes / Düzenle", "Cut / Edit"), "print": ("Yazdır", "Print"), "snapshot": ("Ekran görüntüsü", "Snapshot"),
        "subtitle": ("Altyazı ekle", "Add subtitle"),
        "download": ("İndir (yalnızca linkten izlerken)", "Download (only while watching a link)"),
        "reveal": ("Klasörde göster", "Show in folder"),
        "info": ("Bilgi", "Info"), "delete": ("Sil", "Delete"), "more": ("Diğer ⋮", "More ⋮"),
    },
}


def _lbl(pair):
    return pair[0] if prefs.get("language", "tr") == "tr" else pair[1]


class LayoutEditor(QListWidget):
    """Onay kutulu, sürükle-bırak ile sıralanabilen düğme listesi."""

    def __init__(self, group, on_change, parent=None):
        super().__init__(parent)
        from PyQt6.QtWidgets import QAbstractItemView
        from . import layout_prefs as lp
        self.group = group
        self.on_change = on_change
        self.lp = lp
        self.setObjectName("LayoutEditor")
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._loading = True
        required = lp.GROUPS[group][2]
        for key, vis in lp.layout(group):
            if key == lp.SEP:
                it = QListWidgetItem("⠿   ——  " + t("lay_right_side") + "  ——")
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                f = it.font()
                f.setItalic(True)
                it.setFont(f)
            else:
                it = QListWidgetItem("⠿   " + _lbl(LAYOUT_LABELS[group].get(key, (key, key))))
                fl = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled
                if key not in required:
                    fl |= Qt.ItemFlag.ItemIsUserCheckable
                it.setFlags(fl)
                it.setCheckState(Qt.CheckState.Checked if vis else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.addItem(it)
        self._loading = False
        self.itemChanged.connect(self._save)
        self.model().rowsMoved.connect(lambda *a: self._save())
        self._fit_height()

    def _fit_height(self):
        # Satır yükseklikleri ancak stil uygulandıktan sonra doğru ölçülür
        rows = sum(max(self.sizeHintForRow(i), 1) for i in range(self.count()))
        self.setFixedHeight(rows + 2 * self.frameWidth() + 10)

    def showEvent(self, e):
        super().showEvent(e)
        self._fit_height()

    def _save(self, *_):
        if self._loading:
            return
        items = []
        for i in range(self.count()):
            it = self.item(i)
            key = it.data(Qt.ItemDataRole.UserRole)
            vis = True if key == self.lp.SEP else it.checkState() == Qt.CheckState.Checked
            items.append([key, vis])
        self.lp.set_layout(self.group, items)
        self.on_change()


PREFS_QSS = """
QListWidget#PrefNav { background: transparent; border: none; outline: none; font-size: 14px; }
QListWidget#PrefNav::item { padding: 9px 14px; border-radius: 10px; margin: 1px 6px; }
QListWidget#PrefNav::item:hover { background: rgba(128,128,128,0.15); }
QListWidget#PrefNav::item:selected { background: rgba(128,128,128,0.28); color: palette(text); }
QListWidget#LayoutEditor { border: 1px solid rgba(128,128,128,0.35); border-radius: 10px; padding: 3px; outline: none; }
QListWidget#LayoutEditor::item { padding: 6px 8px; border-radius: 6px; }
QListWidget#LayoutEditor::item:hover { background: rgba(128,128,128,0.15); }
QListWidget#LayoutEditor::item:selected { background: rgba(128,128,128,0.25); color: palette(text); }
"""


# Mac görünümünde kategori simgelerinin renkli kareleri (mor/eflatun yok)
TILE_COLORS = {"general": "#8e8e93", "appearance": "#0a84ff", "personal": "#30b0c7", "window": "#64748b",
               "playback": "#ff3b30", "subtitles": "#ff9f0a", "series": "#34c759", "transcript": "#e0a800",
               "files": "#1e90ff", "shortcuts": "#8e8e93", "about": "#636366"}


def _fluent_prefs_qss():
    from .theme import pal, current_name, accent
    c = pal()
    dark = current_name() == "dark"
    stroke = "rgba(255,255,255,0.06)" if dark else "rgba(0,0,0,0.06)"
    card = "#2b2b2b" if dark else "#ffffff"
    return f"""
QListWidget#PrefNav {{ background: transparent; border: none; font-size: 13px; padding: 6px 0px; }}
QListWidget#PrefNav::item {{
    padding: 8px 12px; border-radius: 6px; margin: 1px 10px; color: {c['text2']};
    border-left: 3px solid transparent;
}}
QListWidget#PrefNav::item:hover {{ background: {c['hover']}; color: {c['text']}; }}
QListWidget#PrefNav::item:selected, QListWidget#PrefNav::item:selected:!active {{
    background: {c['selected']}; color: {c['text']}; font-weight: 600;
    border-left: 3px solid {accent()};
}}
QWidget#PrefRowCard {{
    background: {card}; border: 1px solid {stroke}; border-radius: 6px;
}}
QLabel#PrefPageTitle {{ font-size: 20px; font-weight: 600; color: {c['text']}; }}
QListWidget#LayoutEditor {{
    background: {card}; border: 1px solid {stroke}; border-radius: 6px; padding: 4px; outline: none;
}}
"""


def _mac_prefs_qss():
    from .theme import side_bg, pal
    c = pal()
    return f"""
QListWidget#PrefNav {{ background: {side_bg()}; border: none; border-right: 1px solid {c['divider']};
    font-size: 13px; padding: 10px 0px; }}
QListWidget#PrefNav::item {{ padding: 3px 8px; border-radius: 6px; margin: 1px 10px; color: {c['text']}; }}
QListWidget#PrefNav::item:selected, QListWidget#PrefNav::item:selected:!active {{
    background: {c['selected']}; color: {c['text']}; }}
"""


_ENGINES = None     # Künye'deki motor sürümleri (bir kez hesaplanır)


def _engine_versions():
    """[(ad, sürüm)] — iş parçacığında çalışır."""
    import platform
    from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR
    engines = []
    try:
        from . import vlc_engine
        vlc = vlc_engine._load()
        if vlc is not None:
            engines.append(("VLC / libVLC", vlc.libvlc_get_version().decode(errors="ignore")))
    except Exception:
        pass
    try:
        import imageio_ffmpeg
        engines.append(("FFmpeg", imageio_ffmpeg.get_ffmpeg_version()))
    except Exception:
        pass
    engines.append(("Qt / PyQt6", f"{QT_VERSION_STR} / {PYQT_VERSION_STR}"))
    engines.append(("Python", platform.python_version()))
    for mod, label in (("PIL", "Pillow"), ("pillow_heif", "pillow-heif (HEIC/AVIF)"),
                       ("imagecodecs", "imagecodecs (JPEG XL)"), ("numpy", "NumPy")):
        try:
            m = __import__(mod)
            engines.append((label, getattr(m, "__version__", "")))
        except Exception:
            pass
    return engines


class PreferencesDialog(ThemedDialog):
    # 6 sade kategori (eski sayfa anahtarları da uyumlu yönlendirilir)
    PAGES = ["general", "appearance", "playback", "transcript", "files", "about"]
    PAGE_ALIAS = {"personal": "appearance", "window": "general", "subtitles": "playback",
                  "series": "playback", "shortcuts": "files"}
    ICONS = {"general": "settings", "appearance": "palette", "playback": "play",
             "transcript": "notes", "files": "folder", "about": "info"}

    def __init__(self, win, page=None):
        super().__init__(win, t("preferences"))
        self.win = win
        self.resize(900, 660)
        from .theme import mac_style, fluent_style
        mac = mac_style()
        fluent = fluent_style()
        self.setStyleSheet(PREFS_QSS + (_fluent_prefs_qss() if fluent else _mac_prefs_qss() if mac else ""))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(*((6, 8, 6, 0) if fluent else ((0, 0, 0, 0) if mac else (8, 10, 0, 0))))
        body.setSpacing(4 if fluent else 6)
        outer.addLayout(body, 1)
        self.nav = QListWidget()
        self.nav.setObjectName("PrefNav")
        self.nav.setFixedWidth(220)
        self.nav.setIconSize(QSize(18, 18) if fluent else (QSize(22, 22) if mac else QSize(20, 20)))
        self.stack = QStackedWidget()
        body.addWidget(self.nav)
        rcol = QVBoxLayout()           # Mac/Fluent: Kapat düğmesi sağ sütunda
        rcol.setSpacing(0)
        rcol.addWidget(self.stack, 1)
        body.addLayout(rcol, 1)
        builders = {"general": self._page_general_full, "appearance": self._page_appearance_full,
                    "playback": self._page_playback_full, "transcript": self._page_transcript,
                    "files": self._page_files_full, "about": self._page_about}
        from . import icons
        from .theme import color
        for key in self.PAGES:
            ic = icons.tile_icon(self.ICONS[key], TILE_COLORS[key], 22) if mac else \
                icons.icon(self.ICONS[key], color("text"), 18 if fluent else 20)
            it = QListWidgetItem(ic, "  " + t("cat_" + key))
            self.nav.addItem(it)
            self.stack.addWidget(QWidget())     # sayfa ilk açılışında kurulur (pencere hızlı açılsın)
        from . import transcript as _tr
        thumbs.run_async(_tr.has_nvidia)        # Transkript sayfası nvidia-smi'yi beklemesin (sonuç saklanır)
        self._builders = [builders[k] for k in self.PAGES]
        self._built = set()
        self.nav.currentRowChanged.connect(self._show_page)
        target_page = self.PAGE_ALIAS.get(page, page)
        self.nav.setCurrentRow(self.PAGES.index(target_page) if target_page in self.PAGES else 0)

        btns = QHBoxLayout()
        btns.setContentsMargins(20, 8, 22, 14)
        btns.addStretch(1)
        ok = QPushButton(t("close"))
        ok.setObjectName("Pill" if fluent else "Primary")
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        (rcol if (mac or fluent) else outer).addLayout(btns)

    def _show_page(self, i):
        if 0 <= i < len(self._builders) and i not in self._built:
            self._built.add(i)
            old = self.stack.widget(i)
            self.stack.insertWidget(i, self._scroll_page(self._builders[i]))
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.setCurrentIndex(i)

    def _size_label(self, holder_row, path_fn):
        """Satırın açıklama etiketine klasör boyutunu arka planda yazar (büyük klasörde pencere donmasın)."""
        lbl = next((x for x in holder_row.findChildren(QLabel) if x.objectName() == "Secondary"), None)
        if lbl is None:
            return

        def done(txt):
            try:
                lbl.setText(txt)
            except RuntimeError:        # pencere kapandı
                pass
        thumbs.run_async(path_fn, on_done=done)
        return lbl

    # ---------------------------------------------------------------- yardımcılar
    def _scroll_page(self, builder):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        from .theme import fluent_style
        fluent = fluent_style()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(*((18, 6, 22, 20) if fluent else (22, 4, 26, 20)))
        lay.setSpacing(5 if fluent else 0)
        builder(lay)
        lay.addStretch(1)
        return scroll

    def _toggle(self, key, on_change=None, default=False):
        from . import layout_prefs as lp
        cur = lp.get(key) if key in lp.BEHAVIOR_DEFAULTS else prefs.get(key, default)
        sw = ToggleSwitch(bool(cur))

        def ch(v):
            prefs.set(key, v)
            if on_change:
                on_change(v)
        sw.toggled.connect(ch)
        return sw

    def _combo(self, key, options, on_change=None):
        from . import layout_prefs as lp
        cur = lp.get(key) if key in lp.BEHAVIOR_DEFAULTS else prefs.get(key)
        cmb = QComboBox()
        for label, value in options:
            cmb.addItem(label, value)
        idx = next((i for i, (_, v) in enumerate(options) if v == cur), 0)
        cmb.setCurrentIndex(idx)

        def ch(i):
            prefs.set(key, cmb.itemData(i))
            if on_change:
                on_change()
        cmb.currentIndexChanged.connect(ch)
        return cmb

    def _personal_changed(self, *_):
        self.win.apply_personalization()

    # ---------------------------------------------------------------- birleştirilmiş sade sayfalar
    def _page_general_full(self, lay):
        self._page_general(lay)
        self._page_window(lay)

    def _page_appearance_full(self, lay):
        self._page_appearance(lay)
        self._page_personal(lay)

    def _page_playback_full(self, lay):
        self._page_playback(lay)
        self._page_subtitles(lay)
        self._page_series(lay)

    def _page_files_full(self, lay):
        self._page_files(lay)
        self._page_shortcuts(lay)

    # ---------------------------------------------------------------- sayfalar
    def _page_general(self, lay):
        lay.addWidget(_section(t("cat_general")))
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("Türkçe", "tr")
        self.cmb_lang.addItem("English", "en")
        self.cmb_lang.setCurrentIndex(0 if prefs.get("language") == "tr" else 1)
        self.cmb_lang.currentIndexChanged.connect(self._lang)
        lay.addWidget(_row(t("language"), self.cmb_lang, t("language_restart")))
        lay.addWidget(_row(t("single_instance"), self._toggle("single_instance", default=True),
                           t("single_instance_desc")))
        lay.addWidget(_row(t("background_ready"), self._toggle("background_ready", self._background_changed),
                           t("background_ready_desc")))
        lay.addWidget(_row(t("up_check"), self._toggle("update_check", default=True), t("up_check_desc")))

    def _check_update(self):
        from . import updater
        if not updater.enabled():
            self.lbl_update.setText(t("up_source"))
            self.lbl_update.show()
            return
        ch = self.win.updater
        self.lbl_update.setText(t("up_checking"))
        self.lbl_update.show()

        def found(info):
            self.lbl_update.setText(t("up_ready", v=info["version"]))
            self.btn_upd_go.show()          # başlık çubuğu düğmesi pencerenin kendi found bağlantısıyla açılır

        def latest(v):
            self.lbl_update.setText(t("up_latest", v=v))

        def failed(err):
            self.lbl_update.setText(t("up_check_failed", err=err))
        # yalnızca bu denetimin sonucu bu pencereye yazılsın
        conns = []

        def once(fn):
            def h(*a):
                for sig, c in conns:
                    try:
                        sig.disconnect(c)
                    except TypeError:
                        pass
                try:
                    fn(*a)
                except RuntimeError:            # Tercihler bu arada kapandıysa
                    pass
            return h
        for sig, fn in ((ch.found, found), (ch.latest, latest), (ch.failed, failed)):
            h = once(fn)
            sig.connect(h)
            conns.append((sig, h))
        ch.check(manual=True)

    def _background_changed(self, on):
        from . import background
        background.set_autostart(on)
        self.win.tray.update()

    def _page_appearance(self, lay):
        lay.addWidget(_section(t("cat_appearance")))
        from .theme import VARIANTS, variant_label, current_variant
        self.cmb_theme = QComboBox()
        for fam, head in (("dark", t("dark_mode")), ("light", t("light_mode"))):
            for v, data in VARIANTS.items():
                if data[2] == fam:
                    self.cmb_theme.addItem(f"{head} — {variant_label(v)}", v)
        keys = [self.cmb_theme.itemData(i) for i in range(self.cmb_theme.count())]
        self.cmb_theme.setCurrentIndex(keys.index(current_variant()))
        self.cmb_theme.currentIndexChanged.connect(self._theme)
        lay.addWidget(_row(t("theme"), self.cmb_theme, t("theme_variants_desc")))
        lay.addWidget(_row(t("accent_color"), self._accent_swatches(), t("accent_desc")))
        self.cmb_style = QComboBox()
        for k in ("fluent", "youtube", "mac"):
            self.cmb_style.addItem(t("ui_style_" + k), k)
        self.cmb_style.setCurrentIndex(max(0, self.cmb_style.findData(prefs.get("ui_style", "fluent"))))
        self.cmb_style.currentIndexChanged.connect(self._ui_style)
        lay.addWidget(_row(t("ui_style"), self.cmb_style, t("ui_style_desc")))
        mac_now = prefs.get("ui_style", "fluent") == "mac"
        self.cmb_wb = QComboBox()
        for k in ("windows", "mac"):
            self.cmb_wb.addItem(t("wb_" + k), k)
        self.cmb_wb.setCurrentIndex(1 if prefs.get("window_buttons", "windows") == "mac" else 0)
        self.cmb_wb.currentIndexChanged.connect(
            lambda i: (prefs.set("window_buttons", self.cmb_wb.itemData(i)), self.win.titlebar.apply_style()))
        self.cmb_wb.setEnabled(mac_now)
        lay.addWidget(_row(t("p_window_buttons"), self.cmb_wb, t("p_window_buttons_desc")))
        lay.addWidget(_row(t("p_status_bar"), self._toggle("status_bar", lambda _v: self.win._apply_layout(), True),
                           t("p_status_bar_desc")))

    def _page_personal(self, lay):
        lay.addWidget(_section(t("cat_personal")))
        intro = QLabel(t("personal_intro"))
        intro.setObjectName("Secondary")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        rb = QPushButton(t("personal_reset"))
        rb.setObjectName("Pill")
        rb.setFixedHeight(32)
        rb.clicked.connect(self._reset_personal)
        lay.addWidget(_row(t("personal_reset_label"), rb, t("personal_reset_desc")))

        for group, title_key, desc_key in (("titlebar", "lay_titlebar", "lay_titlebar_desc"),
                                           ("player", "lay_player", "lay_player_desc"),
                                           ("infobar", "lay_infobar", "lay_infobar_desc")):
            lay.addWidget(_subsection(t(title_key), t(desc_key)))
            lay.addWidget(LayoutEditor(group, self._personal_changed))
        lay.addWidget(_row(t("p_infobar_labels"),
                           self._toggle("infobar_labels", lambda v: self.win.info._apply_labels()),
                           t("p_infobar_labels_desc")))

        lay.addWidget(_subsection(t("lay_panels"), ""))
        pc = self._personal_changed
        lay.addWidget(_row(t("p_sidebar_side"), self._combo("sidebar_side", [(t("right"), "right"), (t("left"), "left")], pc)))
        lay.addWidget(_row(t("p_sidebar_autoshow"), self._toggle("sidebar_autoshow"), t("p_sidebar_autoshow_desc")))
        lay.addWidget(_row(t("p_thumb_size"), self._combo("thumb_size", [(t("small"), "small"), (t("normal"), "normal"),
                                                                          (t("large"), "large")], pc)))
        lay.addWidget(_row(t("p_sidebar_meta"), self._toggle("sidebar_meta", lambda v: pc())))
        lay.addWidget(_row(t("p_show_infobar"), self._toggle("show_infobar", lambda v: pc()), t("p_show_infobar_desc")))
        lay.addWidget(_row(t("show_search"), self._toggle("show_search", lambda v: self.win.titlebar.set_search_visible(v)),
                           t("show_search_desc")))
        lay.addWidget(_row(t("p_show_recent"), self._toggle("show_recent", lambda v: pc())))
        lay.addWidget(_row(t("p_show_docs"),
                           self._toggle("show_docs", lambda _v: (self.win.lib.refresh(), self.win._refresh_sidebar())),
                           t("p_show_docs_desc")))

        lay.addWidget(_subsection(t("lay_player_behavior"), ""))
        lay.addWidget(_row(t("p_autohide"), self._combo("autohide_ms", [("1,5 sn", 1500), ("2,5 sn", 2600), ("4 sn", 4000),
                                                                         ("6 sn", 6000), (t("never"), 0)], pc)))
        lay.addWidget(_row(t("p_bar_opacity"), self._combo("bar_opacity", [(t("bar_clear"), 0), (t("bar_half"), 50),
                                                                           (t("bar_dark"), 92)], pc),
                           t("p_bar_opacity_desc")))
        lay.addWidget(_row(t("p_seek_preview"), self._toggle("seek_preview"), t("p_seek_preview_desc")))
        lay.addWidget(_row(t("p_mini_progress"), self._toggle("mini_progress", lambda v: pc()), t("p_mini_progress_desc")))
        lay.addWidget(_row(t("p_edge_arrows"), self._toggle("edge_arrows", lambda v: self.win._update_edge_arrows()),
                           t("p_edge_arrows_desc")))
        lay.addWidget(_row(t("p_time_display"), self._combo("time_display", [(t("elapsed"), "elapsed"),
                                                                              (t("remaining"), "remaining")], pc)))
        lay.addWidget(_row(t("p_flash"), self._toggle("flash_anim"), t("p_flash_desc")))
        lay.addWidget(_row(t("p_title_fs"), self._toggle("show_title_fullscreen", lambda v: pc())))

        lay.addWidget(_subsection(t("lay_model"), ""))
        v3 = self.win.viewer3d
        lay.addWidget(_row(t("p_model_grid"), self._toggle("model_grid", lambda v: v3 is not None and v3.set_grid(v)),
                           t("p_model_grid_desc")))
        lay.addWidget(_row(t("p_model_autorotate"), self._toggle("model_autorotate"), t("p_model_autorotate_desc")))
        lay.addWidget(_row(t("p_model_dims"), self._toggle("model_dims", lambda v: v3 is not None and v3.set_dims(v)),
                           t("p_model_dims_desc")))
        lay.addWidget(_row(t("p_model_thumb_count"),
                           self._combo("model_thumb_count", [("10", 10), ("20", 20), ("50", 50), ("100", 100),
                                                             (t("unlimited"), 0)]),
                           t("p_model_thumb_count_desc")))
        lay.addWidget(_row(t("p_model_thumb_mb"),
                           self._combo("model_thumb_mb", [("5 MB", 5), ("10 MB", 10), ("20 MB", 20), ("50 MB", 50),
                                                          ("100 MB", 100), (t("unlimited"), 0)]),
                           t("p_model_thumb_mb_desc")))

        lay.addWidget(_subsection(t("lay_mouse_keys"), ""))
        lay.addWidget(_row(t("p_click"), self._combo("click_action", [(t("play_pause"), "play"), (t("nothing"), "none")])))
        lay.addWidget(_row(t("p_dblclick"), self._toggle("dblclick_fullscreen")))
        lay.addWidget(_row(t("p_right_speed"), self._toggle("right_speed"), t("p_right_speed_desc")))
        lay.addWidget(_row(t("p_hold_rate"), self._combo("hold_rate", [(f"{r:g}x", r) for r in (1.5, 2.0, 2.5, 3.0, 4.0)])))
        lay.addWidget(_row(t("p_hold_area"), self._combo("hold_area", [(t("hold_anywhere"), "anywhere"),
                                                                        (t("hold_right"), "right")])))
        lay.addWidget(_row(t("p_wheel"), self._combo("wheel_action", [(t("volume"), "volume"), (t("seek"), "seek"),
                                                                       (t("nothing"), "none")])))
        lay.addWidget(_row(t("p_seek_step"), self._combo("seek_step", [("5 sn", 5), ("10 sn", 10), ("15 sn", 15),
                                                                        ("30 sn", 30)])))
        lay.addWidget(_row(t("p_confirm_delete"), self._toggle("confirm_delete")))
        lay.addWidget(_row(t("p_osd"), self._toggle("osd_messages"), t("p_osd_desc")))

    def _page_window(self, lay):
        win = self.win
        lay.addWidget(_section(t("cat_window")))
        sw = ToggleSwitch(win._pinned)
        sw.toggled.connect(lambda v: win.set_pinned(v))
        self.sw_pinned = sw
        lay.addWidget(_row(t("pin_tip"), sw, t("pin_desc")))
        sw = ToggleSwitch(bool(prefs.get("pin_enabled", True)))
        sw.toggled.connect(self._pin_feature)
        lay.addWidget(_row(t("pin_feature"), sw, t("pin_feature_desc")))
        sw = ToggleSwitch(bool(prefs.get("pip_enabled", True)))
        sw.toggled.connect(self._pip_feature)
        lay.addWidget(_row(t("pip_feature"), sw, t("pip_feature_desc")))
        b = QPushButton(t("pip_open_now"))
        b.setObjectName("Pill")
        b.setFixedHeight(32)
        b.clicked.connect(lambda: (self.accept(), QTimer.singleShot(100, win.toggle_pip)))
        b.setEnabled(win.current is not None)
        lay.addWidget(_row(t("pip_mode"), b, t("pip_desc")))

    def _page_playback(self, lay):
        win = self.win
        lay.addWidget(_section(t("cat_playback")))
        lay.addWidget(_row(t("autoplay"), self._toggle("autoplay", lambda v: win.overlay.set_autoplay(v), True),
                           t("autoplay_desc")))
        lay.addWidget(_row(t("resume"), self._toggle("resume", default=True), t("resume_desc")))
        sw = ToggleSwitch(bool(prefs.get("hw_decode", True)))
        sw.toggled.connect(self._hw)
        lay.addWidget(_row(t("hw_decode"), sw, t("hw_decode_desc")))
        sp = QSpinBox()
        sp.setRange(1, 60)
        sp.setSuffix(" sn" if prefs.get("language") == "tr" else " s")
        sp.setValue(int(prefs.get("slideshow_seconds", 4)))
        sp.valueChanged.connect(lambda v: prefs.set("slideshow_seconds", v))
        lay.addWidget(_row(t("slideshow_interval"), sp))
        # Görsel araçları (viewer_tools.py)
        lay.addWidget(_section(t("p_img_tools")))
        lay.addWidget(_row(t("histogram"), self._toggle("img_histogram", lambda v: self._hist(v)),
                           t("p_histogram_desc")))
        lay.addWidget(_row(t("p_cull_next"), self._toggle("cull_auto_next", default=True), t("p_cull_next_desc")))
        lay.addWidget(_row(t("p_cull_trash"), self._toggle("cull_reject_trash", default=True),
                           t("p_cull_trash_desc")))
        lay.addWidget(_row(t("p_loupe_zoom"), self._combo("loupe_zoom", [("2x", 2), ("3x", 3), ("4x", 4), ("6x", 6)]),
                           t("p_loupe_zoom_desc")))
        from .visual_search import ENGINES
        lay.addWidget(_row(t("p_vs_engine"), self._combo("vs_engine", [(v[0], k) for k, v in ENGINES.items()]),
                           t("p_vs_engine_desc")))

    def _hist(self, v):
        w = self.win
        w.hist_hud.setVisible(v and w.current is not None and w.current.is_image)
        if v:
            w._vt_place()
            w.hist_hud.set_image(w.viewer.image())
            w.hist_hud.raise_()

    def _page_subtitles(self, lay):
        lay.addWidget(_section(t("cat_subtitles")))
        from .player_menu import ENCODINGS, _enc_label
        self.cmb_enc = QComboBox()
        for enc, _ in ENCODINGS:
            self.cmb_enc.addItem(_enc_label(enc), enc)
        cur = prefs.get("sub_encoding", "auto")
        keys = [e for e, _ in ENCODINGS]
        self.cmb_enc.setCurrentIndex(keys.index(cur) if cur in keys else 0)
        self.cmb_enc.currentIndexChanged.connect(self._enc)
        lay.addWidget(_row(t("sub_encoding"), self.cmb_enc, t("sub_encoding_note")))
        lay.addWidget(_row(t("sub_style"), QLabel(""), t("sub_style_where")))

    def _page_series(self, lay):
        from . import series as ser
        lay.addWidget(_section(t("cat_series")))
        lay.addWidget(_row(t("p_series_suggest"), self._toggle("series_suggest", default=True),
                           t("p_series_suggest_desc")))
        lay.addWidget(_row(t("p_series_subs"), self._toggle("series_subs", default=True), t("p_series_subs_desc")))
        lay.addWidget(_row(t("p_intro_auto"), self._toggle("intro_auto", default=True), t("p_intro_auto_desc")))
        demo = ser.Parsed("episode", "Attack on Titan", 3, 13)
        opts = [(ser.episode_name("Attack on Titan", demo, k), k) for k in ser.NAME_FORMATS]
        lay.addWidget(_row(t("p_name_format"), self._combo("series_name_format", opts)))

    def _page_transcript(self, lay):
        from . import transcript as tr
        from . import yazit_export as dx
        lay.addWidget(_section(t("cat_transcript")))
        lay.addWidget(_row(t("p_tr_enabled"), self._toggle("transcript_enabled", self._personal_changed),
                           t("p_tr_enabled_desc")))
        lay.addWidget(_row(t("p_tr_model"), self._combo("tr_model", [(t("tr_model_" + k), k) for k in tr.MODELS]),
                           t("p_tr_model_desc")))
        lay.addWidget(_row(t("p_tr_lang"), self._combo("tr_lang", [(t("tr_lang_" + k), k) for k in tr.LANGS])))
        if tr.has_nvidia():
            desc = t("p_tr_gpu_desc", mb=tr.GPU_SIZE_MB)
            if tr.gpu_installed():
                desc += " " + t("p_tr_gpu_ready")
            lay.addWidget(_row(t("p_tr_gpu"), self._toggle("tr_gpu"), desc))
        else:
            lbl = QLabel(t("p_tr_gpu_none"))
            lbl.setObjectName("Secondary")
            lbl.setWordWrap(True)
            lay.addWidget(lbl)

        from . import vlm_ocr
        lay.addWidget(_row(t("p_ocr_engine"), self._combo("ocr_engine", [(t("ocr_fast"), "windows"),
                                                                          (t("ocr_vlm"), "vlm")]),
                           t("p_ocr_engine_desc", mb=vlm_ocr.TOTAL_MB)))

        def size_of(path):
            total = 0
            for root, _, files in os.walk(path):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
            return human_size(total) or "0 B"

        def clear(path, row):
            shutil.rmtree(path, ignore_errors=True)
            self._size_label(row, lambda: size_of(path))
        for label, path in ((t("p_tr_storage"), tr.STORE_DIR), (t("p_tr_models"), tr.MODEL_DIR),
                            (t("p_ocr_models"), vlm_ocr.TOOL_DIR)):
            if path == vlm_ocr.TOOL_DIR and not os.path.isdir(path):
                continue
            b = QPushButton(t("clear_cache"))
            b.setObjectName("Pill")
            b.setFixedHeight(32)
            w = _row(label, b, "…")
            self._size_label(w, lambda p=path: size_of(p))
            b.clicked.connect(lambda _=False, p=path, r=w: clear(p, r))
            lay.addWidget(w)
        exe = dx.find_yazit()
        lbl = QLabel(t("p_tr_yazit_found", p=os.path.join(dx.notes_root(), "kamug")) if exe
                     else t("p_tr_yazit_missing"))
        lbl.setObjectName("Secondary")
        lbl.setWordWrap(True)
        lay.addWidget(_subsection(t("p_tr_yazit"), ""))
        lay.addWidget(lbl)

    def _page_files(self, lay):
        lay.addWidget(_section(t("cat_files")))
        from .widgets import ElidedLabel
        self.lbl_snap = ElidedLabel(prefs.get("snapshot_dir") or os.path.join(os.path.expanduser("~"), "Pictures", "kamug"))
        self.lbl_snap.setObjectName("Secondary")
        b = QPushButton(t("change"))
        b.setObjectName("Pill")
        b.setFixedHeight(32)
        b.clicked.connect(self._snapdir)
        lay.addWidget(_row(t("snapshot_dir"), b))
        lay.addWidget(self.lbl_snap)
        b1 = QPushButton(t("add"))
        b1.setObjectName("Pill")
        b1.setFixedHeight(32)
        b1.clicked.connect(lambda: self._shell(True))
        b2 = QPushButton(t("remove"))
        b2.setObjectName("Pill")
        b2.setFixedHeight(32)
        b2.clicked.connect(lambda: self._shell(False))
        lay.addWidget(_row(t("context_menu"), [b1, b2], t("context_menu_desc")))
        # Windows'un ayarı (kayıt defteri), kamug tercihi değil: anahtar o anki durumu gösterir
        from . import shell
        sw = ToggleSwitch(shell.media_trusted())
        sw.toggled.connect(self._trust_media)
        lay.addWidget(_row(t("trust_media"), sw, t("trust_media_desc")))
        b = QPushButton(t("clear_cache"))
        b.setObjectName("Pill")
        b.setFixedHeight(32)
        b.clicked.connect(self._clear_cache)
        w = _row(t("thumb_cache"), b, "…")
        self._size_label(w, self._cache_size)
        lay.addWidget(w)

        from . import birefnet
        lay.addWidget(_subsection(t("bg_remove"), ""))
        lay.addWidget(_row(t("p_bg_model"), self._combo("bg_ai_model", [(t("bg_model_best"), "best"),
                                                                         (t("bg_model_fast"), "fast")]),
                           t("p_bg_model_desc", a=birefnet.MODELS["best"][1], b=birefnet.MODELS["fast"][1])))
        lay.addWidget(_row(t("p_bg_gpu"), self._toggle("bg_ai_gpu", default=True), t("p_bg_gpu_desc")))

        from . import ytdl
        lay.addWidget(_subsection(t("yt_title"), ""))
        lay.addWidget(_row(t("p_yt_enabled"), self._toggle("yt_enabled", self._personal_changed), t("p_yt_enabled_desc")))
        lay.addWidget(_row(t("yt_quality"), self._combo("yt_quality", [(t("yt_q_" + q), q) for q in ytdl.QUALITIES])))
        lay.addWidget(_row(t("p_yt_link_action"), self._combo("yt_link_action", [(t("yt_action_ask"), "ask"),
                                                                                 (t("yt_watch"), "stream")]),
                           t("p_yt_link_action_desc")))
        lay.addWidget(_row(t("yt_stream_quality"), self._combo("yt_stream_quality",
                                                               [(t("yt_q_" + q), q) for q in ytdl.STREAM_QUALITIES])))
        self.lbl_yt = ElidedLabel(ytdl.default_folder())
        self.lbl_yt.setObjectName("Secondary")
        b = QPushButton(t("change"))
        b.setObjectName("Pill")
        b.setFixedHeight(32)
        b.clicked.connect(self._ytdir)
        lay.addWidget(_row(t("yt_folder"), b))
        lay.addWidget(self.lbl_yt)

    def _ytdir(self):
        from . import ytdl
        d = QFileDialog.getExistingDirectory(self, t("yt_folder"), ytdl.default_folder())
        if d:
            prefs.set("yt_folder", d)
            self.lbl_yt.setText(d)

    def _page_shortcuts(self, lay):
        lay.addWidget(_section(t("cat_shortcuts")))
        from .shortcuts import SHORTCUTS, keys_text
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setVerticalSpacing(8)
        grid.setHorizontalSpacing(18)
        for r, (keys, desc) in enumerate(SHORTCUTS):
            k = QLabel(keys_text(keys))
            k.setStyleSheet("font-family: 'Cascadia Mono', Consolas, monospace; font-weight: 600;")
            d = QLabel(t(desc))
            d.setWordWrap(True)
            grid.addWidget(k, r, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(d, r, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(box)

    def _page_about(self, lay):
        lay.addWidget(_section(t("about")))
        lay.addWidget(self._about_box())

    def _reset_personal(self):
        from . import layout_prefs as lp
        r = QMessageBox.question(self, t("personal_reset"), t("personal_reset_confirm"))
        if r != QMessageBox.StandardButton.Yes:
            return
        lp.reset_all()
        self.win.titlebar.set_search_visible(False)
        self.win.apply_personalization()
        win = self.win
        self.done(0)
        QTimer.singleShot(0, lambda: PreferencesDialog(win, "personal").exec())

    def _accent_swatches(self):
        """Renk kutusu (tıklayınca palet) + #RRGGBB kodu + varsayılana dön."""
        from PyQt6.QtGui import QRegularExpressionValidator
        from PyQt6.QtCore import QRegularExpression
        from .theme import accent
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        self.btn_color = QPushButton()
        self.btn_color.setFixedSize(40, 28)
        self.btn_color.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_color.setToolTip(t("pick_color"))
        self.btn_color.clicked.connect(self._pick_color)
        self.ed_color = QLineEdit()
        self.ed_color.setFixedWidth(86)
        self.ed_color.setPlaceholderText("#RRGGBB")
        self.ed_color.setValidator(QRegularExpressionValidator(QRegularExpression(r"#?[0-9A-Fa-f]{0,6}")))
        self.ed_color.editingFinished.connect(self._color_from_text)
        from .widgets import IconButton
        reset = IconButton("undo", t("default"), 30, 18)
        reset.clicked.connect(lambda: self._apply_accent("gray"))
        h.addWidget(self.btn_color)
        h.addWidget(self.ed_color)
        h.addWidget(reset)
        self._show_accent(accent())
        return box

    def _show_accent(self, col):
        self.btn_color.setStyleSheet(f"QPushButton {{ background: {col}; border: 1px solid rgba(128,128,128,0.6);"
                                     f" border-radius: 6px; }}")
        self.ed_color.setText(col.upper())

    def _pick_color(self):
        from PyQt6.QtWidgets import QColorDialog
        from PyQt6.QtGui import QColor
        from .theme import accent
        c = QColorDialog.getColor(QColor(accent()), self, t("pick_color"))
        if c.isValid():
            self._apply_accent(c.name())

    def _color_from_text(self):
        txt = self.ed_color.text().strip()
        if not txt.startswith("#"):
            txt = "#" + txt
        if len(txt) == 4:  # #abc -> #aabbcc
            txt = "#" + "".join(ch * 2 for ch in txt[1:])
        if len(txt) == 7:
            self._apply_accent(txt.lower())
        else:
            from .theme import accent
            self._show_accent(accent())

    def _apply_accent(self, value):
        from .theme import accent
        prefs.set("accent", value)
        theme.apply()
        self._show_accent(accent())
        self.win.overlay.seekbar.update()
        self.win.sidebar.view.viewport().update()
        for sw in self.findChildren(ToggleSwitch):
            sw.update()

    def _about_box(self):
        from . import __author__
        rows = [(t("about_app"), f"kamug {__version__}"),
                (t("about_author"), __author__),
                (t("about_license"), "GNU GPL v3.0"),
                (t("about_desc_k"), t("about_line"))]
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(0, 6, 0, 0)
        g.setHorizontalSpacing(18)
        g.setVerticalSpacing(5)
        r = 0
        for k, v in rows:
            a = QLabel(k)
            a.setObjectName("Secondary")
            b = QLabel(v)
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(a, r, 0, Qt.AlignmentFlag.AlignTop)
            if k == t("about_app"):              # sürüm: yanında güncelleme denetimi
                g.addWidget(self._version_box(b), r, 1)
            else:
                g.addWidget(b, r, 1)
            r += 1
        head = QLabel(t("about_engines"))
        head.setStyleSheet("font-weight: 700; margin-top: 8px;")
        g.addWidget(head, r, 0, 1, 2)
        r += 1
        # Sürümler (ffmpeg'i çalıştırmak, libVLC'yi yüklemek yavaş) arka planda bir kez hesaplanır
        eng = QWidget()
        eg = QGridLayout(eng)
        eg.setContentsMargins(0, 0, 0, 0)
        eg.setHorizontalSpacing(18)
        eg.setVerticalSpacing(5)
        g.addWidget(eng, r, 0, 1, 2)
        r += 1

        def fill(engines):
            global _ENGINES
            _ENGINES = engines
            try:
                for n, (k, v) in enumerate(engines):
                    a = QLabel(k)
                    a.setObjectName("Secondary")
                    b = QLabel(str(v))
                    b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    eg.addWidget(a, n, 0)
                    eg.addWidget(b, n, 1)
                eg.setColumnStretch(1, 1)
            except RuntimeError:        # pencere kapandı
                pass
        if _ENGINES is not None:
            fill(_ENGINES)
        else:
            thumbs.run_async(_engine_versions, on_done=fill)
        note = QLabel(t("about_licenses_note"))
        note.setObjectName("Secondary")
        note.setWordWrap(True)
        g.addWidget(note, r, 0, 1, 2)
        g.setColumnStretch(1, 1)
        return box

    def _trust_media(self, on):
        from . import shell
        try:
            shell.set_media_trusted(on)
        except OSError:
            pass

    def _version_box(self, lbl_version):
        """Künye'deki sürüm satırı: sürüm · Güncellemeleri denetle · (yeni sürüm varsa) Güncelle, altında durum."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        h = QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        h.addWidget(lbl_version)
        b = QPushButton(t("up_check_now"))
        b.setObjectName("Pill")
        b.setFixedHeight(28)
        b.clicked.connect(self._check_update)
        h.addWidget(b)
        self.btn_upd_go = QPushButton(t("up_install"))
        self.btn_upd_go.setObjectName("Primary")
        self.btn_upd_go.setFixedHeight(28)
        self.btn_upd_go.clicked.connect(self.win.show_update)
        h.addWidget(self.btn_upd_go)
        h.addStretch(1)
        v.addLayout(h)
        self.lbl_update = QLabel("")
        self.lbl_update.setObjectName("Secondary")
        self.lbl_update.setWordWrap(True)
        v.addWidget(self.lbl_update)
        info = getattr(getattr(self.win, "updater", None), "info", None)
        if info:                                # açılıştaki denetim zaten bulduysa
            self.lbl_update.setText(t("up_ready", v=info["version"]))
        else:
            self.btn_upd_go.hide()
            self.lbl_update.hide()
        return w

    def _refresh_dialog_style(self):
        from .theme import mac_style, fluent_style, color
        from . import icons
        mac, fluent = mac_style(), fluent_style()
        self.setStyleSheet(PREFS_QSS + (_fluent_prefs_qss() if fluent else _mac_prefs_qss() if mac else ""))
        for idx, key in enumerate(self.PAGES):
            it = self.nav.item(idx)
            if it:
                ic = icons.tile_icon(self.ICONS[key], TILE_COLORS[key], 22) if mac else \
                    icons.icon(self.ICONS[key], color("text"), 18 if fluent else 20)
                it.setIcon(ic)

    def _theme(self, i):
        theme.apply(self.cmb_theme.itemData(i))
        self._refresh_dialog_style()
        if self.win.current:
            self.win.info.set_details(self.win.current)

    def _ui_style(self, i):
        prefs.set("ui_style", self.cmb_style.itemData(i))
        self.cmb_wb.setEnabled(self.cmb_style.itemData(i) == "mac")
        theme.apply()
        self._refresh_dialog_style()
        self.win._apply_layout()

    def _lang(self, i):
        prefs.set("language", self.cmb_lang.itemData(i))
        r = QMessageBox.question(self, t("language"), t("restart_now"))
        if r == QMessageBox.StandardButton.Yes:
            from .app import restart
            restart(self.win)

    def _pin_feature(self, v):
        prefs.set("pin_enabled", v)
        self.win.apply_feature_toggles()
        if not v:
            self.sw_pinned.setChecked(False, emit=False)

    def _pip_feature(self, v):
        prefs.set("pip_enabled", v)
        self.win.apply_feature_toggles()

    def _hw(self, v):
        prefs.set("hw_decode", v)
        self.win._schedule_rebuild()

    def _enc(self, i):
        prefs.set("sub_encoding", self.cmb_enc.itemData(i))
        self.win._schedule_rebuild()

    def _snapdir(self):
        d = QFileDialog.getExistingDirectory(self, t("snapshot_dir"), self.lbl_snap.full_text())
        if d:
            prefs.set("snapshot_dir", d)
            self.lbl_snap.setText(d)

    def _shell(self, add):
        from . import shell
        try:
            if add:
                shell.register()
                QMessageBox.information(self, t("context_menu"), t("context_menu_added"))
            else:
                shell.unregister()
                QMessageBox.information(self, t("context_menu"), t("context_menu_removed"))
        except Exception as e:
            QMessageBox.warning(self, t("context_menu"), str(e))

    def _cache_size(self):
        total = 0
        for root, _, files in os.walk(CACHE_DIR):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return human_size(total) or "0 B"

    def _clear_cache(self):
        shutil.rmtree(THUMB_DIR, ignore_errors=True)
        os.makedirs(THUMB_DIR, exist_ok=True)
        QMessageBox.information(self, t("thumb_cache"), t("cache_cleared"))


class MediaInfoDialog(ThemedDialog):
    def __init__(self, item, parent=None):
        super().__init__(parent, t("act_info"))
        self.setMinimumWidth(440)
        self.setMaximumWidth(540)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)

        # Başlık satırı: dosya adı + biçim rozeti
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title = QLabel(item.name)
        title.setObjectName("VideoTitle")
        title.setWordWrap(True)
        hdr.addWidget(title, 1)
        ext_txt = item.ext.strip(".").upper()
        if ext_txt:
            badge = QLabel(ext_txt)
            badge.setStyleSheet(
                f"background: {color('surface_hover')}; color: {color('text')}; "
                "border-radius: 5px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
            hdr.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(hdr)

        # Temel bilgiler kartı
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background: {color('surface')}; border: 1px solid {color('border')}; border-radius: 8px; }}"
        )
        grid = QGridLayout(card)
        grid.setContentsMargins(14, 10, 14, 10)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        try:
            st = os.stat(item.path)
            created = datetime.fromtimestamp(st.st_ctime).strftime("%d.%m.%Y %H:%M")
            modified = datetime.fromtimestamp(st.st_mtime).strftime("%d.%m.%Y %H:%M")
            size = f"{human_size(st.st_size)} ({st.st_size:,} B)".replace(",", ".")
        except OSError:
            created = modified = size = "-"
        rows = [(t("path"), item.path), (t("type"), f"{t(item.kind)} · {ext_txt}" if ext_txt else t(item.kind)),
                (t("size"), size), (t("created"), created), (t("modified"), modified)]
        if item.width:
            rows.append((t("resolution"), f"{item.width} × {item.height}"))
        if item.duration and item.duration > 0 and not item.is_image:
            rows.append((t("duration"), fmt_time(item.duration)))
        self._summary_lines = [f"{k}: {v}" for k, v in rows]
        for r, (k, v) in enumerate(rows):
            a = QLabel(k)
            a.setObjectName("Secondary")
            a.setStyleSheet("border: none; background: transparent;")
            b = QLabel(v)
            b.setStyleSheet("border: none; background: transparent;")
            b.setWordWrap(True)
            b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(a, r, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(b, r, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(card)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlainText(t("loading"))
        self.text.setFixedHeight(76)
        self.text.setStyleSheet(
            f"QPlainTextEdit {{ background: {color('surface')}; color: {color('text')}; "
            f"border: 1px solid {color('border')}; border-radius: 8px; padding: 8px 10px; "
            "font-family: Consolas, monospace; font-size: 12px; }}"
        )
        lay.addWidget(self.text)

        btns = QHBoxLayout()
        cp = QPushButton(t("copy"))
        cp.setObjectName("Pill")
        cp.clicked.connect(self._copy_all)
        btns.addWidget(cp)
        btns.addStretch(1)
        ok = QPushButton(t("close"))
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.resize(470, self.sizeHint().height())

        if item.is_image:
            thumbs.run_async(self._image_info, item.path, on_done=self._set)
        elif item.is_model:
            cached = getattr(parent, "_model_cache", {}).get(item.path)
            thumbs.run_async(self._model_info, item.path, cached, on_done=self._set, on_fail=self._set)
        elif item.is_doc:
            self.text.hide()
            self.adjustSize()
        else:
            thumbs.run_async(thumbs.probe, item.path, on_done=self._set_probe)

    def _copy_all(self):
        extra = self.text.toPlainText().strip() if self.text.isVisible() else ""
        full = "\n".join(self._summary_lines) + (f"\n\n{extra}" if extra else "")
        QApplication.clipboard().setText(full)

    def _fit_text(self, content: str):
        content = (content or "").strip()
        if not content:
            self.text.hide()
            self.adjustSize()
            return
        self.text.setPlainText(content)
        self.text.show()
        lines = max(2, content.count("\n") + 1)
        self.text.setFixedHeight(max(64, min(200, lines * 19 + 22)))
        self.adjustSize()

    @staticmethod
    def _model_info(path, model=None):
        from .model_io import load_model, model_info_text
        return model_info_text(model if model is not None else load_model(path), t)

    @staticmethod
    def _image_info(path):
        from PIL import Image
        from PIL.ExifTags import TAGS
        lines = []
        try:
            from . import image_io
            image_io._ensure_heif()
            with Image.open(path) as im:
                lines.append(f"{t('format')}: {im.format}  {t('m_mode')}: {im.mode}  "
                             f"{t('size')}: {im.size[0]}×{im.size[1]}")
                if getattr(im, "n_frames", 1) > 1:
                    lines.append(f"{t('m_frames')}: {im.n_frames}")
                for k, v in (im.info or {}).items():
                    if k in ("exif", "icc_profile", "xmp") or isinstance(v, (bytes, bytearray)):
                        continue
                    lines.append(f"{k}: {v}")
                exif = im.getexif()
                if exif:
                    lines.append("")
                    lines.append("EXIF")
                    for tag, val in exif.items():
                        name = TAGS.get(tag, tag)
                        if isinstance(val, bytes):
                            continue
                        lines.append(f"  {name}: {val}")
        except Exception as e:
            lines.append(str(e))
        return "\n".join(lines)

    def _set(self, text):
        self._fit_text(text)

    def _set_probe(self, text):
        out = []
        for ln in text.splitlines():
            if ln.startswith("At least one output") or ln.startswith("Input #0"):
                continue
            out.append(ln)
        self._fit_text("\n".join(out).strip())


class ShortcutsDialog(ThemedDialog):
    def __init__(self, parent=None):
        super().__init__(parent, t("shortcuts"))
        self.resize(560, 700)
        from .shortcuts import SHORTCUTS, keys_text
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        grid = QGridLayout(body)
        grid.setContentsMargins(18, 14, 18, 14)
        grid.setVerticalSpacing(8)
        grid.setHorizontalSpacing(18)
        for r, (keys, desc) in enumerate(SHORTCUTS):
            k = QLabel(keys_text(keys))
            k.setStyleSheet("font-family: 'Cascadia Mono', Consolas, monospace; font-weight: 600;")
            d = QLabel(t(desc))
            d.setWordWrap(True)
            grid.addWidget(k, r, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(d, r, 1)
        grid.setColumnStretch(1, 1)
        ok = QPushButton(t("close"))
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(ok)
        outer.addLayout(h)



class ConvertDialog(ThemedDialog):
    """Görseli düzenlemeden başka biçime dönüştürür (orijinal korunur)."""

    def __init__(self, item, parent=None, on_done=None):
        super().__init__(parent, t("convert_title"))
        from . import image_io
        self.item = item
        self.on_done = on_done
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        title = QLabel(item.name)
        title.setStyleSheet("font-size: 15px; font-weight: 700;")
        title.setWordWrap(True)
        lay.addWidget(title)
        self.cmb = QComboBox()
        src = item.ext
        for label, ext, lossy in image_io.OUTPUT_FORMATS:
            if ext == src or (ext == ".jpg" and src in (".jpeg", ".jpe", ".jfif")):
                continue
            self.cmb.addItem(label, (ext, lossy))
        self.cmb.currentIndexChanged.connect(self._fmt)
        lay.addWidget(_row(t("format"), self.cmb))
        self.cmb_q = QComboBox()
        for q in (100, 95, 92, 85, 75, 60):
            self.cmb_q.addItem(t("quality_n", n=q), q)
        self.cmb_q.setCurrentIndex(2)
        lay.addWidget(_row(t("quality"), self.cmb_q))
        self.lbl = QLabel("")
        self.lbl.setObjectName("Secondary")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        btns = QHBoxLayout()
        btns.addStretch(1)
        c = QPushButton(t("cancel"))
        c.setObjectName("Flat")
        c.clicked.connect(self.reject)
        self.ok = QPushButton(t("convert"))
        self.ok.setObjectName("Primary")
        self.ok.clicked.connect(self._go)
        btns.addWidget(c)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self._fmt()

    def _target(self):
        ext, _ = self.cmb.currentData()
        return os.path.splitext(self.item.path)[0] + ext

    def _fmt(self, *_):
        ext, lossy = self.cmb.currentData()
        self.cmb_q.setEnabled(lossy)
        self.lbl.setText(t("convert_note", name=os.path.basename(self._target())))

    def _go(self):
        from . import image_io
        target = self._target()
        if os.path.exists(target):
            r = QMessageBox.question(self, t("convert_title"), t("file_exists_overwrite"))
            if r != QMessageBox.StandardButton.Yes:
                return
        self.ok.setEnabled(False)
        self.ok.setText(t("loading"))
        q = self.cmb_q.currentData()
        src = self.item.path

        def work():
            img = image_io.open_pil(src)
            if getattr(img, "n_frames", 1) > 1:
                img.seek(0)
            tmp = target + ".kamug-tmp" + os.path.splitext(target)[1]
            image_io.save_pil(img, tmp, quality=q)
            os.replace(tmp, target)
            return target

        def done(p):
            if self.on_done:
                self.on_done(p)
            self.accept()

        def fail(msg):
            self.ok.setEnabled(True)
            self.ok.setText(t("convert"))
            QMessageBox.warning(self, t("convert_title"), t("save_failed") + "\n" + msg)
        thumbs.run_async(work, on_done=done, on_fail=fail)
