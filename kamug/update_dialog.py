"""Güncelleme penceresi: yeni sürümün notları, indir (ilerleme) → kamug kapanır, sessiz kurulum, yeniden açılır."""
from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout

from . import __version__, updater
from .config import prefs
from .i18n import t
from .widgets import ThemedDialog


def _mb(b):
    return f"{b / 1048576:.0f} MB" if b else "—"


class UpdateDialog(ThemedDialog):
    def __init__(self, win, info):
        super().__init__(win, t("up_title"))
        self.win = win
        self.info = info
        self.asset = info.get("setup") if updater.can_install() else None
        self.dl = None
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)

        head = QLabel(t("up_ready", v=info["version"]))
        head.setStyleSheet("font-size: 20px; font-weight: 600;")
        lay.addWidget(head)
        size = (self.asset or info.get("portable") or {}).get("size", 0)
        sub = QLabel(t("up_current", v=__version__, size=_mb(size)))
        sub.setObjectName("Secondary")
        lay.addWidget(sub)

        lbl = QLabel(t("up_notes"))
        lbl.setStyleSheet("font-weight: 600; margin-top: 6px;")
        lbl.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(lbl)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setFrameShape(QTextBrowser.Shape.NoFrame)
        # stil sayfası metin kutularına kod yazı tipi veriyor; notlar arayüz yazısıyla
        self.notes.setStyleSheet('QTextBrowser { font-family: "Segoe UI Variable Text"; font-size: 13px; }')
        self.notes.setMarkdown(info.get("notes") or t("up_no_notes"))
        self.notes.setMinimumHeight(110)
        self.notes.setMaximumHeight(240)
        lay.addWidget(self.notes)
        page = QLabel(f'<a href="{info["page"]}">{t("up_page")}</a>')
        page.setOpenExternalLinks(True)
        lay.addWidget(page)

        self.lbl_desc = QLabel(t("up_install_desc") if self.asset else t("up_portable_desc"))
        self.lbl_desc.setObjectName("Secondary")
        self.lbl_desc.setWordWrap(True)
        lay.addWidget(self.lbl_desc)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        self.bar.hide()
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Secondary")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        self.lbl_status.hide()

        btns = QHBoxLayout()
        self.btn_skip = QPushButton(t("up_skip"))
        self.btn_skip.setObjectName("Pill")
        self.btn_skip.clicked.connect(self._skip)
        btns.addWidget(self.btn_skip)
        btns.addStretch(1)
        self.btn_later = QPushButton(t("up_later"))
        self.btn_later.clicked.connect(self.reject)
        self.btn_go = QPushButton(t("up_install") if self.asset else t("up_portable"))
        self.btn_go.setObjectName("Primary")
        self.btn_go.setDefault(True)
        self.btn_go.clicked.connect(self._go)
        btns.addWidget(self.btn_later)
        btns.addWidget(self.btn_go)
        lay.addLayout(btns)

    # ------------------------------------------------------------------
    def _status(self, text):
        self.lbl_status.setText(text)
        self.lbl_status.setVisible(bool(text))

    def _skip(self):
        prefs.set("update_skip", self.info["version"])
        self.win.titlebar.set_update(None)
        self.reject()

    def _go(self):
        if not self.asset:
            QDesktopServices.openUrl(QUrl(self.info["page"]))
            self.accept()
            return
        if self.dl is not None:                 # indirme sürüyor: düğme "İptal"
            self.dl.cancel()
            return
        self.dl = updater.Downloader(self.asset, self)
        self.dl.progress.connect(self._progress)
        self.dl.verifying.connect(lambda: self._status(t("up_verifying")))
        self.dl.done.connect(self._downloaded)
        self.dl.failed.connect(self._failed)
        self.btn_go.setText(t("cancel"))
        self.btn_skip.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self._status(t("up_downloading", got="0 MB", total=_mb(self.asset["size"])))
        self.dl.start()

    def _progress(self, got, total):
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(got * 1000 / total))
        self._status(t("up_downloading", got=_mb(got), total=_mb(total)))

    def _reset(self):
        self.dl = None
        self.bar.hide()
        self.btn_go.setText(t("up_install"))
        self.btn_go.setEnabled(True)
        self.btn_skip.setEnabled(True)

    def _failed(self, err):
        self._reset()
        if err == "cancel":
            self._status("")
        elif err == "bad":
            self._status(t("up_bad"))
        else:
            self._status(t("up_failed", err=err))

    def _downloaded(self, path):
        self.bar.setRange(0, 1000)
        self.bar.setValue(1000)
        self.btn_go.setEnabled(False)
        self.btn_later.setEnabled(False)
        self._status(t("up_installing"))
        QTimer.singleShot(400, lambda: self._install(path))

    def _install(self, path):
        """Önce kamug kapanmayı kabul etsin (kaydedilmemiş görsel düzenlemesi vb.), sonra kurulum başlasın."""
        win = self.win
        self.accept()
        win._quitting = True
        if not win.close():                     # kullanıcı kapatmayı iptal etti: kurulum başlamaz
            win._quitting = False
            return
        if not updater.run_installer(path):
            from PyQt6.QtWidgets import QMessageBox
            QMessageBox.warning(None, t("up_title"), t("up_run_failed"))
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().quit()

    def reject(self):
        if self.dl is not None:
            self.dl.cancel()
        super().reject()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.dl is not None:
            self.dl.cancel()
            return
        super().keyPressEvent(e)
