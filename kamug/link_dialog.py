"""Linkten aç penceresi: solda sade boş alan / son açılanlar, sağda Düzenle kartı tarzında yüzen giriş paneli
ve siyah-beyaz platform simgeleri (YouTube, TikTok, Instagram, Pinterest, X, Reddit, bulut depolama)."""
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QVBoxLayout, QWidget)

from . import cloud, icons, social, ytdl
from .config import prefs
from .i18n import t
from .theme import theme, color
from .widgets import ThemedDialog, Divider

SITES = ("link",) + social.USER_SITES + ("cloud",)       # cloud: Google Drive, Mega… (yalnızca link)
SITE_ICONS = {
    "link": "link",
    "youtube": "brand_youtube",
    "tiktok": "brand_tiktok",
    "instagram": "brand_instagram",
    "pinterest": "brand_pinterest",
    "x": "brand_x",
    "twitter": "brand_x",
    "reddit": "brand_reddit",
    "cloud": "cloud",
    **{s: "cloud" for s in cloud.SITE_NAMES},
}
RECENT_MAX = 12


def site_name(site):
    return t("ln_link") if site == "link" else t("ln_cloud") if site == "cloud" else \
        social.SITE_NAMES.get(site) or cloud.SITE_NAMES.get(site, site)


def add_recent(url, named=None):
    """Açılan profil "Son açılanlar"a (en yeni önde, tekrar yok). named: (site, ad) bulut klasörü için."""
    info = {"site": named[0], "user": named[1]} if named else social.profile_info(url)
    if not info:
        return
    rec = [r for r in (prefs.get("link_recent", []) or []) if isinstance(r, list) and len(r) == 3]
    rec = [r for r in rec if r[2] != url and (r[0], r[1].lower()) != (info["site"], info["user"].lower())]
    prefs.set("link_recent", [[info["site"], info["user"], url]] + rec[:RECENT_MAX - 1])


class LinkDialog(ThemedDialog):
    """Solda sade boş alan / son açılanlar, sağda yüzen yuvarlak kartta siyah-beyaz simgeler ve işlemler."""

    def __init__(self, win):
        super().__init__(win, t("yt_open_link"))
        self.win = win
        self.resize(860, 520)
        self.setMinimumSize(720, 440)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- Sol: temiz boş sayfa / seçili platform önizlemesi + son açılanlar
        left = QWidget(self)
        left.setObjectName("MainArea")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        llay = QVBoxLayout(left)
        llay.setContentsMargins(28, 24, 20, 24)
        llay.setSpacing(12)

        llay.addStretch(2)
        self.hero_icon = QLabel(left)
        self.hero_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        llay.addWidget(self.hero_icon)
        self.hero_title = QLabel("", left)
        self.hero_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hero_title.setStyleSheet("font-size: 20px; font-weight: 600;")
        llay.addWidget(self.hero_title)
        self.hero_sub = QLabel("", left)
        self.hero_sub.setObjectName("Secondary")
        self.hero_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hero_sub.setWordWrap(True)
        llay.addWidget(self.hero_sub)
        llay.addStretch(1)

        # Son açılanlar (varsa sol altta temiz ızgara)
        self.recent_box = QWidget(left)
        rlay = QVBoxLayout(self.recent_box)
        rlay.setContentsMargins(0, 8, 0, 0)
        rlay.setSpacing(8)
        hrow = QHBoxLayout()
        lbl = QLabel(t("ln_recent"))
        lbl.setObjectName("Secondary")
        hrow.addWidget(lbl)
        hrow.addStretch(1)
        clr = QPushButton(t("ln_clear"))
        clr.setObjectName("Flat")
        clr.setFixedHeight(26)
        clr.clicked.connect(self._clear_recent)
        hrow.addWidget(clr)
        rlay.addLayout(hrow)
        self.flow_host = QWidget(self.recent_box)
        self.flow = QGridLayout(self.flow_host)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.flow.setSpacing(6)
        rlay.addWidget(self.flow_host)
        llay.addWidget(self.recent_box)
        llay.addStretch(1)
        root.addWidget(left, 1)

        # ---------------- Sağ: Düzenle paneli gibi yüzen #272727 yuvarlak kart
        right_wrap = QWidget(self)
        right_wrap.setObjectName("MainArea")
        right_wrap.setFixedWidth(360)
        rw = QVBoxLayout(right_wrap)
        rw.setContentsMargins(8, 12, 14, 14)
        rw.setSpacing(0)

        card = QWidget(right_wrap)
        card.setObjectName("EditCard")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rw.addWidget(card, 1)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        # Siyah-beyaz (tek renkli) platform simgeleri — yazı yok, yalnız simge + ipucu
        icon_row = QHBoxLayout()
        icon_row.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.btns = {}
        for s in SITES:
            b = QPushButton(card)
            b.setObjectName("RatioTile")
            b.setCheckable(True)
            b.setFixedSize(35, 36)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setToolTip(site_name(s))
            theme.icon(b, SITE_ICONS.get(s, "link"), "text", 19)
            b.clicked.connect(lambda _c=False, s=s: self.set_site(s))
            self.group.addButton(b)
            icon_row.addWidget(b)
            self.btns[s] = b
        icon_row.addStretch(1)
        lay.addLayout(icon_row)
        lay.addWidget(Divider())

        self.ed = QLineEdit(card)
        self.ed.setMinimumHeight(38)
        self.ed.setClearButtonEnabled(True)
        self.ed.returnPressed.connect(self.accept_input)
        self.ed.textChanged.connect(lambda _t: self._err(""))
        lay.addWidget(self.ed)

        self.lbl_err = QLabel("", card)
        self.lbl_err.setObjectName("Secondary")
        self.lbl_err.setWordWrap(True)
        lay.addWidget(self.lbl_err)
        self.lbl_err.hide()

        # Panodaki link: tek tıkla kutuya yazılır
        self.clip = ytdl.find_url(QApplication.clipboard().text() or "")
        self.btn_paste = QPushButton(card)
        self.btn_paste.setObjectName("Pill")
        self.btn_paste.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_paste.clicked.connect(self._paste)
        if self.clip:
            short = self.clip if len(self.clip) <= 36 else self.clip[:33] + "…"
            self.btn_paste.setText(t("ln_paste", url=short))
            self.btn_paste.setToolTip(self.clip)
        else:
            self.btn_paste.hide()
        lay.addWidget(self.btn_paste)

        lay.addStretch(1)
        lay.addWidget(Divider())

        # İşlem düğmeleri sağ kartın altında
        self.btn_go = QPushButton(t("pf_open"), card)
        self.btn_go.setObjectName("Primary")
        self.btn_go.setFixedHeight(36)
        self.btn_go.setDefault(True)
        self.btn_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go.clicked.connect(self.accept_input)
        lay.addWidget(self.btn_go)

        brow = QHBoxLayout()
        brow.setSpacing(6)
        self.btn_queue = QPushButton(t("yt_title"), card)
        self.btn_queue.setObjectName("Pill")
        self.btn_queue.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_queue.clicked.connect(self._open_queue)
        b_cancel = QPushButton(t("cancel"), card)
        b_cancel.setObjectName("Flat")
        b_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        b_cancel.clicked.connect(self.reject)
        brow.addWidget(self.btn_queue, 1)
        brow.addWidget(b_cancel)
        lay.addLayout(brow)

        root.addWidget(right_wrap)

        self._fill_recent()
        site = prefs.get("link_site", "link")
        self.set_site(site if site in SITES else "link")

    # ------------------------------------------------------------------
    def set_site(self, site):
        self.site = site
        self.btns[site].setChecked(True)
        self.ed.setPlaceholderText(t("ln_ph_" + site))
        self.hero_icon.setPixmap(icons.pixmap(SITE_ICONS.get(site, "link"), color("text2"), 48))
        self.hero_title.setText(t("yt_open_link") if site == "link" else site_name(site))
        self.hero_sub.setText(", ".join(cloud.SITE_NAMES.values()) if site == "cloud" else t("ln_ph_" + site))
        self._err("")
        self.ed.setFocus()

    def _err(self, text):
        self.lbl_err.setText(text)
        self.lbl_err.setVisible(bool(text))

    def _paste(self):
        self.set_site("link")
        self.ed.setText(self.clip)
        self.ed.setFocus()

    def _open_queue(self):
        self.accept()
        self.win.open_link_dialog("")

    def _fill_recent(self):
        while self.flow.count():
            w = self.flow.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        rec = [r for r in (prefs.get("link_recent", []) or []) if isinstance(r, list) and len(r) == 3]
        for i, (site, user, url) in enumerate(rec):
            b = QPushButton("  " + user)
            b.setObjectName("Chip")
            b.setToolTip(f"{site_name(site)} · {url}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            theme.icon(b, SITE_ICONS.get(site, "link"), "text2", 14)
            b.clicked.connect(lambda _c=False, u=url: self._go(u))
            self.flow.addWidget(b, i // 2, i % 2)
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
        if self.site in ("link", "cloud"):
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
