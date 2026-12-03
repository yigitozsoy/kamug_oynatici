"""Linkten aç girişi: site seçilip kullanıcı adı klavyeyle yazılır (YouTube kanalı, TikTok, Instagram, Pinterest,
Reddit) ya da link yapıştırılır. Panodaki link kendiliğinden açılmaz; yalnızca tek tıkla yapıştırma önerilir."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QVBoxLayout, QWidget)

from . import social, ytdl
from .config import prefs
from .i18n import t
from .widgets import ThemedDialog

SITES = ("link",) + social.USER_SITES
RECENT_MAX = 12


def add_recent(url):
    """Açılan profil "Son açılanlar"a (en yeni önde, tekrar yok)."""
    info = social.profile_info(url)
    if not info:
        return
    rec = [r for r in (prefs.get("link_recent", []) or []) if isinstance(r, list) and len(r) == 3]
    rec = [r for r in rec if r[2] != url and (r[0], r[1].lower()) != (info["site"], info["user"].lower())]
    prefs.set("link_recent", [[info["site"], info["user"], url]] + rec[:RECENT_MAX - 1])


class LinkDialog(ThemedDialog):
    def __init__(self, win):
        super().__init__(win, t("yt_open_link"))
        self.win = win
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.btns = {}
        for s in SITES:
            b = QPushButton(t("ln_link") if s == "link" else social.SITE_NAMES[s])
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, s=s: self.set_site(s))
            self.group.addButton(b)
            row.addWidget(b)
            self.btns[s] = b
        row.addStretch(1)
        lay.addLayout(row)

        self.ed = QLineEdit()
        self.ed.setMinimumHeight(38)
        self.ed.setClearButtonEnabled(True)
        self.ed.returnPressed.connect(self.accept_input)
        self.ed.textChanged.connect(lambda _t: self._err(""))
        lay.addWidget(self.ed)
        self.lbl_err = QLabel("")
        self.lbl_err.setObjectName("Secondary")
        self.lbl_err.setWordWrap(True)
        lay.addWidget(self.lbl_err)
        self.lbl_err.hide()

        # panodaki link: kendiliğinden açılmaz, tıklayınca kutuya yazılır
        self.clip = ytdl.find_url(QApplication.clipboard().text() or "")
        self.btn_paste = QPushButton()
        self.btn_paste.setObjectName("Pill")
        self.btn_paste.clicked.connect(self._paste)
        if self.clip:
            short = self.clip if len(self.clip) <= 60 else self.clip[:57] + "…"
            self.btn_paste.setText(t("ln_paste", url=short))
            self.btn_paste.setToolTip(self.clip)
        else:
            self.btn_paste.hide()
        prow = QHBoxLayout()
        prow.addWidget(self.btn_paste)
        prow.addStretch(1)
        lay.addLayout(prow)

        # son açılan profiller
        self.recent_box = QWidget()
        rlay = QVBoxLayout(self.recent_box)
        rlay.setContentsMargins(0, 6, 0, 0)
        rlay.setSpacing(6)
        hrow = QHBoxLayout()
        lbl = QLabel(t("ln_recent"))
        lbl.setObjectName("Secondary")
        hrow.addWidget(lbl)
        hrow.addStretch(1)
        clr = QPushButton(t("ln_clear"))
        clr.setObjectName("Chip")
        clr.clicked.connect(self._clear_recent)
        hrow.addWidget(clr)
        rlay.addLayout(hrow)
        self.flow_host = QWidget()
        self.flow = QGridLayout(self.flow_host)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(6)
        rlay.addWidget(self.flow_host)
        lay.addWidget(self.recent_box)
        self._fill_recent()

        lay.addStretch(1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton(t("cancel"))
        b_cancel.clicked.connect(self.reject)
        self.btn_go = QPushButton(t("pf_open"))
        self.btn_go.setObjectName("Primary")
        self.btn_go.setDefault(True)
        self.btn_go.clicked.connect(self.accept_input)
        btns.addWidget(b_cancel)
        btns.addWidget(self.btn_go)
        lay.addLayout(btns)

        site = prefs.get("link_site", "link")
        self.set_site(site if site in SITES else "link")

    # ------------------------------------------------------------------
    def set_site(self, site):
        self.site = site
        self.btns[site].setChecked(True)
        self.ed.setPlaceholderText(t("ln_ph_" + site))
        self._err("")
        self.ed.setFocus()

    def _err(self, text):
        self.lbl_err.setText(text)
        self.lbl_err.setVisible(bool(text))

    def _paste(self):
        self.set_site("link")
        self.ed.setText(self.clip)
        self.ed.setFocus()

    def _fill_recent(self):
        while self.flow.count():
            w = self.flow.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        rec = [r for r in (prefs.get("link_recent", []) or []) if isinstance(r, list) and len(r) == 3]
        for i, (site, user, url) in enumerate(rec):
            b = QPushButton(f"{social.SITE_NAMES.get(site, site)}  {user}")
            b.setObjectName("Chip")
            b.setToolTip(url)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, u=url: self._go(u))
            self.flow.addWidget(b, i // 3, i % 3)
        self.recent_box.setVisible(bool(rec))

    def _clear_recent(self):
        prefs.set("link_recent", [])
        self._fill_recent()

    def resolve(self):
        """Kutudaki yazı → açılacak link, ya da (None, hata anahtarı)."""
        text = self.ed.text().strip()
        if not text:
            return None, ""
        url = ytdl.find_url(text)          # hangi site seçili olursa olsun yapıştırılan link geçerli
        if url:
            return url, ""
        if self.site == "link":
            return None, "ln_bad_link"
        url = social.profile_url(self.site, text)
        return (url, "") if url else (None, "ln_bad_name")

    def accept_input(self):
        url, err = self.resolve()
        if not url:
            self._err(t(err) if err else "")
            return
        prefs.set("link_site", self.site)
        self._go(url)

    def _go(self, url):
        self.accept()
        self.win.open_link_dialog(url)
