"""Bulut dosyaları penceresi: Google Drive, Mega, Dropbox… paylaşım linkinin içi dosya listesi olarak açılır.
Tıklayınca seçilir, "Seçilenleri indir" ile iner (klasörler içleriyle birlikte). Çift tıklama klasöre girer, videoyu /
müziği indirmeden oynatır, görseli kamug'da gösterir. Pencere kapansa da indirme arka planda sürer.

Site işleri cloud.py'de; hepsi iş parçacığında çalışır, sonuçlar _sig sinyaliyle gelir."""
import os
import queue
import re
import threading
import time

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from . import cloud, icons, ytdl
from .config import DATA_DIR, prefs
from .formats import KIND_AUDIO, KIND_IMAGE, KIND_MODEL, KIND_VIDEO, kind_of
from .i18n import t
from .profile_dialog import ThumbLoader, _ToolMixin, stream_direct
from .theme import color
from .widgets import ElidedLabel, ThemedDialog
from .ytdl_dialog import _mb, _pct

CACHE_DIR = os.path.join(DATA_DIR, "cloud_cache")       # çift tıklanıp açılan görseller (2 gün sonra silinir)
PARALLEL = 2
ICON = QSize(56, 36)
KIND_ICONS = {KIND_VIDEO: "movie", KIND_AUDIO: "music", KIND_IMAGE: "image", KIND_MODEL: "view_in_ar"}
C_NAME, C_SIZE, C_DATE, C_STATE = range(4)


def _natural(name):
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", name.lower()) if p]


def _size(n):
    return _mb(n) if n >= 1024 * 1024 else f"{max(1, round(n / 1024))} KB" if n else "0 KB"


def _check_png():
    """Dolu tik kutusunun işareti: stil sayfası resim dosyası ister (bir kez çizilir)."""
    c = color("button_fg")
    path = os.path.join(DATA_DIR, "ui", f"check_{c.strip('#')}.png")
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            icons.icon("check", c, 32).pixmap(32, 32).save(path)
        except OSError:
            return ""
    return path.replace("\\", "/")


def _prune_cache():
    try:
        for e in os.scandir(CACHE_DIR):
            if e.is_file() and time.time() - e.stat().st_mtime > 2 * 86400:
                os.remove(e.path)
    except OSError:
        pass


class CloudDialog(_ToolMixin, ThemedDialog):
    """Bir paylaşım linkinin dosyaları: gez, seç, indir, aç."""
    _tool_progress = pyqtSignal(int, int)
    _tool_done = pyqtSignal(str)
    _sig = pyqtSignal(str, object, object)          # olay, sıra jetonu, veri

    def __init__(self, win, url):
        super().__init__(None, t("cl_title"))
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.win = win
        self.url = url
        self.site = cloud.site_of(url)
        self.src = None                 # cloud.Site (ilk listelemede kurulur)
        self.password = ""
        self.trail = []                 # girilen klasörler
        self.title = ""
        self.items = []
        self.token = None               # en son istenen liste; geç gelen eskiler atılır
        self.loading = False
        self.opening = None             # açılmak üzere inen dosya {"cancel", "stats"}
        self.sort = (C_NAME, False)
        self.batch = None               # süren indirme
        self._closing = False
        self._click = (None, None)
        self._dbl = 0.0
        self._init_tools()
        self._sig.connect(self._event, Qt.ConnectionType.QueuedConnection)
        self.thumbs = ThumbLoader(self)
        self.thumbs.changed.connect(lambda: self._thumb_timer.start())
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(60)
        self._thumb_timer.timeout.connect(self._load_thumbs)
        self._tick = QTimer(self)
        self._tick.setInterval(250)
        self._tick.timeout.connect(self._progress)
        threading.Thread(target=_prune_cache, daemon=True).start()
        self.resize(940, 660)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        # ---- başlık
        top = QHBoxLayout()
        lbl = QLabel(cloud.SITE_NAMES[self.site])
        lbl.setObjectName("Secondary")
        top.addWidget(lbl)
        self.lbl_name = ElidedLabel("")
        self.lbl_name.setStyleSheet("font-size: 20px; font-weight: 600;")
        top.addWidget(self.lbl_name, 1)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("Secondary")
        top.addWidget(self.lbl_meta)
        b = QPushButton(t("pf_open_web"))
        b.setObjectName("Pill")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.url)))
        top.addWidget(b)
        lay.addLayout(top)
        self.btn_back = QPushButton("")
        self.btn_back.setObjectName("Chip")
        self.btn_back.clicked.connect(self.go_up)
        self.btn_back.hide()
        lay.addWidget(self.btn_back, 0, Qt.AlignmentFlag.AlignLeft)
        # ---- parola (yalnızca site isteyince)
        self.ed_pass = QLineEdit()
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pass.setPlaceholderText(t("cl_password"))
        self.ed_pass.setMinimumHeight(36)
        self.ed_pass.returnPressed.connect(self._try_password)
        self.ed_pass.hide()
        lay.addWidget(self.ed_pass)
        # ---- dosyalar
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels([t("cl_col_name"), t("cl_col_size"), t("cl_col_date"), ""])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setIconSize(ICON)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setFrameShape(QTreeWidget.Shape.NoFrame)
        self.tree.setStyleSheet("QTreeWidget { background: transparent; border: none; }"
                                "QTreeWidget::item { height: 46px; border: none; }"
                                f"QTreeWidget::indicator {{ width: 16px; height: 16px; border-radius: 4px; "
                                f"border: 1px solid {color('text3')}; background: transparent; }}"
                                f"QTreeWidget::indicator:checked {{ background: {color('button_bg')}; "
                                f"border-color: {color('button_bg')}; image: url({_check_png()}); }}"
                                "QHeaderView::section { background: transparent; border: none; padding: 6px 8px; "
                                f"color: {color('text2')}; }}")
        for c in (C_SIZE, C_DATE):
            self.tree.headerItem().setTextAlignment(c, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h = self.tree.header()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(C_NAME, QHeaderView.ResizeMode.Stretch)
        for c, w in ((C_SIZE, 96), (C_DATE, 104), (C_STATE, 110)):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
            self.tree.setColumnWidth(c, w)
        h.setSectionsClickable(True)
        h.sectionClicked.connect(self._sort_by)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemDoubleClicked.connect(self._double)
        self.tree.verticalScrollBar().valueChanged.connect(lambda _v: self._thumb_timer.start())
        lay.addWidget(self.tree, 1)
        # ---- durum + alt çubuk
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Secondary")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.setRange(0, 1000)
        self.bar.hide()
        lay.addWidget(self.bar)
        bot = QHBoxLayout()

        def pill(text, fn, name="Pill"):
            x = QPushButton(text)
            x.setObjectName(name)
            x.clicked.connect(lambda _c=False: fn())
            return x
        self.btn_all = pill(t("yt_select_all"), lambda: self._check_all(True))
        self.btn_none = pill(t("yt_select_none"), lambda: self._check_all(False))
        bot.addWidget(self.btn_all)
        bot.addWidget(self.btn_none)
        bot.addSpacing(8)
        self.lbl_folder = ElidedLabel(self._folder())
        self.lbl_folder.setObjectName("Secondary")
        bot.addWidget(self.lbl_folder, 1)
        self.btn_folder = pill(t("change"), self._pick_folder)
        bot.addWidget(self.btn_folder)
        self.btn_open_folder = pill(t("pf_open_folder"), self._open_folder)
        self.btn_open_folder.hide()
        bot.addWidget(self.btn_open_folder)
        self.btn_cancel = pill(t("cancel"), self.cancel)
        self.btn_cancel.hide()
        bot.addWidget(self.btn_cancel)
        self.btn_go = pill("", self._go, "Primary")
        bot.addWidget(self.btn_go)
        lay.addLayout(bot)
        QApplication.instance().aboutToQuit.connect(self._shutdown)
        self._sync()
        QTimer.singleShot(0, self.reload)

    # ------------------------------------------------------------------ yardımcılar
    def set_status(self, text):
        self.lbl_status.setText(text)

    def _emit(self, kind, token, data=None):
        """İş parçacığından: pencere silinmişse sessizce geç."""
        if self._closing:
            return
        try:
            self._sig.emit(kind, token, data)
        except RuntimeError:
            pass

    def _folder(self):
        return prefs.get("pf_folder") or ytdl.default_folder()

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, t("yt_folder"), self._folder())
        if d:
            prefs.set("pf_folder", d)
            self.lbl_folder.setText(self._folder())

    def _open_folder(self):
        if os.path.isdir(self._folder()):
            os.startfile(self._folder())

    def selected(self):
        return [it for it in self.items if it.get("checked")]

    def _error(self, e):
        code, detail = cloud.error_code(e)
        text = t("cl_err_" + code, site=cloud.SITE_NAMES[self.site])
        return text + (f"  ({detail})" if detail and code in ("site", "net", "disk") else "")

    def _sync(self):
        sel = self.selected()
        busy = self.batch is not None
        size = sum(it["size"] or 0 for it in sel)
        exact = sel and all(it["size"] is not None for it in sel)
        self.btn_go.setText(t("pf_download_n", n=len(sel)) + (f" · {_size(size)}" if exact else ""))
        self.btn_go.setEnabled(bool(sel) and not busy)
        self.btn_cancel.setVisible(busy or self.opening is not None)
        for w in (self.btn_all, self.btn_none):
            w.setEnabled(bool(self.items) and not busy)
        self.btn_folder.setEnabled(not busy)
        self.btn_back.setVisible(bool(self.trail))
        self.btn_back.setEnabled(not busy)

    # ------------------------------------------------------------------ listeleme
    def reload(self):
        if self.site == "gofile":
            self.ensure_tool("gallery", self._list)
        else:
            self._list()

    def _list(self):
        token = self.token = object()
        self.loading = True
        self.items = []
        self.tree.clear()
        self.lbl_meta.setText("")
        self.lbl_name.setText(self.trail[-1]["name"] if self.trail else self.title)
        if self.trail:
            up = self.trail[-2]["name"] if len(self.trail) > 1 else self.title
            self.btn_back.setText("‹ " + (up or cloud.SITE_NAMES[self.site]))
        self.set_status(t("pf_loading"))
        self._sync()
        folder = self.trail[-1] if self.trail else None

        def work():
            try:
                if self.src is None:
                    self.src = cloud.open_link(self.url, self.password)
                self._emit("list", token, self.src.list(folder))
            except Exception as e:
                self._emit("list_err", token, e)
        threading.Thread(target=work, daemon=True).start()

    def _try_password(self):
        self.password = self.ed_pass.text()
        self.src = None
        self.reload()

    def go_up(self):
        if self.trail and self.batch is None:
            self.trail.pop()
            self.reload()

    def _event(self, kind, token, data):
        if self._closing:
            return
        if kind in ("list", "list_err"):
            if token is not self.token:
                return
            self.loading = False
            if kind == "list":
                self._listed(*data)
            else:
                self._list_failed(data)
        elif kind == "ready":                       # çift tıklanan dosya açılmaya hazır
            if token is self.opening:
                self.opening = None
                self._tick_state()
                self._opened(*data)
        elif kind == "open_err":
            if token is self.opening:
                self.opening = None
                self._tick_state()
                self.set_status(t("yt_cancelled") if isinstance(data, cloud.Cancelled) else self._error(data))
        elif kind == "batch" and token is self.batch:
            self._batch_done()
        self._sync()

    def _list_failed(self, e):
        self.set_status(self._error(e))
        need = cloud.error_code(e)[0] == "password" and self.site in cloud.PASSWORD_SITES
        self.ed_pass.setVisible(need)
        if need:
            self.ed_pass.setFocus()
            self.ed_pass.selectAll()

    def _listed(self, title, items):
        self.ed_pass.hide()
        if not self.trail:
            self.title = title or cloud.SITE_NAMES[self.site]
            from .link_dialog import add_recent
            add_recent(self.url, (self.site, self.title))
        self.lbl_name.setText(self.trail[-1]["name"] if self.trail else self.title)
        self.items = items
        if len(items) == 1 and not items[0]["dir"]:
            items[0]["checked"] = True              # tek dosya linki: seçili gelsin
        dirs = sum(1 for it in items if it["dir"])
        files = len(items) - dirs
        size = sum(it["size"] or 0 for it in items)
        parts = [t("cl_n_dirs", n=dirs)] if dirs else []
        parts += [t("cl_n_files", n=files)] if files else []
        parts += [_size(size)] if size else []
        self.lbl_meta.setText(" · ".join(parts))
        self.set_status(t("cl_hint") if items else t("cl_empty"))
        self._fill()

    def _sort_by(self, col):
        if col == C_STATE:
            return
        self.sort = (col, not self.sort[1] if self.sort[0] == col else False)
        self._fill()

    def _fill(self):
        """Klasörler hep üstte; ada göre doğal sıra (2, 10'dan önce)."""
        col, desc = self.sort
        key = {C_NAME: lambda i: _natural(i["name"]), C_SIZE: lambda i: i["size"] or 0,
               C_DATE: lambda i: i["date"]}[col]
        self.items.sort(key=lambda i: _natural(i["name"]))
        self.items.sort(key=key, reverse=desc)
        self.items.sort(key=lambda i: not i["dir"])
        self.tree.clear()
        rows = []
        for it in self.items:
            d = it["date"]
            row = QTreeWidgetItem([it["name"], "" if it["size"] is None else _size(it["size"]),
                                   f"{d[8:10]}.{d[5:7]}.{d[:4]}" if len(d) == 10 else "", ""])
            row.setFlags(Qt.ItemFlag.ItemIsEnabled)         # tik kutusunu satıra tıklama çevirir
            row.setToolTip(C_NAME, it["name"])
            for c in (C_SIZE, C_DATE, C_STATE):
                row.setTextAlignment(c, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            rows.append(row)
            it["row"] = row
            it["thumb_ok"] = False
            self._paint_row(it)
            row.setIcon(C_NAME, self._icon(it))
        self.tree.addTopLevelItems(rows)
        self._thumb_timer.start()

    def _paint_row(self, it):
        row = it["row"]
        row.setCheckState(C_NAME, Qt.CheckState.Checked if it.get("checked") else Qt.CheckState.Unchecked)
        row.setText(C_STATE, it.get("state") or "")

    # ------------------------------------------------------------------ küçük resimler
    def _icon(self, it, pm=None):
        dpr = self.devicePixelRatioF()
        out = QPixmap(ICON * dpr)
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(0, 0, ICON.width(), ICON.height())
        if pm is not None:
            path = QPainterPath()
            path.addRoundedRect(r, 5, 5)
            p.setClipPath(path)
            s = pm.size().scaled(ICON, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            p.drawPixmap(QRectF((r.width() - s.width()) / 2, (r.height() - s.height()) / 2, s.width(), s.height()),
                         pm, QRectF(pm.rect()))
        else:
            name = "folder" if it["dir"] else KIND_ICONS.get(kind_of(it["name"]), "draft")
            g = icons.pixmap(name, color("text2"), 26)
            p.drawPixmap(int(r.width() / 2 - 13), int(r.height() / 2 - 13), g)
        p.end()
        return QIcon(out)

    def _load_thumbs(self):
        """Yalnızca görünen satırların küçük resmi istenir."""
        view = self.tree.viewport().rect()
        for it in self.items:
            if it["thumb_ok"] or not it["thumb"] or it["dir"]:
                continue
            r = self.tree.visualItemRect(it["row"])
            if r.bottom() < view.top() - 200:
                continue
            if r.top() > view.bottom() + 200:
                break
            pm = self.thumbs.get(ThumbLoader.key(self.site, it), it["thumb"])
            if pm is not None:
                it["thumb_ok"] = True
                if not pm.isNull():
                    it["row"].setIcon(C_NAME, self._icon(it, pm))

    # ------------------------------------------------------------------ seçim
    def _item_of(self, row):
        return next((it for it in self.items if it["row"] is row), None)

    def _clicked(self, row, _col):
        it = self._item_of(row)
        if it is None or self.batch is not None or time.monotonic() - self._dbl < 0.4:
            return
        self._click = (it, bool(it.get("checked")))
        it["checked"] = not it.get("checked")
        self._paint_row(it)
        self._sync()

    def _check_all(self, on):
        if self.batch is not None:
            return
        for it in self.items:
            it["checked"] = on
            self._paint_row(it)
        self._sync()

    def _double(self, row, _col):
        it = self._item_of(row)
        if it is None:
            return
        self._dbl = time.monotonic()
        if self._click[0] is it and self.batch is None:         # ilk tıklamanın çevirdiği tik geri gelsin
            it["checked"] = self._click[1]
            self._paint_row(it)
            self._sync()
        self.open_item(it)

    # ------------------------------------------------------------------ açma
    def open_item(self, it):
        """Klasör: içine gir. Video / ses: indirmeden oynat. Görsel / 3D: önbelleğe indirip aç."""
        if it["dir"]:
            if self.batch is not None:
                self.set_status(t("cl_busy"))
                return
            self.trail.append(it)
            self.reload()
            return
        kind = kind_of(it["name"])
        if kind is None:
            self.set_status(t("cl_not_media"))
            return
        if self.opening is not None:
            self.opening["cancel"].set()
        job = self.opening = {"cancel": threading.Event(), "got": 0, "total": it["size"]}
        stream = kind in (KIND_VIDEO, KIND_AUDIO) and self.src.streams
        # indirmeden oynatmaya izin vermeyen siteler (Mega şifreli, Gofile oturumlu): indir, sonra aç
        folder = CACHE_DIR if kind in (KIND_IMAGE, KIND_MODEL) else self._folder()
        self.set_status(t("cl_opening") if stream or folder == CACHE_DIR else t("cl_download_open"))
        src = self.src

        def progress(got, total):
            job["got"], job["total"] = got, total

        def work():
            try:
                if stream:
                    data = (it, kind, None, src.direct(it))
                else:
                    data = (it, kind, cloud.download(src, it, folder, progress, job["cancel"].is_set), None)
                self._emit("ready", job, data)
            except (Exception, cloud.Cancelled) as e:
                self._emit("open_err", job, e)
        job["thread"] = threading.Thread(target=work, daemon=True)
        job["thread"].start()
        self._tick.start()
        self._sync()

    def _opened(self, it, kind, path, direct):
        self.set_status(t("cl_hint"))
        if path is None:
            stream_direct(self.win, direct[0], it["name"], self.site, audio=kind == KIND_AUDIO, page=self.url,
                          headers=direct[1])
            return
        self.win.open_paths([path])
        self.win.raise_()
        self.win.activateWindow()

    # ------------------------------------------------------------------ indirme
    def _go(self):
        sel = self.selected()
        if not sel or self.batch is not None:
            return
        base = self._folder()
        # klasörün içinden seçilenler o klasörün adıyla, tek dosyalık link doğrudan
        name = self.trail[-1]["name"] if self.trail else self.title
        single = len(self.items) == 1 and not self.trail and not sel[0]["dir"]
        if not single:
            base = os.path.join(base, cloud.file_name(name))
        b = self.batch = {"cancel": threading.Event(), "items": sel, "folder": base, "listed": False, "t": time.time(),
                          "jobs": [], "errors": [], "threads": []}
        for it in sel:
            it["state"] = t("cl_waiting")
            self._paint_row(it)
        src, q = self.src, queue.Queue()

        def feed():
            """Seçilen klasörleri gezip dosyaları kuyruğa koyar (ilk dosyalar bu sürerken inmeye başlar)."""
            try:
                for it in sel:
                    try:
                        for f, sub in cloud.walk(src, it, "", b["cancel"].is_set):
                            job = {"item": f, "top": it, "folder": os.path.join(base, sub), "got": 0,
                                   "total": f["size"], "state": "wait"}
                            b["jobs"].append(job)
                            q.put(job)
                    except cloud.Cancelled:
                        return
                    except Exception as e:
                        b["errors"].append((it, it["name"], e))
            finally:
                b["listed"] = True
                for _i in range(PARALLEL):
                    q.put(None)

        def run():
            while True:
                job = q.get()
                if job is None:
                    return
                if b["cancel"].is_set():
                    continue
                job["state"] = "run"

                def progress(got, total, job=job):
                    job["got"], job["total"] = got, total
                try:
                    cloud.download(src, job["item"], job["folder"], progress, b["cancel"].is_set)
                    job["got"] = job["total"] = job["total"] or job["got"]
                    job["state"] = "done"
                except cloud.Cancelled:
                    job["state"] = "cancel"
                except Exception as e:
                    job["state"] = "fail"
                    b["errors"].append((job["top"], job["item"]["name"], e))

        def main():
            ts = [threading.Thread(target=f, daemon=True) for f in [feed] + [run] * PARALLEL]
            for x in ts:
                x.start()
            for x in ts:
                x.join()
            self._emit("batch", b)
        b["thread"] = threading.Thread(target=main, daemon=True)
        b["thread"].start()
        self.btn_open_folder.hide()
        self._tick.start()
        self._sync()
        self._progress()

    def _tick_state(self):
        if self.batch is None and self.opening is None:
            self._tick.stop()
            self.bar.hide()

    def _progress(self):
        b = self.batch
        if b is None:
            o = self.opening
            if o and o["got"]:
                self.bar.show()
                self.bar.setValue(int(1000 * o["got"] / o["total"]) if o["total"] else 0)
            return
        jobs = list(b["jobs"])
        got = sum(j["got"] for j in jobs)
        total = sum(j["total"] or 0 for j in jobs)
        done = sum(1 for j in jobs if j["state"] == "done")
        speed = got / max(0.5, time.time() - b["t"])
        self.bar.show()
        self.bar.setValue(int(1000 * got / total) if total else 0)
        text = t("cl_progress", done=done, n=len(jobs)) + f" · {_size(got)}"
        text += f" / {_size(total)}" if total and b["listed"] and all(j["total"] for j in jobs) else ""
        self.set_status(text + f" · {_size(speed)}/s")
        for it in b["items"]:
            it["state"] = self._row_state(it, [j for j in jobs if j["top"] is it], b)
            self._paint_row(it)

    def _row_state(self, it, mine, b):
        if any(e[0] is it for e in b["errors"]):
            return t("cl_failed")
        if mine and b["listed"] and all(j["state"] == "done" for j in mine):
            return t("cl_done")
        if not any(j["state"] in ("run", "done") for j in mine):
            return t("cl_waiting")
        if it["dir"]:
            return f"{sum(1 for j in mine if j['state'] == 'done')} / {len(mine)}"
        j = mine[0]
        return _pct(j["got"] / j["total"]) if j["total"] else _size(j["got"])

    def _batch_done(self):
        b = self.batch
        self._progress()
        self.batch = None
        self._tick_state()
        cancelled = b["cancel"].is_set()
        done = sum(1 for j in b["jobs"] if j["state"] == "done")
        for it in b["items"]:
            ok = it["state"] == t("cl_done")
            if cancelled and not ok:
                it["state"] = ""
            it["checked"] = not ok
            self._paint_row(it)
        text = t("yt_cancelled") if cancelled else t("pf_saved", n=done, folder=b["folder"]) if done else ""
        if b["errors"] and not cancelled:
            _top, name, e = b["errors"][0]
            text += ("\n" if text else "") + t("cl_n_failed", n=len(b["errors"]), name=name) + " " + self._error(e)
        self.set_status(text)
        self.btn_open_folder.setVisible(done > 0)
        if not self.isVisible():                    # pencere kapatılmıştı: bitince haber ver
            if hasattr(self.win, "osd") and not cancelled:
                self.win.osd(t("cl_osd_done", n=done) if done else t("cl_osd_failed"))
            if not b["errors"]:
                self.close()

    def cancel(self):
        for j in (self.batch, self.opening):
            if j is not None:
                j["cancel"].set()

    # ------------------------------------------------------------------ kapanış
    def _shutdown(self):
        """Uygulama kapanırken: yarım dosya kalmasın."""
        jobs = [j for j in (self.batch, self.opening) if j is not None]
        self.cancel()
        self._closing = True
        for j in jobs:
            j["thread"].join(3)

    def closeEvent(self, e):
        if self.batch is not None and not self._closing:
            e.ignore()                              # indirme arka planda sürer; aynı link yeniden açılınca görünür
            self.hide()
            if hasattr(self.win, "osd"):
                self.win.osd(t("yt_bg_running"))
            return
        self.cancel()
        self._closing = True
        self._tick.stop()
        self.thumbs.close()
        super().closeEvent(e)

    def reject(self):
        self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_A and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._check_all(True)
        elif e.key() == Qt.Key.Key_Backspace:
            self.go_up()
        else:
            super().keyPressEvent(e)
