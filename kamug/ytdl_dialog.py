"""Linkten indir penceresi. Üstte link çubuğu: link yapıştırıp Enter (ya da İndir) → indirme sırasına girer, kutu
boşalır, sıradaki yapıştırılır. "İndir ve aç" inince kamug'da açar, "İndirmeden izle" internetten oynatır.
Oynatma listesinde videolar tek tek seçilip sıraya eklenir. Pencere kapansa da sıra arka planda iner
(pencere tek örnek, window.open_link_dialog yeniden gösterir)."""
import html
import os
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, QPoint, QProcess, QProcessEnvironment, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                             QTableWidget, QTableWidgetItem, QToolButton, QToolTip, QVBoxLayout, QWidget)

from . import icons, theme as _theme, ytdl
from .config import prefs
from .i18n import t
from .theme import theme
from .widgets import ElidedLabel, ThemedDialog, ToggleSwitch

CONTENTS = ["both", "video", "audio"]
PARALLELS = (1, 2, 3)   # sırada aynı anda inen link sayısı seçenekleri
R = 8                   # pencerede bütün köşe yuvarlaklıkları
H = 34                  # düğme / kutu yüksekliği
H_BIG = 42              # link çubuğu ve İndir düğmesi
RUNNING = ("run", "merge", "retry", "scan")     # scan: yt-dlp siteyi tanımadı, sayfada video aranıyor
ACTIVE = ("wait",) + RUNNING


def _mb(b):
    if b is None:
        return "—"
    return f"{b / 1073741824:.2f} GB" if b >= 1073741824 else f"{b / 1048576:.1f} MB"


def _dur(sec):
    if not sec:
        return ""
    sec = int(sec)
    h, m, s = sec // 3600, sec // 60 % 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _process(parent):
    p = QProcess(parent)
    env = QProcessEnvironment.systemEnvironment()
    env.insert("PYTHONIOENCODING", "utf-8")
    p.setProcessEnvironment(env)
    p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    return p


class _Job(QObject):
    """Tek videonun indirilmesi (bir yt-dlp süreci). Bot korumasında bir kez tarayıcı gibi tekrar dener."""
    changed = pyqtSignal(object)
    done = pyqtSignal(object)

    def __init__(self, parent, make_cmd, row=None, index=0, photo=False, folder=None):
        super().__init__(parent)
        self.make_cmd = make_cmd        # impersonate -> komut
        self.photo = photo              # gallery-dl ile fotoğraf gönderisi (birden çok dosya)
        self.folder = folder
        self.paths = []
        self.started = 0.0
        self.row = row
        self.index = index
        self.impersonate = False
        self.frac = 0.0
        self.speed = None
        self.path = None
        self.title = ""                 # yt-dlp indirmeye başlarken yazar (sıradaki satırda gösterilir)
        self.thumb = ""                 # küçük resim adresi (yt-dlp yazar)
        self.got = self.total = None    # inen / toplam bayt
        self.url = ""
        self.batch = None               # birlikte eklenenler ({"open": bool, "jobs": [...]}); "İndir ve aç" için
        self.out = ""
        self.state = "wait"             # wait | run | merge | retry | done | fail | cancel
        self.proc = None

    def start(self):
        self.started = time.time()
        self.state = "run" if self.state != "retry" else "retry"
        self.out = ""
        p = _process(self)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(lambda code, _st: self._finished(code))
        p.errorOccurred.connect(self._error)
        self.proc = p
        cmd = self.make_cmd(self.impersonate)
        p.start(cmd[0], cmd[1:])
        self.changed.emit(self)

    def _read(self):
        if self.proc is None:
            return
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.out = (self.out + data)[-20000:]
        for line in data.splitlines():
            if self.photo:
                f = ytdl.parse_gallery_line(line)
                if f and f not in self.paths:
                    self.paths.append(f)
                continue
            b = ytdl.progress_bytes(line)
            if b is not None:
                self.got, self.total = b
            if line.startswith("kamug-thumb "):
                self.thumb = line[len("kamug-thumb "):].strip()
                continue
            r = ytdl.parse_line(line)
            if r is None:
                continue
            if r[0] == "progress" and r[1] is not None:
                self.frac, self.speed = r[1], r[2]
                self.state = "run"
            elif r[0] == "phase":
                self.state = "merge"
            elif r[0] == "title":
                self.title = r[1]
            elif r[0] == "file" and (self.path is None or not os.path.exists(self.path)):
                self.path = r[1]
        self.changed.emit(self)

    def _error(self, err):
        if err == QProcess.ProcessError.FailedToStart and self.proc is not None:
            self.proc = None
            self.state = "fail"
            self.out += "\ngallery-dl" if self.photo else "\nyt-dlp"
            self.done.emit(self)

    def _finished(self, code):
        if self.proc is None:
            return
        self._read()
        self.proc = None
        if self.photo:
            self.paths = [f for f in self.paths if os.path.isfile(f)]
            if not self.paths:
                self._scan_new()
            # açılacak dosya: fotoğraf / video (TikTok slaytının müziği değil)
            media = [f for f in self.paths if not f.lower().endswith((".mp3", ".m4a", ".aac", ".ogg", ".opus"))]
            self.path = (media or self.paths or [None])[0]
        if self.path and os.path.exists(self.path):       # altyazı inmese de (--ignore-errors) video indiyse tamam
            self.state, self.frac = "done", 1.0
        elif not self.photo and not self.impersonate and ytdl.blocked(self.out):
            self.impersonate = True                         # site bot korumasıyla reddetti
            self.state = "retry"
            self.start()
            return
        else:
            self.state = "fail"
        self.changed.emit(self)
        self.done.emit(self)

    def _scan_new(self):
        """Yedek: çıktıda yol yoksa klasörde bu indirme sırasında oluşan dosyalar."""
        try:
            names = os.listdir(self.folder or "")
        except OSError:
            return
        new = [os.path.join(self.folder, n) for n in names if not n.endswith((".part", ".tmp"))]
        new = [f for f in new if os.path.isfile(f) and os.path.getmtime(f) >= self.started - 2]
        self.paths = sorted(new)

    def cancel(self):
        if self.proc is not None:
            p, self.proc = self.proc, None
            p.kill()
            p.waitForFinished(2000)
        if self.state not in ("done", "fail"):
            self.state = "cancel"


# ---------------------------------------------------------------------- görünüm
def _chevron(color):
    """Açılır kutu oku: stil sayfası resim dosyası ister → temanın renginde PNG (önbellekte bir kez çizilir)."""
    from .config import DATA_DIR
    path = os.path.join(DATA_DIR, "ui", f"expand_{color.strip('#')}.png")
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            icons.icon("expand_more", color, 32).pixmap(32, 32).save(path)
        except Exception:
            return ""
    return path.replace("\\", "/")


def _style():
    """Pencerenin kendi stil sayfası: tek köşe yuvarlaklığı (R), tek yükseklik (H), kenarlıksız dolu kutular."""
    c = _theme.pal()
    dark = _theme.current_name() == "dark"
    bg = c["bg"]
    field = _theme._shade(bg, 0.085) if dark else _theme._shade(bg, -0.045)
    hover = _theme._shade(bg, 0.15) if dark else _theme._shade(bg, -0.09)
    track = _theme._shade(bg, 0.2) if dark else _theme._shade(bg, -0.12)
    card_hover = _theme._shade(bg, 0.11) if dark else _theme._shade(bg, -0.065)
    chev = _chevron(c["text2"])
    arrow = f"image: url({chev}); width: 14px; height: 14px;" if chev else ""
    return f"""
QDialog#DownloadDialog {{ background: {bg}; }}
#DownloadDialog QLabel {{ font-size: 13px; color: {c['text']}; }}
#DownloadDialog QLabel#Muted {{ color: {c['text2']}; font-size: 12px; }}
#DownloadDialog QLabel#Head {{ font-size: 14px; font-weight: 600; }}
#DownloadDialog QLabel#RowTitle {{ font-size: 13px; font-weight: 500; }}
#DownloadDialog QLabel#Empty {{ color: {c['text3']}; font-size: 13px; }}
#DownloadDialog QLineEdit, #DownloadDialog QComboBox {{
    background: {field}; color: {c['text']}; border: 1px solid transparent; border-radius: {R}px;
    padding: 0px 10px; min-height: {H - 2}px; max-height: {H - 2}px; font-size: 13px;
    selection-background-color: {c['selected']};
}}
#DownloadDialog QLineEdit#LinkBar {{
    min-height: {H_BIG - 2}px; max-height: {H_BIG - 2}px; padding: 0px 14px; font-size: 14px;
}}
#DownloadDialog QLineEdit:focus, #DownloadDialog QComboBox:focus {{ border: 1px solid {c['text3']}; }}
#DownloadDialog QComboBox:hover {{ background: {hover}; }}
#DownloadDialog QComboBox {{ padding-right: 28px; }}
#DownloadDialog QComboBox::drop-down {{ border: none; width: 28px; subcontrol-position: center right; }}
#DownloadDialog QComboBox::down-arrow {{ {arrow} }}
#DownloadDialog QComboBox QAbstractItemView {{
    background: {c['card']}; border: 1px solid {c['divider']}; border-radius: {R}px; padding: 4px;
    selection-background-color: {hover}; selection-color: {c['text']}; outline: none;
}}
#DownloadDialog QPushButton {{
    background: {field}; color: {c['text']}; border: none; border-radius: {R}px; padding: 0px 14px;
    min-height: {H}px; max-height: {H}px; font-size: 13px; font-weight: 500;
}}
#DownloadDialog QPushButton:hover {{ background: {hover}; }}
#DownloadDialog QPushButton:disabled {{ color: {c['text3']}; }}
#DownloadDialog QPushButton#Primary {{ background: {c['button_bg']}; color: {c['button_fg']}; font-weight: 600; }}
#DownloadDialog QPushButton#Primary:hover {{ background: {'#d9d9d9' if dark else '#272727'}; }}
#DownloadDialog QPushButton#Primary:disabled {{ background: {field}; color: {c['text3']}; }}
#DownloadDialog QPushButton#Big {{
    background: {c['button_bg']}; color: {c['button_fg']}; font-weight: 600;
    min-height: {H_BIG}px; max-height: {H_BIG}px; padding: 0px 24px; font-size: 14px;
}}
#DownloadDialog QPushButton#Big:hover {{ background: {'#d9d9d9' if dark else '#272727'}; }}
#DownloadDialog QPushButton#Big:disabled {{ background: {field}; color: {c['text3']}; }}
#DownloadDialog QPushButton#Ghost {{ background: transparent; color: {c['text2']}; padding: 0px 10px; }}
#DownloadDialog QPushButton#Ghost:hover {{ background: {field}; color: {c['text']}; }}
#DownloadDialog QPushButton#Ghost:disabled {{ color: {c['text3']}; }}
#DownloadDialog QToolButton {{ background: transparent; border: none; border-radius: {R}px; }}
#DownloadDialog QToolButton:hover {{ background: {hover}; }}
#DownloadDialog QToolButton#Info:hover {{ background: transparent; }}
#DownloadDialog QFrame#Card {{ background: {field}; border-radius: {R}px; }}
#DownloadDialog QFrame#Card:hover {{ background: {card_hover}; }}
#DownloadDialog QScrollArea {{ background: transparent; border: none; }}
#DownloadDialog QWidget#QueueBox {{ background: transparent; }}
#DownloadDialog QTableWidget {{
    background: {field}; border: none; border-radius: {R}px; gridline-color: transparent; outline: none;
    padding: 4px;
}}
#DownloadDialog QTableWidget::item {{ padding: 2px 6px; border: none; }}
#DownloadDialog QHeaderView::section {{
    background: transparent; color: {c['text2']}; border: none; padding: 6px; font-size: 12px; font-weight: 500;
}}
#DownloadDialog QTableCornerButton::section {{ background: transparent; border: none; }}
#DownloadDialog QProgressBar {{
    background: {track}; border: none; border-radius: 2px; min-height: 4px; max-height: 4px;
}}
#DownloadDialog QProgressBar::chunk {{ background: {c['text']}; border-radius: 2px; }}
"""


def _rounded(pm, w, h, radius=R):
    """Resmi w×h kutuyu dolduracak şekilde kırpıp köşelerini yuvarlar."""
    out = QPixmap(w, h)
    out.fill(Qt.GlobalColor.transparent)
    if pm is None or pm.isNull():
        return out
    sc = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(int((w - sc.width()) / 2), int((h - sc.height()) / 2), sc)
    p.end()
    return out


def _placeholder(name, w, h):
    """Küçük resim yokken: yuvarlak köşeli kutuda tür simgesi."""
    out = QPixmap(w, h)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    bg = _theme.pal()["bg"]
    dark = _theme.current_name() == "dark"
    p.setBrush(QColor(_theme._shade(bg, 0.17) if dark else _theme._shade(bg, -0.1)))
    p.drawRoundedRect(QRectF(0, 0, w, h), R, R)
    ic = icons.icon(name, _theme.color("text3"), 20).pixmap(20, 20)
    p.drawPixmap(int((w - 20) / 2), int((h - 20) / 2), ic)
    p.end()
    return out


class InfoDot(QToolButton):
    """(i) düğmesi: üstüne gelince (ya da tıklayınca) açıklama hemen görünür."""

    def __init__(self, text="", parent=None, size=22, icon_size=16):
        super().__init__(parent)
        self.setObjectName("Info")
        self.setFixedSize(size, size)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        theme.icon(self, "info", "text2", icon_size)
        self.set_text(text)

    def set_text(self, text):
        self._text = text or ""
        # <p>: Qt zengin metin sayıp satırları kaydırır (uzun açıklama tek satırda ekranı geçmesin)
        self._html = "<p>" + html.escape(self._text).replace("\n", "<br>") + "</p>"
        self.setToolTip(self._html if self._text else "")

    def _show(self):
        if self._text:
            QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() + 4)), self._html, self)

    def enterEvent(self, e):
        self._show()
        super().enterEvent(e)

    def mousePressEvent(self, e):
        self._show()


class _Switch(QWidget):
    """Açma/kapama anahtarı + yazı (yazıya tıklamak da değiştirir)."""
    toggled = pyqtSignal(bool)

    def __init__(self, text, checked=False, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.sw = ToggleSwitch(checked)
        self.sw.toggled.connect(self.toggled)
        self.lbl = QLabel(text)
        lay.addWidget(self.sw)
        lay.addWidget(self.lbl)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self):
        return self.sw.isChecked()

    def setChecked(self, on, emit=True):
        self.sw.setChecked(on, emit)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.sw.setChecked(not self.sw.isChecked())


def _row_button(name, tip, slot):
    b = QToolButton()
    b.setFixedSize(30, 30)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setToolTip(tip)
    theme.icon(b, name, "text2", 18)
    b.clicked.connect(slot)
    return b


def _pct(frac):
    p = int((frac or 0) * 100)
    return f"%{p}" if prefs.get("language", "tr") == "tr" else f"{p}%"


class _QueueRow(QFrame):
    """Sıradaki bir link: küçük resim, ad, durum satırı, ince ilerleme çubuğu, işlemler."""
    TW, TH = 72, 40

    def __init__(self, dlg, job):
        super().__init__()
        self.dlg = dlg
        self.job = job
        self._shown = None              # şu an gösterilen küçük resmin kaynağı (adres / dosya / simge adı)
        self.setObjectName("Card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 8, 8)
        lay.setSpacing(12)
        self.thumb = QLabel()
        self.thumb.setFixedSize(self.TW, self.TH)
        lay.addWidget(self.thumb)
        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(3)
        self.title = ElidedLabel("")
        self.title.setObjectName("RowTitle")
        mid.addWidget(self.title)
        srow = QHBoxLayout()
        srow.setContentsMargins(0, 0, 0, 0)
        srow.setSpacing(4)
        self.sub = ElidedLabel("")
        self.sub.setObjectName("Muted")
        srow.addWidget(self.sub, 1)
        self.info = InfoDot(size=18, icon_size=14)
        self.info.hide()
        srow.addWidget(self.info)
        mid.addLayout(srow)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        sp = self.bar.sizePolicy()
        sp.setRetainSizeWhenHidden(True)  # çubuk gizlenince satır zıplamasın
        self.bar.setSizePolicy(sp)
        mid.addWidget(self.bar)
        lay.addLayout(mid, 1)
        self.b_open = _row_button("play", t("yt_q_open"), lambda: dlg._queue_open(self.job))
        self.b_folder = _row_button("folder_open", t("yt_q_reveal"), lambda: dlg._queue_reveal(self.job))
        self.b_retry = _row_button("replay", t("yt_q_retry"), lambda: dlg._queue_retry(self.job))
        self.b_close = _row_button("close", t("yt_q_cancel"), lambda: dlg._queue_close(self.job))
        for b in (self.b_open, self.b_folder, self.b_retry, self.b_close):
            lay.addWidget(b)
        self.setFixedHeight(self.TH + 18)
        self.refresh()

    def mouseDoubleClickEvent(self, e):
        self.dlg._queue_open(self.job)

    def refresh(self):
        j = self.job
        active = j.state in ACTIVE
        name = j.title or (os.path.basename(j.path) if j.path else "") or j.url
        self.title.setText(name)
        self.title.setToolTip(j.url)
        st, err = j.state, ""
        if st == "wait":
            sub = t("yt_state_wait")
        elif st == "run":
            if j.photo:
                sub = t("yt_photo_downloading", n=len(j.paths))
            else:
                parts = [_pct(j.frac)]
                if j.total:
                    parts.append(f"{_mb(j.got or 0)} / {_mb(j.total)}")
                if j.speed:
                    parts.append(f"{_mb(j.speed)}/s")
                sub = "  ·  ".join(parts)
        elif st == "merge":
            sub = t("yt_state_merge")
        elif st == "retry":
            sub = t("yt_retry_protected")
        elif st == "scan":
            sub = t("yt_state_scan")
        elif st == "done":
            sub = t("yt_state_done")
            if j.photo and len(j.paths) > 1:
                sub += "  ·  " + t("pf_n_photos", n=len(j.paths))
            elif j.path and os.path.exists(j.path):
                sub += "  ·  " + _mb(os.path.getsize(j.path))
        elif st == "fail":
            hint = ytdl.error_hint(j.out)
            sub = t(hint) if hint else t("yt_q_failed")
            err = (ytdl.gallery_error(j.out) if j.photo else ytdl.last_error(j.out)) or ""
            if hint:
                err = t(hint) + ("\n\n" + err if err else "")
        else:
            sub = t("yt_state_cancel")
        self.sub.setText(sub)
        self.info.set_text(err)
        self.info.setVisible(bool(err))
        self.bar.setVisible(st in RUNNING and not j.photo)
        if st in ("merge", "scan") or (st in ("run", "retry") and not j.frac):
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int((j.frac or 0) * 1000))
        ok = st == "done" and bool(j.path) and os.path.exists(j.path)
        self.b_open.setVisible(ok)
        self.b_folder.setVisible(ok)
        self.b_retry.setVisible(st in ("fail", "cancel"))
        self.b_close.setToolTip(t("yt_q_cancel") if active else t("yt_q_remove"))
        self.update_thumb()

    def update_thumb(self):
        """Sıra: internetteki küçük resim (yt-dlp verdiyse) → inen fotoğrafın kendisi → tür simgesi."""
        j = self.job
        if j.thumb:
            if self._shown == j.thumb:
                return
            import hashlib
            key = hashlib.md5(("dl|" + j.thumb).encode("utf-8")).hexdigest()
            pm = self.dlg._thumb_loader().get(key, j.thumb)
            if pm is not None and not pm.isNull():
                self._shown = j.thumb
                self.thumb.setPixmap(_rounded(pm, self.TW, self.TH))
                return
        if j.photo and j.state == "done" and j.path:
            if self._shown == j.path:
                return
            img = QImage(j.path)
            if not img.isNull():
                self._shown = j.path
                pm = QPixmap.fromImage(img.scaledToWidth(160, Qt.TransformationMode.SmoothTransformation))
                self.thumb.setPixmap(_rounded(pm, self.TW, self.TH))
                return
        audio = (j.path or "").lower().endswith((".m4a", ".mp3", ".opus", ".ogg", ".aac"))
        name = "image" if j.photo else ("music" if audio else "movie")
        if self._shown in (None, "image", "music", "movie") and self._shown != name:
            self._shown = name
            self.thumb.setPixmap(_placeholder(name, self.TW, self.TH))


class DownloadDialog(ThemedDialog):
    _install_progress = pyqtSignal(int, int)
    _install_done = pyqtSignal(str)          # "" = başarılı, yoksa hata metni

    COL_CHK, COL_NUM, COL_TITLE, COL_DUR, COL_SIZE = range(5)

    def __init__(self, win, url=""):
        super().__init__(win, t("yt_title"))
        self.setObjectName("DownloadDialog")
        self.win = win
        self.info_proc = None
        self.info_buf = ""
        self.info_all = ""
        self.entries = []               # liste videoları: {index, id, duration, size, url, title, ...}
        self.single = None              # tek video bilgisi
        self.playlist_title = ""
        self.list_mode = False
        self.queue = []                 # indirme sırası (_Job)
        self._round = 0                 # sıra boşken eklenenler yeni tur: başlıktaki yüzde o turun işleri
        self.rows = {}                  # _Job -> _QueueRow
        self._installing = False
        self._cancel_install = False
        self._after_tool = None
        self._update_checked = False
        self._sizes_pending = False
        self._thumbs = None
        self.setMinimumSize(640, 540)
        theme.bind(self, lambda d: d.setStyleSheet(_style()))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 16)
        lay.setSpacing(12)

        # ---- link çubuğu: yapıştır, Enter
        top = QHBoxLayout()
        top.setSpacing(8)
        self.ed_url = QLineEdit(url)
        self.ed_url.setObjectName("LinkBar")
        self.ed_url.setPlaceholderText(t("yt_link_ph"))
        self.ed_url.setClearButtonEnabled(True)
        self.ed_url.textChanged.connect(self._url_changed)
        self.ed_url.returnPressed.connect(self._enter)
        top.addWidget(self.ed_url, 1)
        self.btn_dl = QPushButton(t("yt_download_only"))
        self.btn_dl.setObjectName("Big")
        self.btn_dl.setToolTip(t("yt_download_only_tip"))
        self.btn_dl.clicked.connect(self._download_only)
        top.addWidget(self.btn_dl)
        lay.addLayout(top)

        # ---- link bilgisi + diğer işlemler (yalnızca kutuda link varken)
        self.info_row = QWidget()
        irow = QHBoxLayout(self.info_row)
        irow.setContentsMargins(4, 0, 0, 0)
        irow.setSpacing(8)
        self.lbl_info = ElidedLabel("")
        self.lbl_info.setObjectName("Muted")
        irow.addWidget(self.lbl_info, 1)
        self.chk_list = _Switch(t("yt_playlist"))
        self.chk_list.toggled.connect(lambda _on: self._fetch_info())
        irow.addWidget(self.chk_list)
        self.btn_watch = QPushButton(t("yt_watch"))
        self.btn_watch.setObjectName("Ghost")
        self.btn_watch.setToolTip(t("yt_watch_tip"))
        self.btn_watch.clicked.connect(self._watch)
        irow.addWidget(self.btn_watch)
        self.btn_go = QPushButton(t("yt_download"))
        self.btn_go.setObjectName("Ghost")
        self.btn_go.clicked.connect(lambda: self._start(True))
        irow.addWidget(self.btn_go)
        lay.addWidget(self.info_row)

        # ---- ayarlar: içerik, kalite, altyazı · oturum (i)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        self.cmb_content = QComboBox()
        for c in CONTENTS:
            self.cmb_content.addItem(t("yt_content_" + c), c)
        qpref = prefs.get("yt_quality", "best")
        cpref = "audio" if qpref == "audio" else prefs.get("yt_content", "both")
        self.cmb_content.setCurrentIndex(max(0, self.cmb_content.findData(cpref)))
        self.cmb_content.setToolTip(t("yt_content"))
        srow.addWidget(self.cmb_content)
        self.cmb_q = QComboBox()
        for q in ytdl.QUALITIES:
            self.cmb_q.addItem(t("yt_q_" + q), q)
        self.cmb_q.setCurrentIndex(max(0, self.cmb_q.findData(qpref)))
        self.cmb_q.setToolTip(t("yt_quality"))
        srow.addWidget(self.cmb_q)
        srow.addSpacing(6)
        self.chk_subs = _Switch(t("yt_subs_short"), bool(prefs.get("yt_subs", True)))
        self.chk_subs.setToolTip(t("yt_subs"))
        srow.addWidget(self.chk_subs)
        srow.addStretch(1)
        self.cmb_c = QComboBox()
        self.cmb_c.addItem(t("yt_login_none_short"), "")
        for b in ytdl.BROWSERS:
            self.cmb_c.addItem(t("yt_login_browser", b=b.capitalize()), b)
        self.cmb_c.addItem(t("yt_login_file"), "file")
        cur = prefs.get("yt_cookies", "") or ""
        if cur.lower().endswith(".txt"):
            self.cmb_c.insertItem(self.cmb_c.count() - 1, os.path.basename(cur), cur)
        self.cmb_c.setCurrentIndex(max(0, self.cmb_c.findData(cur)))
        self._cookie_idx = self.cmb_c.currentIndex()
        self.cmb_c.currentIndexChanged.connect(self._cookie_changed)
        self.cmb_c.setToolTip(t("yt_login"))
        srow.addWidget(self.cmb_c)
        srow.addWidget(InfoDot(t("yt_login_desc")))
        lay.addLayout(srow)
        self.cmb_q.currentIndexChanged.connect(self._format_changed)
        self.cmb_content.currentIndexChanged.connect(self._format_changed)

        # ---- klasör
        frow = QHBoxLayout()
        frow.setSpacing(8)
        self.ficon = QLabel()
        self.ficon.setFixedSize(22, 22)
        theme.bind(self.ficon, lambda w: w.setPixmap(icons.icon("folder", _theme.color("text2"), 18).pixmap(18, 18)))
        frow.addWidget(self.ficon)
        self.lbl_folder = ElidedLabel(ytdl.default_folder())
        self.lbl_folder.setObjectName("Muted")
        self.lbl_folder.setToolTip(t("yt_folder"))
        frow.addWidget(self.lbl_folder, 1)
        self.btn_folder = QPushButton(t("change"))
        self.btn_folder.setObjectName("Ghost")
        self.btn_folder.clicked.connect(self._pick_folder)
        frow.addWidget(self.btn_folder)
        self.btn_open_folder = QPushButton(t("pf_open_folder"))
        self.btn_open_folder.setObjectName("Ghost")
        self.btn_open_folder.clicked.connect(self._open_folder)
        frow.addWidget(self.btn_open_folder)
        lay.addLayout(frow)

        # ---- oynatma listesi (seç, sonra sıraya ekle)
        self.tb = QTableWidget(0, 5)
        self.tb.setHorizontalHeaderLabels(["", "#", t("yt_col_title"), t("yt_col_duration"), t("yt_col_size")])
        self.tb.verticalHeader().hide()
        self.tb.setShowGrid(False)
        self.tb.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tb.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tb.setWordWrap(False)
        h = self.tb.horizontalHeader()
        for c in range(5):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch if c == self.COL_TITLE
                                   else QHeaderView.ResizeMode.ResizeToContents)
        self.tb.itemChanged.connect(self._item_changed)
        self.tb.cellClicked.connect(self._cell_clicked)
        self.tb.setMinimumHeight(200)
        lay.addWidget(self.tb, 2)
        self.list_bar = QWidget()
        lrow = QHBoxLayout(self.list_bar)
        lrow.setContentsMargins(0, 0, 0, 0)
        lrow.setSpacing(8)
        self.btn_all = QPushButton(t("yt_select_all"))
        self.btn_all.setObjectName("Ghost")
        self.btn_all.clicked.connect(lambda: self._check_all(True))
        self.btn_none = QPushButton(t("yt_select_none"))
        self.btn_none.setObjectName("Ghost")
        self.btn_none.clicked.connect(lambda: self._check_all(False))
        lrow.addWidget(self.btn_all)
        lrow.addWidget(self.btn_none)
        self.lbl_sum = QLabel("")
        self.lbl_sum.setObjectName("Muted")
        lrow.addWidget(self.lbl_sum, 1)
        lay.addWidget(self.list_bar)
        self._list_widgets = (self.tb, self.list_bar)

        # ---- indirme sırası
        qhead = QHBoxLayout()
        qhead.setSpacing(8)
        lbl = QLabel(t("yt_queue"))
        lbl.setObjectName("Head")
        qhead.addWidget(lbl)
        self.lbl_qcount = QLabel("")
        self.lbl_qcount.setObjectName("Muted")
        qhead.addWidget(self.lbl_qcount)
        qhead.addStretch(1)
        self.btn_stop_all = QPushButton(t("yt_q_stop_all"))
        self.btn_stop_all.setObjectName("Ghost")
        self.btn_stop_all.clicked.connect(self._queue_stop_all)
        qhead.addWidget(self.btn_stop_all)
        self.btn_clear = QPushButton(t("yt_q_clear"))
        self.btn_clear.setObjectName("Ghost")
        self.btn_clear.clicked.connect(self._queue_clear)
        qhead.addWidget(self.btn_clear)
        self.cmb_par = QComboBox()
        for n in PARALLELS:
            self.cmb_par.addItem(t("yt_q_parallel", n=n), n)
        par = int(prefs.get("yt_parallel", 2) or 2)
        self.cmb_par.setCurrentIndex(max(0, self.cmb_par.findData(min(max(par, 1), PARALLELS[-1]))))
        self.cmb_par.setToolTip(t("yt_q_parallel_tip"))
        self.cmb_par.currentIndexChanged.connect(lambda _i: (prefs.set("yt_parallel", self.cmb_par.currentData()),
                                                             self._queue_pump()))
        qhead.addWidget(self.cmb_par)
        lay.addLayout(qhead)

        self.qscroll = QScrollArea()
        self.qscroll.setWidgetResizable(True)
        self.qscroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.qscroll.setMinimumHeight(170)
        self.qscroll.setFrameShape(QFrame.Shape.NoFrame)
        box = QWidget()
        box.setObjectName("QueueBox")
        self.qlay = QVBoxLayout(box)
        self.qlay.setContentsMargins(0, 0, 0, 0)
        self.qlay.setSpacing(6)
        self.lbl_empty = QLabel(t("yt_q_empty"))
        self.lbl_empty.setObjectName("Empty")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        self.lbl_empty.setMinimumHeight(140)
        self.qlay.addWidget(self.lbl_empty)
        self.qlay.addStretch(1)
        self.qscroll.setWidget(box)
        lay.addWidget(self.qscroll, 3)

        # ---- alt satır: durum, (i) not, Kapat
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)
        brow = QHBoxLayout()
        brow.setSpacing(8)
        self.lbl_status = ElidedLabel("")
        self.lbl_status.setObjectName("Muted")
        self.lbl_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        brow.addWidget(self.lbl_status, 1)
        brow.addWidget(InfoDot(t("yt_note")))
        self.btn_close = QPushButton(t("close"))
        self.btn_close.clicked.connect(self.close)
        brow.addWidget(self.btn_close)
        lay.addLayout(brow)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)      # Enter'ı link çubuğu karşılar (sıraya ekle), düğme değil
            b.setDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)

        self._install_progress.connect(self._on_install_progress)
        self._install_done.connect(self._on_install_done)
        self._info_timer = QTimer(self)
        self._info_timer.setSingleShot(True)
        self._info_timer.setInterval(500)
        self._info_timer.timeout.connect(self._fetch_info)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown)
        self._show_list(False)
        self.chk_list.setChecked(ytdl.playlist_only(url), emit=False)
        if not ytdl.installed():
            self._status(t("yt_first_time"))
        self._queue_ui()
        self._url_changed()
        self.resize(720, 660)

    # ------------------------------------------------------------------ yardımcılar
    def _url(self):
        return ytdl.find_url(self.ed_url.text())

    def _content(self):
        return self.cmb_content.currentData()

    def _status(self, text):
        self.lbl_status.setText(text)
        self.lbl_status.setToolTip(text)

    def _show_list(self, on):
        self.list_mode = on
        for w in self._list_widgets:
            w.setVisible(on)
        if on and self.height() < 780:
            self.resize(self.width(), 780)

    def _thumb_loader(self):
        if self._thumbs is None:
            from .profile_dialog import ThumbLoader
            self._thumbs = ThumbLoader(self)
            self._thumbs.changed.connect(lambda: [r.update_thumb() for r in self.rows.values()])
        return self._thumbs

    def showEvent(self, e):
        super().showEvent(e)
        self.ed_url.setFocus()

    def _sync_controls(self):
        busy = self._installing
        url = self._url()
        from . import social
        profile = bool(url) and social.profile_info(url) is not None
        other = profile or (bool(url) and ytdl.photo_first(url))
        audio = self._content() == "audio"
        self.cmb_q.setVisible(not audio)
        self.chk_subs.setVisible(not audio)
        self.chk_list.setVisible(ytdl.is_playlist(url))
        self.info_row.setVisible(bool(url))
        ok = url is not None and not busy
        if self.list_mode:
            ok = ok and (not self.entries or bool(self._selected()))
        self.btn_dl.setEnabled(ok and not profile)
        self.btn_go.setEnabled(ok)
        self.btn_go.setText(t("pf_open") if other else t("yt_download"))
        self.btn_watch.setVisible(bool(url) and not self.list_mode and not other and not ytdl.playlist_only(url))
        self.btn_watch.setEnabled(not busy)
        self.bar.setVisible(busy)

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, t("yt_folder"), ytdl.default_folder())
        if d:
            prefs.set("yt_folder", d)
            self.lbl_folder.setText(d)

    def _open_folder(self):
        f = self.lbl_folder.text()
        try:
            os.makedirs(f, exist_ok=True)
            os.startfile(f)
        except OSError:
            pass

    def _cookie_changed(self, i):
        if self.cmb_c.itemData(i) == "file":
            path, _ = QFileDialog.getOpenFileName(self, t("yt_login_file"), os.path.expanduser("~"),
                                                  "cookies.txt (*.txt)")
            self.cmb_c.blockSignals(True)
            if path:
                j = self.cmb_c.findData(path)
                if j < 0:
                    self.cmb_c.insertItem(self.cmb_c.count() - 1, os.path.basename(path), path)
                    j = self.cmb_c.findData(path)
                self.cmb_c.setCurrentIndex(j)
            else:
                self.cmb_c.setCurrentIndex(self._cookie_idx)
            self.cmb_c.blockSignals(False)
        self._cookie_idx = self.cmb_c.currentIndex()
        self._fetch_info()

    def _save_prefs(self):
        prefs.set("yt_quality", self.cmb_q.currentData())
        prefs.set("yt_content", self._content())
        prefs.set("yt_subs", self.chk_subs.isChecked())
        prefs.set("yt_cookies", self.cmb_c.currentData() or "")
        prefs.set("yt_parallel", self.cmb_par.currentData())

    # ------------------------------------------------------------------ bilgi (indirmeden)
    def _url_changed(self):
        if not ytdl.is_playlist(self._url()):
            self.chk_list.setChecked(False, emit=False)
        self._sync_controls()
        self._info_timer.start()

    def _format_changed(self):
        self._sync_controls()
        if self.list_mode and self.entries:
            self._fetch_sizes()
        elif not self.list_mode:
            self._fetch_info()

    def _want_list(self):
        url = self._url()
        return ytdl.is_playlist(url) and (ytdl.playlist_only(url) or self.chk_list.isChecked())

    def _stop_info(self):
        if self.info_proc is not None:
            p, self.info_proc = self.info_proc, None
            p.kill()
            p.waitForFinished(1000)

    def _run_info(self, cmd, on_entry, on_end=None):
        self._stop_info()
        self.info_buf = ""
        p = _process(self)

        self.info_all = ""

        def read():
            if self.info_proc is not p:
                return
            data = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
            self.info_all = (self.info_all + data)[-20000:]
            self.info_buf += data
            *lines, self.info_buf = self.info_buf.split("\n")
            for line in lines:
                e = ytdl.parse_entry(line)
                if e:
                    on_entry(e)

        def fin(*_a):
            if self.info_proc is not p:
                return
            read()
            if self.info_buf:
                e = ytdl.parse_entry(self.info_buf)
                if e:
                    on_entry(e)
            self.info_proc = None
            if on_end:
                on_end()
        p.readyReadStandardOutput.connect(read)
        p.finished.connect(fin)
        self.info_proc = p
        p.start(cmd[0], cmd[1:])

    def _fetch_info(self):
        url = self._url()
        if not url:
            self._stop_info()           # sıraya eklenip boşalan kutunun eski bilgisi gelmesin
            self.lbl_info.setText("")
            self._show_list(False)
            return
        from . import cloud, social
        if cloud.site_of(url):
            self._show_list(False)
            self.lbl_info.setText(t("cl_is_cloud"))
            return
        if social.profile_info(url):
            self._show_list(False)
            self.lbl_info.setText(t("pf_is_profile"))
            return
        if ytdl.photo_first(url):
            self._show_list(False)
            self.lbl_info.setText(t("yt_info_photo"))
            return
        if not ytdl.installed():
            return                       # araç indirilince (İndir'e basınca) bilgi gelir
        if ytdl.needs_update_check() and not self._update_checked:
            self._update_checked = True
            p = _process(self)
            p.finished.connect(lambda *_a: (ytdl.mark_checked(), self._fetch_info()))
            p.errorOccurred.connect(lambda *_a: ytdl.mark_checked())
            self.lbl_info.setText(t("yt_info_loading"))
            cmd = ytdl.update_command()
            p.start(cmd[0], cmd[1:])
            return
        cookies = self.cmb_c.currentData() or ""
        self.lbl_info.setText(t("yt_info_loading"))
        if self._want_list():
            self._show_list(True)
            self.entries = []
            self.tb.setRowCount(0)
            self.playlist_title = ""
            self._run_info(ytdl.info_command(url, flat=True, playlist=True, cookies=cookies),
                           self._add_entry, self._list_loaded)
        else:
            self._show_list(False)
            self.single = None
            # "İndirmeden izle" için adresleri şimdiden al (basınca beklemeden açılsın)
            if hasattr(self.win, "prefetch_stream"):
                self.win.prefetch_stream(url, cookies="" if cookies == "file" else cookies)

            def got(e):
                self.single = e
                self._show_single()
            self._run_info(ytdl.info_command(url, playlist=False, quality=self.cmb_q.currentData(),
                                             content=self._content(), cookies=cookies),
                           got, self._single_end)

    def _single_end(self):
        if self.single is None:
            photo = ytdl.photo_first(self._url()) or ytdl.photo_candidate(self.info_all)
            self.lbl_info.setText(t("yt_info_photo") if photo else t("yt_info_none"))

    def _show_single(self):
        e = self.single
        parts = [e['title']]
        if e.get("duration"):
            parts.append(_dur(e["duration"]))
        if e.get("size"):
            parts.append("~" + _mb(e["size"]))
        self.lbl_info.setText("  ·  ".join(parts))

    def _add_entry(self, e):
        if not self.playlist_title and e.get("playlist"):
            self.playlist_title = e["playlist"]
        e["size"] = None                 # düz listede boyut yok; ikinci geçişte gelir
        e["state"] = ""
        self.entries.append(e)
        r = self.tb.rowCount()
        self.tb.blockSignals(True)
        self.tb.insertRow(r)
        chk = QTableWidgetItem()
        chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        chk.setCheckState(Qt.CheckState.Checked)
        self.tb.setItem(r, self.COL_CHK, chk)
        self.tb.setItem(r, self.COL_NUM, QTableWidgetItem(str(e["index"] or r + 1)))
        ti = QTableWidgetItem(e["title"])
        ti.setToolTip(e["title"])
        self.tb.setItem(r, self.COL_TITLE, ti)
        self.tb.setItem(r, self.COL_DUR, QTableWidgetItem(_dur(e.get("duration"))))
        self.tb.setItem(r, self.COL_SIZE, QTableWidgetItem("…"))
        self.tb.blockSignals(False)
        self._update_summary()

    def _list_loaded(self):
        if not self.entries:
            self.lbl_info.setText(t("yt_info_none"))
            return
        self._fetch_sizes()

    def _fetch_sizes(self):
        """İkinci geçiş: her videonun seçili kalite / içerikteki boyutu (satır satır gelir)."""
        url = self._url()
        if not url or not self.entries:
            return
        for r, e in enumerate(self.entries):
            e["size"] = None
            self.tb.item(r, self.COL_SIZE).setText("…")
        self._sizes_pending = True
        by_id = {e["id"]: r for r, e in enumerate(self.entries)}

        def got(e2):
            r = by_id.get(e2["id"])
            if r is None and 0 < e2["index"] <= len(self.entries):
                r = e2["index"] - 1
            if r is None:
                return
            self.entries[r]["size"] = e2.get("size")
            if e2.get("duration") and not self.entries[r].get("duration"):
                self.entries[r]["duration"] = e2["duration"]
                self.tb.item(r, self.COL_DUR).setText(_dur(e2["duration"]))
            self.tb.item(r, self.COL_SIZE).setText(_mb(e2.get("size")) if e2.get("size") else "?")
            self._update_summary()

        def end():
            self._sizes_pending = False
            for r, e in enumerate(self.entries):
                if e["size"] is None and self.tb.item(r, self.COL_SIZE).text() == "…":
                    self.tb.item(r, self.COL_SIZE).setText("?")
            self._update_summary()
        self._run_info(ytdl.info_command(url, playlist=True, quality=self.cmb_q.currentData(),
                                         content=self._content(), cookies=self.cmb_c.currentData() or ""),
                       got, end)

    # ------------------------------------------------------------------ liste seçimi
    def _selected(self):
        return [r for r in range(self.tb.rowCount())
                if self.tb.item(r, self.COL_CHK).checkState() == Qt.CheckState.Checked]

    def _check_all(self, on):
        self.tb.blockSignals(True)
        for r in range(self.tb.rowCount()):
            self.tb.item(r, self.COL_CHK).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tb.blockSignals(False)
        self._update_summary()

    def _item_changed(self, it):
        if it.column() == self.COL_CHK:
            self._update_summary()

    def _cell_clicked(self, r, c):
        if c != self.COL_CHK:   # satırın herhangi bir yerine tıklamak da işaretler
            it = self.tb.item(r, self.COL_CHK)
            it.setCheckState(Qt.CheckState.Unchecked if it.checkState() == Qt.CheckState.Checked
                             else Qt.CheckState.Checked)

    def _update_summary(self):
        sel = self._selected()
        total = sum(self.entries[r]["size"] or 0 for r in sel)
        unknown = sum(1 for r in sel if not self.entries[r]["size"])
        txt = t("yt_list_summary", sel=len(sel), n=len(self.entries), size=_mb(total) if total else "—")
        if unknown and self._sizes_pending:
            txt += "  ·  " + t("yt_sizes_pending", n=unknown)
        self.lbl_sum.setText(txt)
        name = self.playlist_title or t("yt_playlist_name")
        self.lbl_info.setText(f"{name}  ·  " + t("yt_n_videos", n=len(self.entries)))
        self._sync_controls()

    # ------------------------------------------------------------------ araç kurulumu
    def _ensure_tool(self, then, tool="yt-dlp"):
        if ytdl.installed(tool):
            then()
            return
        self._installing = True
        self._after_tool = then
        self._cancel_install = False
        self._sync_controls()
        self.bar.setRange(0, 0)
        self._installing_key = "yt_installing_photo" if tool == "gallery" else "yt_installing"
        self._status(t(self._installing_key))

        def work():
            try:
                ytdl.install(lambda a, b: self._install_progress.emit(a, b), lambda: self._cancel_install, tool)
                self._install_done.emit("")
            except InterruptedError:
                self._install_done.emit("cancel")
            except Exception as e:
                self._install_done.emit(str(e) or e.__class__.__name__)
        threading.Thread(target=work, daemon=True).start()

    def _on_install_progress(self, got, total):
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(got * 1000 / total))
            self._status(t(getattr(self, "_installing_key", "yt_installing")) + f"  {_mb(got)} / {_mb(total)}")

    def _on_install_done(self, err):
        self._installing = False
        self._sync_controls()
        if err:
            # araç inmedi: sırada bekleyenler "hata" olsun (sonsuza dek "Sırada" kalmasın; Tekrar dene ile yeniden)
            for j in self.queue:
                if j.state == "wait":
                    j.state = "fail"
                    j.out = "" if err == "cancel" else t("yt_install_failed") + "\n" + err
                    self.rows[j].refresh()
            self._after_tool = None
            self._status("" if err == "cancel" else t("yt_install_failed") + "  " + err)
            self._queue_ui()
            return
        self._status("")
        self._update_checked = True
        then, self._after_tool = self._after_tool, None
        if then:
            then()

    # ------------------------------------------------------------------ indirme
    def _enter(self):
        """Link çubuğunda Enter: link(ler) hemen sıraya girer; profil linki ızgarada açılır."""
        url = self._url()
        if not url or self._installing:
            return
        from . import cloud, social
        if social.profile_info(url) or cloud.site_of(url):
            self._start(True)
        else:
            self._download_only()

    def _download_only(self):
        """İndir (açmadan). Oynatma listesi gösteriliyorsa seçilenler, değilse kutudaki link(ler) sıraya girer."""
        from . import cloud
        if cloud.site_of(self._url()):
            self._start(False)
            return
        if self.list_mode or self._want_list():
            self._start(False)
            return
        self._enqueue(ytdl.find_urls(self.ed_url.text()))

    def _start(self, open_after=True):
        url = self._url()
        if not url:
            return
        self._save_prefs()
        from . import cloud, social
        if cloud.site_of(url) or social.profile_info(url) or (open_after and ytdl.photo_first(url)):
            self.accept()                      # bulut: dosya listesi; profil: ızgara; fotoğraf: önizleme penceresi
            self.win.open_link_dialog(url)
            return
        if self._want_list() or self.list_mode:
            if not ytdl.installed():
                def after():
                    self._fetch_info()           # önce listeyi göster, kullanıcı seçsin
                    self._status(t("yt_pick_then_download"))
                self._ensure_tool(after)
                return
            if not self.list_mode or not self.entries:
                self._fetch_info()
                return
            self._enqueue_list(open_after)
            return
        self._enqueue([url], open_after)

    def _watch(self):
        url = self._url()
        if not url:
            return
        from . import cloud
        if cloud.site_of(url):
            self._start(True)
            return
        self._save_prefs()
        cookies = self.cmb_c.currentData() or ""
        cookies = "" if cookies == "file" else cookies

        def go():
            self.accept()
            self.win.play_stream(url, cookies=cookies)
        self._ensure_tool(go)

    # ------------------------------------------------------------------ indirme sırası
    def _enqueue(self, urls, open_after=False):
        from . import cloud, social
        urls = [u for u in urls if u]
        if not urls:
            return
        for u in [u for u in urls if cloud.site_of(u)]:      # bulut linkleri kendi penceresinde seçilerek iner
            self.win.open_cloud(u)
            urls.remove(u)
        if not urls:
            self.ed_url.clear()
            return
        self._save_prefs()
        batch = {"open": open_after, "jobs": []}
        added = skipped = 0
        for url in urls:
            if social.profile_info(url) or ytdl.playlist_only(url):
                skipped += 1             # profil ızgarada, oynatma listesi listeden seçilerek iner
                continue
            if any(j.url == url and j.state in ACTIVE for j in self.queue):
                skipped += 1
                continue
            self._queue_job(url, photo=ytdl.photo_first(url), batch=batch)
            added += 1
        self.ed_url.clear()
        self.ed_url.setFocus()
        if added:
            self._queue_tools()
        else:
            self._status(t("yt_queue_skipped"))
        self._queue_ui()

    def _enqueue_list(self, open_after):
        """Oynatma listesinde seçilen videolar: liste adlı klasöre, "003 - Ad [id]" adıyla."""
        folder = os.path.join(self.lbl_folder.text(),
                              ytdl.safe_name(self.playlist_title or t("yt_playlist_name")))
        batch = {"open": open_after, "jobs": []}
        url = self._url()
        for r in self._selected():
            e = self.entries[r]
            vurl = e["url"] or (f"https://www.youtube.com/watch?v={e['id']}" if e["id"] else url)
            idx = e["index"] or r + 1
            self._queue_job(vurl, batch=batch, folder=folder, name=f"{idx:03d} - %(title).120B [%(id)s]",
                            title=e["title"], index=idx)
        self._stop_info()
        self.entries = []
        self.tb.setRowCount(0)
        self.ed_url.clear()
        self.ed_url.setFocus()
        self._show_list(False)
        self._queue_tools()
        self._queue_ui()

    def _queue_job(self, url, photo=False, batch=None, folder=None, name=None, title="", index=0, replace=None,
                   direct=None):
        """Sıraya bir iş ekler (ya da replace işinin yerine koyar). Ayarlar eklendiği andaki.
        direct: {"url", "title"} — sayfadan bulunan doğrudan video adresi (sayfa linki referer olur)."""
        from .thumbs import FFMPEG
        folder = folder or self.lbl_folder.text()
        quality, content = self.cmb_q.currentData(), self._content()
        subs, cookies = self.chk_subs.isChecked(), self.cmb_c.currentData() or ""
        if photo:
            def make(_imp):
                return ytdl.gallery_command(url, folder, cookies)
        elif direct:
            dname = ytdl.safe_name(direct.get("title") or "video", 150).replace("%", "%%")
            dext = "m4a" if content == "audio" else ytdl.direct_ext(direct["url"])

            def make(_imp):
                # korumalı site: baştan tarayıcı gibi; tek dosya ("b"), altyazı yok
                return ytdl.download_command(direct["url"], folder, quality, FFMPEG, subs=False, cookies=cookies,
                                             impersonate=True, content=content, name=dname, referer=url, fmt="b",
                                             ext=None if content == "audio" else dext)
        else:
            def make(imp):
                return ytdl.download_command(url, folder, quality, FFMPEG, subs=subs, cookies=cookies,
                                             impersonate=imp, content=content, name=name)
        j = _Job(self, make, photo=photo, folder=folder, index=index)
        j.url, j.title, j.batch = url, title, batch
        j.quality, j.direct, j.page_tried = quality, direct, bool(direct)
        if direct and direct.get("title"):
            j.title = direct["title"]
        j.changed.connect(self._queue_changed)
        j.done.connect(self._queue_done)
        if batch is not None:
            batch["jobs"].append(j)
        j.round = self._round
        if replace is not None:
            j.round = replace.round
            i = self.queue.index(replace)
            self.queue[i] = j
            if batch is not None and replace in batch["jobs"]:
                batch["jobs"].remove(replace)
            row = self.rows.pop(replace)
            j.title = j.title or replace.title
            j.thumb = replace.thumb
            row.job = j
            self.rows[j] = row
            row.refresh()
        else:
            if not self._queue_active():
                self._round += 1
            self.queue.append(j)
            row = _QueueRow(self, j)
            self.rows[j] = row
            self.qlay.insertWidget(self.qlay.count() - 1, row)
            QTimer.singleShot(0, lambda: self.qscroll.ensureWidgetVisible(row))
        return j

    def _queue_tools(self):
        """Gereken araçlar (yt-dlp, fotoğraf varsa gallery-dl) kurulu değilse önce iner, sonra sıra başlar."""
        if self._installing:
            return                      # kurulum bitince _after_tool yine buraya döner
        waiting = [j for j in self.queue if j.state == "wait"]
        if any(not j.photo for j in waiting) and not ytdl.installed():
            self._ensure_tool(self._queue_tools)
            return
        if any(j.photo for j in waiting) and not ytdl.installed("gallery"):
            self._ensure_tool(self._queue_tools, "gallery")
            return
        if any(j.photo for j in waiting) and ytdl.gallery_needs_update() and not getattr(self, "_gal_upd", None):
            p = self._gal_upd = _process(self)   # günde bir kez önce gallery-dl kendini günceller
            p.finished.connect(lambda *_a: self._queue_pump())
            p.errorOccurred.connect(lambda *_a: self._queue_pump())
            cmd = ytdl.gallery_update_command()
            p.start(cmd[0], cmd[1:])
            return
        self._queue_pump()

    def _queue_pump(self):
        upd = getattr(self, "_gal_upd", None)
        updating = upd is not None and upd.state() != QProcess.ProcessState.NotRunning
        limit = max(1, int(self.cmb_par.currentData() or 1))
        running = sum(1 for j in self.queue if j.state in RUNNING)
        for j in self.queue:
            if running >= limit:
                break
            if j.state != "wait" or (j.photo and updating):
                continue
            try:
                os.makedirs(j.folder, exist_ok=True)
            except OSError as e:
                j.state, j.out = "fail", str(e)
                self.rows[j].refresh()
                continue
            j.start()
            running += 1
        self._queue_ui()

    def _queue_changed(self, j):
        row = self.rows.get(j)
        if row is not None:
            row.refresh()
        self._queue_ui()

    def _queue_done(self, j):
        if j not in self.rows:
            return
        if j.state == "fail" and not j.photo and not j.page_tried and ytdl.unsupported(j.out):
            self._page_scan(j)           # site tanınmadı: sayfanın içindeki video adresini ara
            return
        if j.state == "fail" and not j.photo and ytdl.photo_candidate(j.out):
            # video yok: fotoğraf gönderisi olabilir → aynı satırda gallery-dl ile tekrar
            self._queue_job(j.url, photo=True, batch=j.batch, folder=j.folder, title=j.title, index=j.index,
                            replace=j)
            self._queue_tools()
            return
        self.rows[j].refresh()
        b = j.batch
        if b and b["open"] and not b.get("opened") and all(
                x.state in ("done", "fail", "cancel") for x in b["jobs"]):
            b["opened"] = True
            ok = sorted((x for x in b["jobs"] if x.state == "done" and x.path and os.path.exists(x.path)),
                        key=lambda x: x.index)
            if ok:
                self.win.open_paths([ok[0].path])
                if not self._queue_active():
                    self.accept()        # "İndir ve aç": iş bitti, pencere kapanır (sıra yine durur)
        self._queue_pump()

    def _page_scan(self, j):
        """Sayfayı yt-dlp ile (tarayıcı gibi) alır, içindeki video adresini bulur, aynı kartta doğrudan indirir."""
        import shutil
        import tempfile
        from .config import DATA_DIR
        j.page_tried = True
        j.state = "scan"
        self.rows[j].refresh()
        try:
            base = os.path.join(DATA_DIR, "pages")
            os.makedirs(base, exist_ok=True)
            tmp = tempfile.mkdtemp(prefix="page_", dir=base)
        except OSError as e:
            j.state, j.out = "fail", str(e)
            self.rows[j].refresh()
            self._queue_pump()
            return
        p = _process(self)
        p.setWorkingDirectory(tmp)
        done = []

        def fin(*_a):
            if done:
                return
            done.append(1)
            text = ""
            try:
                for n in os.listdir(tmp):
                    if n.endswith(".dump"):
                        with open(os.path.join(tmp, n), encoding="utf-8", errors="replace") as f:
                            text += f.read()
            except OSError:
                pass
            shutil.rmtree(tmp, ignore_errors=True)
            if j not in self.rows or j.state != "scan":
                return                   # bu arada iptal edildi / kaldırıldı
            title, cands = ytdl.scan_page(text)
            vurl = ytdl.pick_video(cands, j.quality)
            if not vurl:
                j.state = "fail"
                j.out += "\nERROR: " + t("yt_page_none")
                self.rows[j].refresh()
                self._queue_pump()
                return
            self._queue_job(j.url, batch=j.batch, folder=j.folder, title=j.title, index=j.index,
                            replace=j, direct={"url": vurl, "title": title or j.title})
            self._queue_pump()
        p.finished.connect(fin)
        p.errorOccurred.connect(lambda err: fin() if err == QProcess.ProcessError.FailedToStart else None)
        cmd = ytdl.page_command(j.url, self.cmb_c.currentData() or "")
        p.start(cmd[0], cmd[1:])

    def _queue_active(self):
        return any(j.state in ACTIVE for j in self.queue)

    def _queue_ui(self):
        """Başlık sayacı, boş durum, başlık düğmeleri ve alttaki özet."""
        n = len(self.queue)
        self.lbl_empty.setVisible(n == 0)
        c = {k: 0 for k in ("done", "run", "wait", "fail")}
        for j in self.queue:
            k = "run" if j.state in RUNNING else j.state
            if k in c:
                c[k] += 1
        self.lbl_qcount.setText(str(n) if n else "")
        self._report()
        self.btn_stop_all.setVisible(c["run"] + c["wait"] > 0)
        self.btn_clear.setVisible(n - c["run"] - c["wait"] > 0)
        if not n or self._installing:
            return
        txt = t("yt_queue_status", done=c["done"], run=c["run"], wait=c["wait"])
        if c["fail"]:
            txt += "  ·  " + t("yt_queue_failed", n=c["fail"])
        speed = sum(j.speed or 0 for j in self.queue if j.state == "run" and not j.photo)
        if speed:
            txt += f"  ·  {_mb(speed)}/s"
        self._status(txt)

    def _report(self):
        """Başlık çubuğundaki indirme göstergesi: bu turun toplam yüzdesi (pencere kapalıyken de)."""
        chip = getattr(getattr(self.win, "titlebar", None), "dl_chip", None)
        if chip is None:
            return
        jobs = [j for j in self.queue if getattr(j, "round", 0) == self._round]
        live = [j for j in jobs if j.state not in ("fail", "cancel")]
        frac = sum(1.0 if j.state == "done" else (j.frac or 0.0) for j in live) / len(live) if live else 0.0
        chip.set_progress(frac, sum(1 for j in jobs if j.state in ACTIVE),
                          sum(1 for j in jobs if j.state == "done"),
                          sum(1 for j in jobs if j.state == "fail"), len(jobs), len(self.queue))

    def _queue_open(self, j):
        if j.state == "done" and j.path and os.path.exists(j.path):
            self.win.open_paths([j.path])

    def _queue_reveal(self, j):
        if j.path and os.path.exists(j.path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(j.path)])

    def _queue_retry(self, j):
        if j.state not in ("fail", "cancel"):
            return
        if not self._queue_active():
            self._round += 1
        j.round = self._round
        if j.direct or j.page_tried:
            nj = self._queue_job(j.url, batch=j.batch, folder=j.folder, title="", index=j.index, replace=j)
            if nj.batch is not None:
                nj.batch["opened"] = False
            self._queue_tools()
            return
        j.state, j.frac, j.speed, j.got, j.total = "wait", 0.0, None, None, None
        j.impersonate, j.path, j.paths, j.out = False, None, [], ""
        if j.batch is not None:
            j.batch["opened"] = False
        self.rows[j].refresh()
        self._queue_tools()

    def _queue_close(self, j):
        """Sürüyorsa / bekliyorsa iptal; bittiyse listeden kaldır."""
        if j.state in ACTIVE:
            j.cancel()
            self.rows[j].refresh()
            self._queue_pump()
            return
        self._queue_remove(j)

    def _queue_remove(self, j):
        row = self.rows.pop(j, None)
        if row is not None:
            self.qlay.removeWidget(row)
            row.deleteLater()
        if j in self.queue:
            self.queue.remove(j)
        self._queue_ui()

    def _queue_clear(self):
        for j in [x for x in self.queue if x.state in ("done", "fail", "cancel")]:
            self._queue_remove(j)
        if not self.queue:
            self._status("")

    def _queue_stop_all(self):
        for j in self.queue:
            if j.state in ACTIVE:
                j.cancel()
                self.rows[j].refresh()
        self._queue_ui()

    # ------------------------------------------------------------------ kapanış
    def _shutdown(self):
        """Uygulama kapanırken: süren indirmeleri durdur (yarım süreç kalmasın)."""
        self._cancel_install = True
        self._stop_info()
        for j in self.queue:
            j.cancel()
        if self._thumbs is not None:
            self._thumbs.close()

    def _hide_window(self):
        """Pencere kapanınca sıra arka planda sürer (pencere tek örnek, yeniden açılınca görünür)."""
        self._stop_info()
        self._info_timer.stop()
        if self._queue_active():
            if hasattr(self.win, "osd"):
                self.win.osd(t("yt_bg_running"))
        elif self._installing:
            self._cancel_install = True

    def closeEvent(self, e):
        self._hide_window()
        super().closeEvent(e)

    def reject(self):
        self._hide_window()
        super().reject()
