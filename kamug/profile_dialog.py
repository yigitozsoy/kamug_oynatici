"""Profil / kanal penceresi: YouTube kanalı, TikTok ve Instagram profili (Pinterest panosu, subreddit de) küçük
resim ızgarası olarak listelenir. Tıklayınca seçilir, "Seçilenleri indir" ile video / yalnızca ses / fotoğraflar
iner. Çift tıklama önizler: video kamug'da indirmeden oynar, fotoğraf gönderisi (TikTok collage) ayrı pencerede
fotoğraflar + müzik olarak açılır, oradan istenen parça indirilir.

Giriş gereken siteler (Instagram) tarayıcının çerezleriyle çalışır; uygulama içi tarayıcı yok."""
import hashlib
import json
import os
import subprocess
import threading

from PyQt6.QtCore import QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QListView,
                             QListWidget, QListWidgetItem, QMenu, QProgressBar, QPushButton, QStyle,
                             QStyledItemDelegate, QVBoxLayout, QWidget)

from . import icons, social, ytdl
from .config import DATA_DIR, prefs
from .i18n import t
from .theme import color, qcolor
from .widgets import ElidedLabel, ThemedDialog
from .ytdl_dialog import _Job, _mb, _process

WEB_THUMB_DIR = os.path.join(DATA_DIR, "web_thumbs")
PARALLEL = 2                     # aynı anda inen gönderi (siteler hızlı isteklere kızıyor)
MODES = ["media", "audio", "all"]
TILE_W = 184


def _dur(sec):
    if not sec:
        return ""
    sec = int(sec)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _date(d):
    """YYYYMMDD → 12.03.2025"""
    d = str(d or "")
    return f"{d[6:8]}.{d[4:6]}.{d[0:4]}" if len(d) == 8 and d.isdigit() else ""


def _kill_tree(p):
    """yt-dlp / gallery-dl tek dosyalık exe: asıl iş alt süreçte. Yalnızca üsttekini kapatmak alttakini çalışır
    (ve siteye istek atar) bırakır."""
    pid = int(p.processId() or 0)
    if pid:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True, timeout=3,
                           creationflags=0x08000000)
        except (OSError, subprocess.SubprocessError):
            pass
    p.kill()


def _lang():
    return prefs.get("language", "tr")


# ---------------------------------------------------------------------- küçük resimler (internet)
class _ThumbSignals(QObject):
    done = pyqtSignal(str, QImage)


class _Fetch(QRunnable):
    def __init__(self, loader, key, url, referer):
        super().__init__()
        self.loader, self.key, self.url, self.referer = loader, key, url, referer
        self.setAutoDelete(True)

    def run(self):
        if self.loader.closed:
            return
        path = os.path.join(WEB_THUMB_DIR, self.key + ".jpg")
        img = QImage()
        if os.path.exists(path):
            img.load(path)
        if img.isNull() and self.url:
            try:
                img.loadFromData(social.fetch_bytes(self.url, self.referer))
            except Exception:
                img = QImage()
            if not img.isNull():
                if img.width() > 480:
                    img = img.scaledToWidth(480, Qt.TransformationMode.SmoothTransformation)
                try:
                    os.makedirs(WEB_THUMB_DIR, exist_ok=True)
                    img.save(path, "JPG", 85)
                except Exception:
                    pass
        if self.loader.closed:
            return
        try:
            self.loader.signals.done.emit(self.key, img)
        except RuntimeError:
            pass


WEB_THUMB_LIMIT = 200 * 1024 * 1024


def prune_web_thumbs(limit=None):
    """Küçük resim önbelleği sınırı aşınca en eski kullanılanlar silinir (profil penceresi açılırken)."""
    limit = WEB_THUMB_LIMIT if limit is None else limit
    try:
        files = [e for e in os.scandir(WEB_THUMB_DIR) if e.is_file()]
    except OSError:
        return
    stats = [(e.stat().st_atime, e.stat().st_size, e.path) for e in files]
    total = sum(s for _a, s, _p in stats)
    for _a, size, path in sorted(stats):
        if total <= limit * 0.8:      # sınıra her açılışta takılmasın: %80'e kadar boşalt
            break
        try:
            os.remove(path)
            total -= size
        except OSError:
            pass


class ThumbLoader(QObject):
    """İnternetteki küçük resimler: 4 iş parçacığı, diskte önbellek (aynı gönderi bir daha inmez)."""
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self.signals = _ThumbSignals()
        self.signals.done.connect(self._done, Qt.ConnectionType.QueuedConnection)
        self.pix = {}
        self.pending = set()
        self.closed = False
        threading.Thread(target=prune_web_thumbs, daemon=True).start()

    @staticmethod
    def key(site, item):
        raw = f"{site}|{item.get('id') or item.get('thumb')}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def get(self, key, url, referer=""):
        pm = self.pix.get(key)
        if pm is None and key not in self.pending and (url or os.path.exists(
                os.path.join(WEB_THUMB_DIR, key + ".jpg"))):
            self.pending.add(key)
            self.pool.start(_Fetch(self, key, url, referer))
        return pm

    def _done(self, key, img):
        self.pending.discard(key)
        self.pix[key] = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        self.changed.emit()

    def close(self):
        self.closed = True
        self.pool.clear()


# ---------------------------------------------------------------------- ızgara
class _TileDelegate(QStyledItemDelegate):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg

    def sizeHint(self, option, index):
        w, h = self.dlg.tile_size()
        return QSize(w + 12, h + 12)

    def paint(self, p: QPainter, option, index):
        d = self.dlg
        it = d.item_at(index.data(Qt.ItemDataRole.UserRole))
        if it is None:
            return
        w, h = d.tile_size()
        th = d.thumb_h()
        r = option.rect
        x0, y0 = r.left() + 6, r.top() + 6
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        tr = QRectF(x0, y0, w, th)
        clip = QPainterPath()
        clip.addRoundedRect(tr, 10, 10)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, qcolor("surface"))
        key = it.setdefault("_key", ThumbLoader.key(d.info["site"], it))
        pm = d.thumbs.get(key, it.get("thumb"), social.REFERERS.get(d.info["site"], ""))
        if pm is not None and not pm.isNull():
            sw, sh = pm.width(), pm.height()
            s = max(tr.width() / sw, tr.height() / sh)       # kırparak doldur
            p.drawPixmap(QRectF(tr.center().x() - sw * s / 2, tr.center().y() - sh * s / 2, sw * s, sh * s),
                         pm, QRectF(pm.rect()))
        else:
            ic = icons.pixmap({"photo": "image", "album": "folder"}.get(it.get("kind"), "movie"), color("text3"), 28)
            p.drawPixmap(int(tr.center().x() - 14), int(tr.center().y() - 14), ic)
        checked = it.get("checked")
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if checked:
            p.fillRect(tr, QColor(0, 0, 0, 90))
        small = QFont(p.font())
        small.setPixelSize(11)
        small.setWeight(QFont.Weight.DemiBold)
        p.setFont(small)
        fm = QFontMetrics(small)

        def badge(text, right=True, top=False, icon=None):
            tw = fm.horizontalAdvance(text) + (14 if icon else 0) + 10
            bx = tr.right() - tw - 6 if right else tr.left() + 6
            by = tr.top() + 6 if top else tr.bottom() - 22
            br = QRectF(bx, by, tw, 18)
            pp = QPainterPath()
            pp.addRoundedRect(br, 4, 4)
            p.fillPath(pp, QColor(0, 0, 0, 185))
            tx = br.left() + 5
            if icon:
                p.drawPixmap(int(tx), int(br.top() + 3), icons.pixmap(icon, "#ffffff", 12))
                tx += 14
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(tx, br.top(), br.width(), br.height()), Qt.AlignmentFlag.AlignVCenter, text)

        if it.get("duration"):
            badge(_dur(it["duration"]))
        if it.get("kind") == "photo":
            n = it.get("files") or 0
            badge(str(n) if n > 1 else "", top=True, icon="image")
        elif it.get("kind") == "album":           # pano: içindeki pin sayısı
            badge(str(it.get("files") or 0), top=True, icon="image")
        if it.get("views") and d.info["site"] in ("tiktok", "instagram", "twitter"):
            badge(social.human_count(it["views"], _lang()), right=False, icon="play")
        # indirme durumu
        st = it.get("state")
        if st in ("run", "merge", "retry", "wait"):
            p.fillRect(tr, QColor(0, 0, 0, 120))
            frac = it.get("frac") or 0.0
            bar = QRectF(tr.left(), tr.bottom() - 4, tr.width() * (frac if st == "run" else 1.0), 4)
            p.fillRect(bar, qcolor("accent") if st == "run" else QColor(255, 255, 255, 60))
            txt = {"wait": t("yt_state_wait"), "merge": t("yt_state_merge"),
                   "retry": t("yt_state_retry")}.get(st, f"%{int(frac * 100)}" if _lang() == "tr"
                                                     else f"{int(frac * 100)}%")
            p.setPen(QColor("#ffffff"))
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, txt)
        elif st in ("done", "fail"):
            p.fillRect(tr, QColor(0, 0, 0, 70))
            ic = icons.pixmap("check" if st == "done" else "error", "#ffffff", 34)
            p.drawPixmap(int(tr.center().x() - 17), int(tr.center().y() - 17), ic)
        p.restore()
        # seçim halkası (sol üst)
        if checked or hovered:
            cr = QRectF(tr.left() + 7, tr.top() + 7, 22, 22)
            if checked:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qcolor("accent"))
                p.drawEllipse(cr)
                p.drawPixmap(int(cr.left() + 3), int(cr.top() + 3), icons.pixmap("check", "#ffffff", 16))
            else:
                p.setPen(QColor(255, 255, 255, 230))
                p.setBrush(QColor(0, 0, 0, 80))
                p.drawEllipse(cr)
        if checked:
            pen = p.pen()
            pen.setColor(qcolor("accent"))
            pen.setWidthF(2.5)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(tr.adjusted(1, 1, -1, -1), 10, 10)
        # başlık (2 satır) + alt bilgi
        f = QFont(option.font)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(qcolor("text"))
        tfm = QFontMetrics(f)
        title = it.get("title") or ""
        lines, rest = [], title
        for _i in range(2):
            if not rest:
                break
            cut = len(rest)
            while cut > 1 and tfm.horizontalAdvance(rest[:cut]) > w:
                cut = rest.rfind(" ", 0, cut - 1) if rest.rfind(" ", 0, cut - 1) > 0 else cut - 1
            lines.append(rest[:cut])
            rest = rest[cut:].lstrip()
        if rest and lines:
            lines[-1] = tfm.elidedText(lines[-1] + " " + rest, Qt.TextElideMode.ElideRight, w)
        y = tr.bottom() + 4
        for ln in lines:
            p.drawText(QRectF(x0, y, w, tfm.height()), Qt.AlignmentFlag.AlignLeft, ln)
            y += tfm.height()
        meta = []
        if it.get("views") and d.info["site"] == "youtube":
            meta.append(t("pf_views", n=social.human_count(it["views"], _lang())))
        if _date(it.get("date")):
            meta.append(_date(it["date"]) + (" " + it["time"] if it.get("time") else ""))
        if meta:
            f2 = QFont(f)
            f2.setPixelSize(11)
            f2.setWeight(QFont.Weight.Normal)
            p.setFont(f2)
            p.setPen(qcolor("text2"))
            p.drawText(QRectF(x0, y + 1, w, 16), Qt.AlignmentFlag.AlignLeft,
                       QFontMetrics(f2).elidedText("  ·  ".join(meta), Qt.TextElideMode.ElideRight, w))
        p.restore()


# ---------------------------------------------------------------------- oturum (çerez) seçimi
def cookie_combo(parent, on_change):
    cmb = QComboBox(parent)
    cmb.addItem(t("yt_login_none"), "")
    for b in ytdl.BROWSERS:
        cmb.addItem(b.capitalize(), b)
    cmb.addItem(t("yt_login_file"), "file")
    cur = prefs.get("yt_cookies", "") or ""
    if cur.lower().endswith(".txt"):
        cmb.insertItem(cmb.count() - 1, os.path.basename(cur), cur)
    cmb.setCurrentIndex(max(0, cmb.findData(cur)))
    state = {"idx": cmb.currentIndex()}

    def changed(i):
        if cmb.itemData(i) == "file":
            path, _ = QFileDialog.getOpenFileName(parent, t("yt_login_file"), os.path.expanduser("~"),
                                                  "cookies.txt (*.txt)")
            cmb.blockSignals(True)
            if path:
                j = cmb.findData(path)
                if j < 0:
                    cmb.insertItem(cmb.count() - 1, os.path.basename(path), path)
                    j = cmb.findData(path)
                cmb.setCurrentIndex(j)
            else:
                cmb.setCurrentIndex(state["idx"])
            cmb.blockSignals(False)
        state["idx"] = cmb.currentIndex()
        prefs.set("yt_cookies", cmb.currentData() or "")
        on_change()
    cmb.currentIndexChanged.connect(changed)
    return cmb


class _ToolMixin:
    """yt-dlp / gallery-dl ilk kullanımda iner, günde bir kez güncellenir. Sınıf _tool_progress(int, int) ve
    _tool_done(str) sinyallerini tanımlamalı (PyQt sinyalleri QObject olmayan karma sınıfta çalışmaz)."""

    def _init_tools(self):
        self._installing = False
        self._after_tool = None
        self._checked_today = set()
        self._tool_progress.connect(self._on_tool_progress)
        self._tool_done.connect(self._on_tool_done)

    def ensure_tool(self, tool, then):
        if not ytdl.installed(tool):
            if self._installing:
                return
            self._installing = True
            self._after_tool = (tool, then)
            self.set_status(t("yt_installing_photo" if tool == "gallery" else "yt_installing"))

            def work():
                try:
                    ytdl.install(lambda a, b: self._tool_progress.emit(a, b), lambda: self._closing, tool)
                    self._tool_done.emit("")
                except InterruptedError:
                    self._tool_done.emit("cancel")
                except Exception as e:
                    self._tool_done.emit(str(e) or e.__class__.__name__)
            threading.Thread(target=work, daemon=True).start()
            return
        need = ytdl.gallery_needs_update() if tool == "gallery" else ytdl.needs_update_check()
        if need and tool not in self._checked_today:
            self._checked_today.add(tool)
            p = _process(self)
            cmd = ytdl.gallery_update_command() if tool == "gallery" else ytdl.update_command()
            if tool != "gallery":
                ytdl.mark_checked()
            p.finished.connect(lambda *_a: then())
            p.errorOccurred.connect(lambda e: then() if e == p.ProcessError.FailedToStart else None)
            p.start(cmd[0], cmd[1:])
            return
        then()

    def _on_tool_progress(self, got, total):
        if total:
            self.set_status(t("yt_installing") + f"  {_mb(got)} / {_mb(total)}")

    def _on_tool_done(self, err):
        self._installing = False
        tool, then = self._after_tool or (None, None)
        self._after_tool = None
        if err == "cancel":
            return
        if err:
            self.set_status(t("yt_install_failed") + "\n" + err)
            return
        self._checked_today.add(tool)
        if then:
            then()


class ProfileDialog(_ToolMixin, ThemedDialog):
    """Bir profilin / kanalın gönderileri ızgarada; seç, indir, önizle."""
    _tool_progress = pyqtSignal(int, int)
    _tool_done = pyqtSignal(str)

    def __init__(self, win, url):
        super().__init__(None, t("pf_title"))
        self.setWindowFlag(Qt.WindowType.Window, True)
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.win = win
        self.url = url
        self.info = social.profile_info(url)
        self._closing = False
        self._init_tools()
        self.tab = 0
        self.sub = None                 # içi açılan öne çıkan: {url, title}; None = sekmenin kendi listesi
        self.items = []
        self.by_id = {}
        self.loaded_files = 0           # gallery-dl: okunan dosya sayısı (sayfalama dosya sırasıyla)
        self.pending = []               # gelmiş ama henüz gösterilmemiş gönderiler (alttaki okla açılır)
        self.want = social.STEP
        self.cursor = ""                # Instagram: sonraki sayfanın imleci
        self.uid = ""                   # Instagram: kullanıcı numarası
        self.plain = False              # akış boş döndü: hata metni için bir kez toplu biçimde sorulur
        self.more = True
        self.loading = False
        self.proc = None
        self.buf = ""
        self.head = {}
        self.jobs = []
        self.downloading = False
        self.thumbs = ThumbLoader(self)
        self.thumbs.changed.connect(lambda: self.grid.viewport().update())
        self.resize(1060, 760)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        # ---- başlık
        top = QHBoxLayout()
        self.lbl_site = QLabel(social.SITE_NAMES.get(self.info["site"], ""))
        self.lbl_site.setObjectName("Secondary")
        top.addWidget(self.lbl_site)
        self.lbl_name = QLabel(self.info["user"])
        f = self.lbl_name.font()
        f.setPixelSize(20)
        f.setWeight(QFont.Weight.DemiBold)
        self.lbl_name.setFont(f)
        top.addWidget(self.lbl_name)
        self.lbl_meta = QLabel("")
        self.lbl_meta.setObjectName("Secondary")
        top.addWidget(self.lbl_meta, 1)
        btn_web = QPushButton(t("pf_open_web"))
        btn_web.setObjectName("Pill")
        btn_web.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self._list_url())))
        top.addWidget(btn_web)
        lay.addLayout(top)
        # ---- sekmeler + oturum
        row = QHBoxLayout()
        self.tab_btns = []
        for i, (k, _u) in enumerate(self.info["tabs"]):
            b = QPushButton(t("pf_tab_" + k))
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _c=False, i=i: self.set_tab(i))
            row.addWidget(b)
            self.tab_btns.append(b)
        if len(self.tab_btns) == 1:
            self.tab_btns[0].hide()
        # öne çıkanın içindeyken: geri dönüş çipi ("‹ Öne çıkanlar · Tatil")
        self.btn_back = QPushButton("")
        self.btn_back.setObjectName("Chip")
        self.btn_back.clicked.connect(self.leave_sub)
        self.btn_back.hide()
        row.addSpacing(6)
        row.addWidget(self.btn_back)
        row.addStretch(1)
        row.addWidget(QLabel(t("yt_login")))
        self.cmb_c = cookie_combo(self, self.reload)
        row.addWidget(self.cmb_c)
        lay.addLayout(row)
        self.lbl_login = QLabel(t("pf_login_needed", site=social.SITE_NAMES.get(self.info["site"], "")))
        self.lbl_login.setObjectName("Secondary")
        self.lbl_login.setWordWrap(True)
        self.lbl_login.setStyleSheet("font-size: 12px;")
        lay.addWidget(self.lbl_login)
        # ---- ızgara
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(0)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.grid.verticalScrollBar().setSingleStep(24)
        self.grid.setMouseTracking(True)
        self.grid.setFrameShape(QListWidget.Shape.NoFrame)
        self.grid.setStyleSheet("QListWidget { background: transparent; }")
        self.grid.setItemDelegate(_TileDelegate(self))
        self.grid.itemClicked.connect(self._clicked)
        self.grid.itemDoubleClicked.connect(self._double)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._menu)
        self.grid.verticalScrollBar().valueChanged.connect(self._maybe_more)
        self.grid.verticalScrollBar().rangeChanged.connect(lambda *_a: self._maybe_more())
        lay.addWidget(self.grid, 1)
        # ---- "5 tane daha" oku
        self.btn_more = QPushButton("")
        self.btn_more.setObjectName("Pill")
        self.btn_more.setFixedSize(72, 34)
        self.btn_more.setIconSize(QSize(24, 24))
        self.btn_more.setStyleSheet("padding: 0; min-width: 70px; text-align: center;")
        self.btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more.setToolTip(t("pf_more", n=social.STEP))
        self.btn_more.clicked.connect(self.show_more)
        self.btn_more.hide()
        lay.addWidget(self.btn_more, 0, Qt.AlignmentFlag.AlignHCenter)
        # ---- alt çubuk
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Secondary")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()
        lay.addWidget(self.bar)
        bot = QHBoxLayout()
        self.btn_all = QPushButton(t("yt_select_all"))
        self.btn_all.setObjectName("Pill")
        self.btn_all.clicked.connect(lambda: self._check_all(True))
        self.btn_none = QPushButton(t("yt_select_none"))
        self.btn_none.setObjectName("Pill")
        self.btn_none.clicked.connect(lambda: self._check_all(False))
        bot.addWidget(self.btn_all)
        bot.addWidget(self.btn_none)
        bot.addSpacing(8)
        bot.addWidget(QLabel(t("pf_what")))
        self.cmb_mode = QComboBox()
        for m in MODES:
            self.cmb_mode.addItem(t("pf_mode_" + m), m)
        self.cmb_mode.setCurrentIndex(max(0, self.cmb_mode.findData(prefs.get("pf_mode", "media"))))
        self.cmb_mode.currentIndexChanged.connect(self._sync)
        bot.addWidget(self.cmb_mode)
        self.cmb_q = QComboBox()
        for q in ytdl.QUALITIES:
            self.cmb_q.addItem(t("yt_q_" + q), q)
        self.cmb_q.setCurrentIndex(max(0, self.cmb_q.findData(prefs.get("yt_quality", "best"))))
        bot.addWidget(self.cmb_q)
        bot.addSpacing(8)
        self.lbl_folder = ElidedLabel(self._folder())
        self.lbl_folder.setObjectName("Secondary")
        bot.addWidget(self.lbl_folder, 1)
        btn_f = QPushButton(t("change"))
        btn_f.setObjectName("Pill")
        btn_f.clicked.connect(self._pick_folder)
        bot.addWidget(btn_f)
        self.btn_open_folder = QPushButton(t("pf_open_folder"))
        self.btn_open_folder.setObjectName("Pill")
        self.btn_open_folder.clicked.connect(self._open_folder)
        self.btn_open_folder.hide()
        bot.addWidget(self.btn_open_folder)
        self.btn_go = QPushButton(t("pf_download_n", n=0))
        self.btn_go.setObjectName("Primary")
        self.btn_go.clicked.connect(self._go)
        bot.addWidget(self.btn_go)
        lay.addLayout(bot)
        self._sync()
        QTimer.singleShot(0, self.reload)

    # ------------------------------------------------------------------ yardımcılar
    def set_status(self, text):
        self.lbl_status.setText(text)

    def item_at(self, i):
        return self.items[i] if isinstance(i, int) and 0 <= i < len(self.items) else None

    def cookies(self):
        c = self.cmb_c.currentData() or ""
        return "" if c == "file" else c

    def tab_key(self):
        return self.info["tabs"][self.tab][0]

    def aspect(self):
        """Küçük resim en/boy oranı: sitenin kendi ızgarası gibi."""
        site, k = self.info["site"], self.tab_key()
        if site == "youtube":
            return 9 / 16 if k == "shorts" else 16 / 9
        if k in ("stories", "highlights"):
            return 9 / 16                    # hikâye dikey
        if site == "tiktok" or k == "reels":
            return 3 / 4
        if site == "instagram":
            return 4 / 5
        return 1.0

    def thumb_h(self):
        return int(TILE_W / self.aspect())

    def tile_size(self):
        return TILE_W, self.thumb_h() + 52

    def _folder(self):
        base = prefs.get("pf_folder") or ytdl.default_folder()
        name = ytdl.safe_name(f"{social.SITE_NAMES.get(self.info['site'], '')} {self.info['user']}".strip())
        return os.path.join(base, name)

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, t("yt_folder"), prefs.get("pf_folder") or ytdl.default_folder())
        if d:
            prefs.set("pf_folder", d)
            self.lbl_folder.setText(self._folder())

    def _open_folder(self):
        f = self._folder()
        if os.path.isdir(f):
            os.startfile(f)

    def _selected(self):
        return [it for it in self.items if it.get("checked")]

    def _sync(self):
        sel = self._selected()
        mode = self.cmb_mode.currentData()
        self.btn_go.setText(t("pf_download_n", n=len(sel)))
        self.btn_go.setEnabled(bool(sel) and not self.downloading)
        self.cmb_q.setVisible(mode != "audio")
        for w in (self.cmb_mode, self.cmb_q, self.btn_all, self.btn_none, self.cmb_c, self.btn_back):
            w.setEnabled(not self.downloading)
        self._sync_more()
        need_login = self.info["site"] in social.LOGIN_SITES and not self.cookies()
        self.lbl_login.setVisible(need_login)

    # ------------------------------------------------------------------ listeleme
    def set_tab(self, i):
        for j, b in enumerate(self.tab_btns):
            b.setChecked(j == i)
        if self.downloading:
            return
        if i != self.tab or self.sub is not None:
            self.tab = i
            self.sub = None
            self.btn_back.hide()
            self.reload()

    def _list_url(self):
        return self.sub["url"] if self.sub else self.info["tabs"][self.tab][1]

    def can_enter(self, it):
        """Öne çıkan ya da Pinterest panosu: çift tıklayınca içi açılır."""
        return self.sub is None and it is not None and (self.tab_key() == "highlights" or it.get("kind") == "album")

    def enter_sub(self, it):
        """Öne çıkanın / panonun içi: hikâyeler (pinler) tek tek kutu olarak listelenir, ayrı ayrı seçilip
        indirilir."""
        if self.downloading:
            return
        self.sub = {"url": it["url"], "title": it.get("title") or ""}
        self.btn_back.setText("‹  " + t("pf_tab_" + self.tab_key()) + ("  ·  " + self.sub["title"] if self.sub["title"]
                                                                 else ""))
        self.btn_back.show()
        self.reload()

    def leave_sub(self):
        self.set_tab(self.tab)

    def reload(self):
        if self.downloading:
            return
        self._stop()
        self.items, self.by_id = [], {}
        self.pending, self.want = [], social.STEP
        self.cursor, self.uid, self.plain = "", "", False
        self.loaded_files = 0
        self.more = True
        self.grid.clear()
        self.lbl_meta.setText("")
        self._sync()
        self.load_more()

    def _stop(self):
        if self.proc is not None:
            p, self.proc = self.proc, None
            _kill_tree(p)
            p.waitForFinished(1000)
        self.loading = False

    def stepped(self):
        """Gönderiler 5'er 5'er mi açılır? Hikâyeler, öne çıkanlar ve panolar bir kerede listelenir."""
        k = self.tab_key()
        return k not in ("stories", "highlights") and (k != "boards" or self.sub is not None)

    def show_more(self):
        """Alttaki ok: 5 gönderi daha. Elde hazır varsa anında açılır; azaldıysa sonraki sayfa arkada istenir."""
        if self.downloading:
            return
        self.want = len(self.items) + social.STEP
        self._reveal()
        if self.more and len(self.pending) < social.STEP:
            self.load_more()
        self._list_status()
        QTimer.singleShot(0, self.grid.scrollToBottom)

    def _reveal(self):
        while self.pending and (not self.stepped() or len(self.items) < self.want):
            it = self.pending.pop(0)
            self.items.append(it)
            li = QListWidgetItem()
            li.setData(Qt.ItemDataRole.UserRole, len(self.items) - 1)   # sözlük kopyalanır: sıra tutulur
            li.setToolTip(it.get("title") or "")
            self.grid.addItem(li)
            it["_li"] = li

    def _waiting(self):
        """Kullanıcının istediği gönderiler henüz gelmedi mi? (arkada önden yükleme bekletmez)"""
        return self.loading and (not self.stepped() or len(self.items) < self.want)

    def _sync_more(self):
        self.btn_more.setVisible(self.stepped() and bool(self.items) and bool(self.pending or self.more))
        self.btn_more.setEnabled(not self.downloading and not self._waiting())
        self.btn_more.setIcon(icons.icon("expand_more", color("text2" if self._waiting() else "text"), 24))

    def _list_status(self):
        if not self.downloading:
            if self._waiting():
                self.set_status(t("pf_loading"))
            elif self.items:
                key = {"highlights": "pf_loaded_hl", "boards": "pf_loaded_boards"}.get(self.tab_key(), "pf_loaded")
                if self.sub:
                    key = "pf_loaded_sub" if self.tab_key() == "highlights" else "pf_loaded"
                self.set_status(t(key, n=len(self.items))
                                + ("" if self.more or self.pending else "  ·  " + t("pf_all_loaded")))
        self._sync_more()

    def _maybe_more(self, *_a):
        if self.stepped():
            return                       # yalnızca okla
        sb = self.grid.verticalScrollBar()
        if self.more and not self.loading and not self.downloading and sb.value() >= sb.maximum() - 400:
            self.load_more()

    def load_more(self):
        if self.loading or not self.more:
            return
        tool = self.info["tool"]
        self.loading = True
        self._list_status()
        stream = tool == "gallery" and self.stepped() and not self.plain
        paged = stream and self.info["site"] == "instagram"

        def go():
            if self._closing:
                return
            url = self._list_url()
            p = _process(self)
            self.buf, self.out, self.err = "", "", ""
            self.stream, self.next_cursor = stream, ""
            if paged:
                cmd = social.gallery_stream_command(social.ig_page_url(url, self.uid), 0, 0, self.cookies(),
                                                    self.cursor)
            elif stream:
                start = self.loaded_files + 1
                cmd = social.gallery_stream_command(url, start, start + social.PAGE * 2 - 1, self.cookies())
            elif tool == "gallery":
                start = self.loaded_files + 1
                cmd = social.gallery_list_command(url, start, start + social.PAGE * 2 - 1, self.cookies())
            else:
                start = len(self.items) + len(self.pending) + 1
                cmd = social.profile_command(url, start, start + social.PAGE - 1, self.cookies())
            self._page_start_n = len(self.items) + len(self.pending)
            self._page_files = 0
            p.setProcessChannelMode(p.ProcessChannelMode.SeparateChannels)
            p.readyReadStandardOutput.connect(lambda: self._read(p))
            p.readyReadStandardError.connect(lambda: self._read_err(p))
            p.finished.connect(lambda *_a: self._page_done(p))
            p.errorOccurred.connect(lambda e: self._page_done(p) if e == p.ProcessError.FailedToStart else None)
            self.proc = p
            p.start(cmd[0], cmd[1:])
        self.ensure_tool("gallery" if tool == "gallery" else "yt-dlp", go)

    def _read(self, p):
        if self.proc is not p:
            return
        data = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
        if self.info["tool"] == "gallery" and not self.stream:
            self.buf += data                    # tek JSON dizisi: bitince okunur
            return
        self.buf += data
        *lines, self.buf = self.buf.split("\n")
        self._lines(lines)

    def _lines(self, lines):
        if self.stream:
            msgs = []
            for ln in lines:
                try:
                    msgs.append(json.loads(ln))
                except ValueError:
                    continue
            self._add_gallery(msgs)
        else:
            for ln in lines:
                self._line(ln)
        self._list_status()

    def _read_err(self, p):
        if self.proc is not p:
            return
        self.err += bytes(p.readAllStandardError()).decode("utf-8", "replace")
        *lines, self.err = self.err.split("\n")
        for ln in lines:
            if "[debug]" not in ln:
                self.out = (self.out + ln + "\n")[-8000:]
            elif self.stream and self.info["site"] == "instagram" and not self.next_cursor:
                self.next_cursor = social.stream_cursor(ln) or ""
                if self.next_cursor:      # sayfa bitti: araç sonraki isteğe geçmeden durdur (kalan satırlar okunsun)
                    QTimer.singleShot(300, lambda: self._page_done(p))

    def _add_gallery(self, data):
        posts, n = social.parse_gallery_json(data, self.info["site"],
                                             split=self.sub is not None and self.tab_key() == "highlights")
        if self.stream and not self.uid:
            self.uid = next((str(m[-1]["user"]["id"]) for m in data
                             if isinstance(m[-1], dict) and isinstance(m[-1].get("user"), dict)
                             and str(m[-1]["user"].get("id") or "").isdigit()), "")
        for it in posts:
            self._add(it)
        self.loaded_files += n
        self._page_files += n

    def _line(self, ln):
        r = social.parse_profile_line(ln, self.info["site"])
        if r is None:
            return
        if r[0] == "head":
            self.head = r[1]
            self._show_head()
        else:
            self._add(r[1])

    def _add(self, it):
        old = self.by_id.get(it["id"])
        if old is not None:                  # gallery-dl: gönderinin dosyaları iki sayfaya bölünmüş
            old["files"] += it.get("files", 0)
            old["media"] = old.get("media", []) + it.get("media", [])
            if it.get("kind") == "video":
                old["kind"] = "video"
            old["thumb"] = old.get("thumb") or it.get("thumb", "")
            self.grid.viewport().update()
            return
        self.by_id[it["id"]] = it
        self.pending.append(it)
        self._reveal()

    def _page_done(self, p):
        if self.proc is not p:
            return
        try:
            self._read_err(p)
            self.buf += bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
            self.out += "" if "[debug]" in self.err else self.err
        except RuntimeError:
            pass
        self.proc = None
        if p.state() != p.ProcessState.NotRunning:
            _kill_tree(p)
        failed = False
        if self.stream:
            self._lines(self.buf.split("\n"))
            new = len(self.items) + len(self.pending) - self._page_start_n
            if not self.by_id:           # hiç gönderi yok: akış biçimi hatayı yazmaz, toplu biçimde bir kez daha sor
                self.plain, self.loading = True, False
                self.load_more()
                return
            if self.info["site"] == "instagram":
                failed = bool(self.cursor) and not new and not self.next_cursor
                if not failed:           # hata: imleç durur, oka yeniden basınca aynı yerden denenir
                    self.cursor = self.next_cursor
                    self.more = bool(self.cursor)
            else:
                self.more = self._page_files >= social.PAGE * 2
        elif self.info["tool"] == "gallery":
            self._add_gallery(social._load_json(self.buf))
            self.more = self._page_files >= social.PAGE * 2
        else:
            self._lines(self.buf.split("\n"))
            self.more = len(self.items) + len(self.pending) - self._page_start_n >= social.PAGE
        grew = len(self.items) + len(self.pending) > self._page_start_n
        self.buf_all, self.buf = self.buf, ""
        self.loading = False
        if not self.items:
            # gallery-dl hataları stdout'taki JSON'da (-1), yt-dlp'ninkiler stderr'de
            gerr = "\n".join(social.gallery_errors(self.buf_all)) if self.info["tool"] == "gallery" else ""
            hint = ytdl.error_hint(self.out + "\n" + gerr)
            login = None
            if self.info["site"] in social.LOGIN_SITES and not self.cookies() and hint in (None, "yt_need_login"):
                hint = None
                login = t("pf_login_needed", site=social.SITE_NAMES.get(self.info["site"], ""))
            err = gerr or (ytdl.last_error(self.out) if self.out.strip() else "")
            empty = {"stories": "pf_no_stories", "highlights": "pf_no_highlights",
                     "boards": "pf_no_boards"}.get(self.tab_key(), "pf_empty")
            if empty != "pf_empty" and (hint or err or login or self.sub):
                empty = "pf_empty"
            self.set_status(t(empty) + ("\n" + (login or t(hint)) if hint or login else "")
                            + ("\n" + err[:300] if err else ""))
        else:
            self._list_status()
            if failed and len(self.items) < self.want:
                self.set_status(t("pf_more_failed"))
        self._show_head()
        self._sync()
        if self.stepped():
            if self.more and grew and len(self.items) < self.want:
                self.load_more()         # sayfada 5 gönderi yoktu (çok fotoğraflı gönderiler)
            return
        QTimer.singleShot(50, self._maybe_more)    # ekran dolmadıysa bir sayfa daha

    def _show_head(self):
        h = self.head or {}
        if h.get("name"):
            self.lbl_name.setText(h["name"])
        parts = []
        if h.get("followers"):
            parts.append(t("pf_followers", n=social.human_count(h["followers"], _lang())))
        if h.get("count"):
            parts.append(t("pf_posts", n=int(h["count"])))
        self.lbl_meta.setText("  ·  ".join(parts))

    # ------------------------------------------------------------------ seçim / önizleme
    def _clicked(self, li):
        it = self.item_at(li.data(Qt.ItemDataRole.UserRole))
        if it is None or self.downloading:
            return
        it["checked"] = not it.get("checked")
        self.grid.viewport().update()
        self._sync()

    def _check_all(self, on):
        for it in self.items:
            it["checked"] = on
        self.grid.viewport().update()
        self._sync()

    def _double(self, li):
        it = self.item_at(li.data(Qt.ItemDataRole.UserRole))
        if it is None:
            return
        if self.can_enter(it):
            self.enter_sub(it)
            return
        path = it.get("path")
        if it.get("state") == "done" and path and os.path.exists(path):
            self.win.open_paths([path])
            self.win.activateWindow()
            return
        self.preview(it)

    def preview(self, it):
        media = [m for m in it.get("media") or [] if m[1] not in social.AUDIO_EXT]
        if self.tab_key() in ("stories", "highlights"):
            if len(media) == 1 and media[0][1] in social.VIDEO_EXT and not media[0][0].startswith("ytdl:"):
                # tek videolu hikâye: listedeki doğrudan adresten oynar (yt-dlp'yi beklemeden)
                title = it.get("title") or (self.sub or {}).get("title") or self.info["user"]
                stream_direct(self.win, media[0][0], title, self.info["site"],
                              page=it["url"])
                return
            if self.sub is not None:      # öne çıkandaki fotoğraf: öne çıkanın tamamı o kareden açılır
                PostDialog(self.win, self.sub["url"], site=self.info["site"],
                           title=self.sub["title"] or self.info["user"], parent=self,
                           start=self.items.index(it) if it in self.items else 0).show()
                return
            PostDialog(self.win, it["url"], site=self.info["site"], title=it.get("title") or self.info["user"],
                       parent=self).show()
            return
        if it.get("kind") == "photo" or (self.info["tool"] == "gallery" and it.get("kind") != "video"):
            PostDialog(self.win, it["url"], site=self.info["site"], title=it.get("title"), parent=self).show()
            return
        self.win.play_stream(it["url"], cookies=self.cookies())
        self.win.raise_()
        self.win.activateWindow()

    def _menu(self, pos):
        li = self.grid.itemAt(pos)
        if li is None:
            return
        it = self.item_at(li.data(Qt.ItemDataRole.UserRole))
        m = QMenu(self)
        if self.can_enter(it):
            m.addAction(t("pf_open_highlight"), lambda: self.enter_sub(it))
        m.addAction(t("pf_preview"), lambda: self.preview(it))
        if not self.downloading:
            m.addSeparator()
            for mode in MODES:
                m.addAction(t("pf_dl_" + mode), lambda mode=mode: self.download([it], mode))
        m.addSeparator()
        m.addAction(t("copy_link"), lambda: QApplication.clipboard().setText(it["url"]))
        m.addAction(t("pf_open_web"), lambda: QDesktopServices.openUrl(QUrl(it["url"])))
        m.exec(self.grid.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ indirme
    def _go(self):
        prefs.set("pf_mode", self.cmb_mode.currentData())
        prefs.set("yt_quality", self.cmb_q.currentData())
        self.download(self._selected(), self.cmb_mode.currentData())

    def _job_for(self, it, mode, folder, photo=None):
        """Gönderinin indirme işi. photo: gallery-dl ile (fotoğraf gönderisi ya da video bulunamadı)."""
        from .thumbs import FFMPEG
        if photo is None:
            photo = it.get("kind") in ("photo", "album") or (self.info["tool"] == "gallery" and mode != "audio")
        if it.get("kind") == "album":           # pano bütünüyle: kendi klasörüne (pano adıyla)
            folder = os.path.join(folder, ytdl.safe_name(it.get("title") or it["id"]))
        cookies = self.cookies()
        url = it["url"]
        if photo:
            content = {"media": "photos", "audio": "music", "all": "all"}[mode]
            if it.get("kind") == "video":
                content = "all"                 # Instagram videosu / karışık gönderi: dosyaların hepsi

            ids = [it["media_id"]] if self.sub is not None and it.get("media_id") else None

            def make(_imp):
                return ytdl.gallery_command(url, folder, cookies, content, ids=ids)
            j = _Job(self, make, photo=True, folder=folder)
        else:
            q = self.cmb_q.currentData()
            content = "audio" if mode == "audio" else "both"

            def make(imp):
                return ytdl.download_command(url, folder, q, FFMPEG, subs=False, cookies=cookies, impersonate=imp,
                                             content=content)
            j = _Job(self, make, folder=folder)
        j.item, j.mode = it, mode
        j.changed.connect(self._job_changed)
        j.done.connect(self._job_done)
        return j

    def download(self, items, mode):
        items = [it for it in items if it.get("state") not in ("run", "merge", "retry", "wait")]
        if not items:
            return
        folder = self._folder()
        if self.sub is not None and self.tab_key() == "boards" and self.sub.get("title"):
            folder = os.path.join(folder, ytdl.safe_name(self.sub["title"]))    # panodan seçilenler pano klasörüne
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self.set_status(str(e))
            return
        self._stop()
        need_gallery = any(it.get("kind") == "photo" or (self.info["tool"] == "gallery" and mode != "audio")
                           for it in items)
        need_ytdlp = any(not (it.get("kind") == "photo" or (self.info["tool"] == "gallery" and mode != "audio"))
                         for it in items)

        def start():
            self.jobs = [j for j in self.jobs if j.state not in ("done", "fail", "cancel")]
            for it in items:
                it["state"], it["frac"], it["checked"] = "wait", 0.0, False
                self.jobs.append(self._job_for(it, mode, folder))
            self.downloading = True
            self.bar.setRange(0, 0)
            self.bar.show()
            self.btn_open_folder.show()
            self._sync()
            self._pump()

        def after_ytdlp():
            if need_gallery:
                self.ensure_tool("gallery", start)
            else:
                start()
        if need_ytdlp:
            self.ensure_tool("yt-dlp", after_ytdlp)
        else:
            after_ytdlp()

    def _pump(self):
        running = sum(1 for j in self.jobs if j.state in ("run", "merge", "retry"))
        for j in self.jobs:
            if running >= PARALLEL:
                break
            if j.state == "wait":
                j.start()
                running += 1
        if running == 0 and all(j.state in ("done", "fail", "cancel") for j in self.jobs):
            self._all_done()

    def _job_changed(self, j):
        it = j.item
        it["state"], it["frac"] = j.state, j.frac
        n = len(self.jobs)
        done = sum(1 for x in self.jobs if x.state in ("done", "fail", "cancel"))
        self.bar.setRange(0, 1000)
        self.bar.setValue(int(sum(1.0 if x.state == "done" else x.frac for x in self.jobs) / max(1, n) * 1000))
        self.set_status(t("pf_progress", done=done, n=n))
        self.grid.viewport().update()

    def _job_done(self, j):
        it = j.item
        if j.state == "fail" and not j.photo and ytdl.photo_candidate(j.out):
            # Video yok: fotoğraf gönderisi (TikTok collage profilde video linkiyle gelir) → gallery-dl ile
            it["kind"] = "photo"

            def retry():
                nj = self._job_for(it, j.mode, j.folder or self._folder(), photo=True)
                self.jobs[self.jobs.index(j)] = nj
                it["state"] = "wait"
                self._pump()
            self.ensure_tool("gallery", retry)
            return
        it["state"] = j.state
        if j.state == "done":
            it["path"] = j.path
        elif j.state == "fail":
            hint = ytdl.error_hint(j.out)
            err = (t(hint) + "\n" if hint else "") + (ytdl.gallery_error(j.out) if j.photo else ytdl.last_error(j.out))
            it["_li"].setToolTip((it.get("title") or "") + "\n\n" + err)
        self.grid.viewport().update()
        if self.downloading:
            self._pump()

    def _all_done(self):
        self.downloading = False
        self.bar.hide()
        ok = sum(1 for j in self.jobs if j.state == "done")
        fail = [j for j in self.jobs if j.state == "fail"]
        txt = t("pf_result", ok=ok, fail=len(fail))
        if fail:
            hint = ytdl.error_hint(fail[0].out)
            txt += "\n" + (t(hint) if hint else (ytdl.gallery_error(fail[0].out) if fail[0].photo
                                                 else ytdl.last_error(fail[0].out))[:300])
        self.set_status(txt)
        self._sync()
        self.grid.viewport().update()

    def _cancel_downloads(self):
        for j in self.jobs:
            j.cancel()
            j.item["state"] = None if j.state == "cancel" else j.item.get("state")
        self.downloading = False
        self._sync()

    def closeEvent(self, e):
        self._closing = True
        self._cancel_downloads()
        self._stop()
        self.thumbs.close()
        super().closeEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.downloading:
            self._cancel_downloads()
            self.set_status(t("yt_cancelled"))
            return
        if e.key() == Qt.Key.Key_A and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._check_all(True)
            return
        super().keyPressEvent(e)


def stream_direct(win, url, title, site, audio=False, page="", headers=None):
    """Sitenin doğrudan dosya adresini (hikâye videosu, collage müziği) kamug'da indirmeden oynatır.
    page: gönderinin sayfası (bilgi çubuğundaki "İndir" ve "Linki kopyala" onu kullanır)."""
    info = {"page": page or url, "title": title or url, "url": url, "audio": None,
            "headers": {"User-Agent": social.THUMB_UA, "Referer": social.REFERERS.get(site, ""), **(headers or {})},
            "video": not audio, "duration_ms": -1, "width": 0, "height": 0, "thumb": "", "live": False}
    win._start_stream(info)
    win.raise_()
    win.activateWindow()


# ---------------------------------------------------------------------- tek fotoğraf gönderisi (collage)
class _ImageView(QWidget):
    """Gönderinin fotoğrafı: kırpmadan sığdırır."""

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pm = None
        self.video = False
        self.setMinimumSize(360, 420)

    def set_pixmap(self, pm, video=False):
        self.pm = pm
        self.video = video
        self.setCursor(Qt.CursorShape.PointingHandCursor if video else Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.video and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor("#000000"))
        if self.pm is not None and not self.pm.isNull():
            sw, sh = self.pm.width(), self.pm.height()
            s = min(r.width() / sw, r.height() / sh)
            p.drawPixmap(QRectF(r.center().x() - sw * s / 2, r.center().y() - sh * s / 2, sw * s, sh * s),
                         self.pm, QRectF(self.pm.rect()))
        elif not self.video:
            p.setPen(qcolor("text3"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, t("pf_loading"))
            return
        if self.video:                   # video: ortada oynat düğmesi (tıklayınca kamug'da oynar)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = r.center()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawEllipse(c, 34.0, 34.0)
            p.drawPixmap(int(c.x() - 20), int(c.y() - 20), icons.pixmap("play", "#ffffff", 40))


class _BigFetch(QRunnable):
    def __init__(self, dlg, i, url, referer):
        super().__init__()
        self.dlg, self.i, self.url, self.referer = dlg, i, url, referer
        self.setAutoDelete(True)

    def run(self):
        img = QImage()
        try:
            img.loadFromData(social.fetch_bytes(self.url, self.referer, limit=30 * 1024 * 1024))
        except Exception:
            pass
        if not self.dlg.closed:
            try:
                self.dlg._img_ready.emit(self.i, img)
            except RuntimeError:
                pass


class PostDialog(_ToolMixin, ThemedDialog):
    """Fotoğraf gönderisi (TikTok collage, Instagram çoklu gönderi / hikâye / öne çıkan, Pinterest, Reddit
    galerisi): kareler ‹ › ile gezilir, video karesine tıklayınca ve müzik kamug'da oynar; fotoğraflar / müzik /
    hepsi ayrı ayrı indirilir."""
    _img_ready = pyqtSignal(int, QImage)
    _tool_progress = pyqtSignal(int, int)
    _tool_done = pyqtSignal(str)

    def __init__(self, win, url, site="", title="", parent=None, start=0):
        super().__init__(parent or win, t("pf_post_title"))
        self.start = start              # ilk gösterilecek kare (öne çıkanın içinden tıklanan hikâye)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.win, self.url = win, url
        self.site = site or next((k for k in social.REFERERS if k in (url or "").lower()), "")
        self.title = title or ""
        self.closed = False
        self._closing = False
        self._init_tools()
        self.slides, self.music, self.cur = [], None, 0      # kare: {img, video}
        self.images = {}
        self.proc = None
        self.job = None
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self._img_ready.connect(self._on_img, Qt.ConnectionType.QueuedConnection)
        self.resize(560, 760)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        self.lbl_title = QLabel(self.title or url)
        self.lbl_title.setWordWrap(True)
        lay.addWidget(self.lbl_title)
        self.view = _ImageView()
        self.view.clicked.connect(self._play)
        lay.addWidget(self.view, 1)
        nav = QHBoxLayout()
        self.btn_prev = QPushButton("‹")
        self.btn_prev.setObjectName("Pill")
        self.btn_prev.clicked.connect(lambda: self.show_index(self.cur - 1))
        self.btn_next = QPushButton("›")
        self.btn_next.setObjectName("Pill")
        self.btn_next.clicked.connect(lambda: self.show_index(self.cur + 1))
        self.lbl_count = QLabel("")
        self.lbl_count.setObjectName("Secondary")
        self.btn_music = QPushButton(t("pf_listen"))
        self.btn_music.setObjectName("Pill")
        self.btn_music.clicked.connect(self._listen)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.lbl_count)
        nav.addWidget(self.btn_next)
        nav.addStretch(1)
        nav.addWidget(QLabel(t("yt_login")))
        self.cmb_c = cookie_combo(self, self.reload)
        nav.addWidget(self.cmb_c)
        nav.addWidget(self.btn_music)
        lay.addLayout(nav)
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Secondary")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_dl = {}
        for mode, key in (("music", "pf_dl_music"), ("photos", "pf_dl_photos"), ("all", "pf_dl_both")):
            b = QPushButton(t(key))
            b.setObjectName("Primary" if mode == "all" else "Pill")
            b.clicked.connect(lambda _c=False, mode=mode: self._download(mode))
            btns.addWidget(b)
            self.btn_dl[mode] = b
        lay.addLayout(btns)
        self._sync()
        QTimer.singleShot(0, self.reload)

    def set_status(self, text):
        self.lbl_status.setText(text)

    def cookies(self):
        c = self.cmb_c.currentData() or ""
        return "" if c == "file" else c

    def _sync(self):
        busy = self.job is not None
        for b in self.btn_dl.values():
            b.setEnabled(not busy)
        plain = self.music is None and bool(self.slides)     # müzik yok: tek "İndir" düğmesi yeter
        self.btn_dl["music"].setVisible(not plain)
        self.btn_dl["photos"].setVisible(not plain)
        self.btn_dl["all"].setText(t("pf_dl_post" if plain else "pf_dl_both"))
        n = len(self.slides)
        self.lbl_count.setText(f"{self.cur + 1} / {n}" if n else "")
        self.btn_prev.setEnabled(self.cur > 0)
        self.btn_next.setEnabled(self.cur < n - 1)
        self.btn_music.setVisible(self.music is not None)     # müziksiz gönderide (hikâye) yer kaplamasın

    def reload(self):
        if self.proc is not None:
            self.proc.kill()
            self.proc = None
        self.set_status(t("pf_loading"))

        def go():
            p = _process(self)
            p.setProcessChannelMode(p.ProcessChannelMode.SeparateChannels)
            self._out, self._err = bytearray(), bytearray()
            p.readyReadStandardOutput.connect(lambda: self._out.extend(bytes(p.readAllStandardOutput())))
            p.readyReadStandardError.connect(lambda: self._err.extend(bytes(p.readAllStandardError())))
            p.finished.connect(lambda *_a: self._loaded(p))
            p.errorOccurred.connect(lambda e: self._loaded(p) if e == p.ProcessError.FailedToStart else None)
            self.proc = p
            cmd = social.post_files_command(self.url, self.cookies())
            p.start(cmd[0], cmd[1:])
        self.ensure_tool("gallery", go)

    def _loaded(self, p):
        if self.proc is not p:
            return
        self.proc = None
        try:
            self._out.extend(bytes(p.readAllStandardOutput()))
        except RuntimeError:
            pass
        text = bytes(self._out).decode("utf-8", "replace")
        self.slides, self.music = social.post_slides(text)
        posts, _n = social.parse_gallery_json(text, self.site)
        if posts and not self.title:
            self.lbl_title.setText(posts[0]["title"])
            self.title = posts[0]["title"]
        if not self.slides and self.music is None:
            err = bytes(self._err).decode("utf-8", "replace")
            gerr = "\n".join(social.gallery_errors(text))       # gallery-dl hataları JSON'da (-1)
            hint = ytdl.error_hint(err + "\n" + gerr)
            self.set_status(t("pf_empty") + ("\n" + t(hint) if hint else "") + "\n"
                            + (gerr or ytdl.gallery_error(err))[:300])
        else:
            nv = sum(1 for x in self.slides if x["video"])
            parts = [t("pf_n_photos", n=len(self.slides) - nv)] if len(self.slides) > nv else []
            if nv:
                parts.append(t("pf_n_videos", n=nv))
            if self.music:
                parts.append(t("pf_has_music"))
            self.set_status("  ·  ".join(parts))
        self.cur = 0
        self.show_index(self.start)

    def show_index(self, i):
        if not self.slides:
            self.view.set_pixmap(None)
            self._sync()
            return
        self.cur = max(0, min(i, len(self.slides) - 1))
        for k in (self.cur, self.cur + 1):        # bir sonrakini de önceden al
            if 0 <= k < len(self.slides) and k not in self.images and self.slides[k]["img"]:
                self.images[k] = None
                self.pool.start(_BigFetch(self, k, self.slides[k]["img"], social.REFERERS.get(self.site, "")))
        self.view.set_pixmap(self.images.get(self.cur), bool(self.slides[self.cur]["video"]))
        self._sync()

    def _on_img(self, i, img):
        self.images[i] = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        if i == self.cur and i < len(self.slides):
            self.view.set_pixmap(self.images[i], bool(self.slides[i]["video"]))

    def _play(self):
        """Video karesi: kamug'da indirmeden oynar."""
        if 0 <= self.cur < len(self.slides) and self.slides[self.cur]["video"]:
            stream_direct(self.win, self.slides[self.cur]["video"], self.title, self.site, page=self.url)

    def _listen(self):
        if not self.music:
            return
        stream_direct(self.win, self.music, self.title or self.url, self.site, audio=True, page=self.url)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Left:
            self.show_index(self.cur - 1)
            return
        if e.key() == Qt.Key.Key_Right:
            self.show_index(self.cur + 1)
            return
        super().keyPressEvent(e)

    def _download(self, mode):
        folder = ytdl.default_folder()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self.set_status(str(e))
            return
        cookies = self.cookies()

        def go():
            def make(_imp):
                return ytdl.gallery_command(self.url, folder, cookies, mode)
            j = _Job(self, make, photo=True, folder=folder)
            j.changed.connect(lambda jj: self.set_status(t("yt_photo_downloading", n=len(jj.paths))))
            j.done.connect(self._done)
            self.job = j
            self._sync()
            j.start()
        self.ensure_tool("gallery", go)

    def _done(self, j):
        self.job = None
        self._sync()
        if j.state != "done":
            hint = ytdl.error_hint(j.out)
            self.set_status(t("yt_photo_failed") + "\n" + (t(hint) + "\n" if hint else "") + ytdl.gallery_error(j.out))
            return
        paths = [f for f in j.paths if os.path.isfile(f)]
        music = [f for f in paths if f.lower().endswith(tuple("." + x for x in social.AUDIO_EXT))]
        self.set_status(t("pf_saved", n=len(paths), folder=j.folder))
        first = (music if not [f for f in paths if f not in music] else [f for f in paths if f not in music])
        if first:
            self.win.open_paths([first[0]])

    def closeEvent(self, e):
        self.closed = True
        self._closing = True
        if self.proc is not None:
            self.proc.kill()
        if self.job is not None:
            self.job.cancel()
        self.pool.clear()
        super().closeEvent(e)
