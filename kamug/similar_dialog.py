"""Benzer / yinelenen fotoğraflar penceresi: klasördeki görseller karşılaştırılır, gruplar yan yana gösterilir.

Her grupta en yüksek çözünürlüklü (eşitse en büyük dosya) fotoğraf tutulur, diğerleri "Sil" işaretli gelir;
"Seçilenleri çöpe at" onları Geri Dönüşüm Kutusu'na taşır. Benzerlik eşiği kaydırıcıyla değişir (sıkı ↔ gevşek)."""
import os

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QWidget, QSlider,
                             QMessageBox)

from .i18n import t
from .library import human_size
from .widgets import ThemedDialog, SwitchCheckBox


class _Job(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(object)

    def __init__(self, paths, hashes=None):
        super().__init__()
        self.paths, self.hashes, self.cancel = paths, hashes, False

    def run(self):
        from . import photo_tools, image_io
        try:
            if self.hashes is None:
                self.hashes = {}
                for n, p in enumerate(self.paths):
                    if self.cancel:
                        return
                    self.hashes[p] = photo_tools.dhash(p)
                    self.progress.emit(n + 1, len(self.paths))
            info = {}
            self.done.emit((self.hashes, info))
        except Exception:      # noqa: BLE001
            self.done.emit(({}, {}))
        del image_io


class _Thumbs(QThread):
    ready = pyqtSignal(str, object, int, int)

    def __init__(self, paths):
        super().__init__()
        self.paths, self.cancel = paths, False

    def run(self):
        from . import image_io, photo_tools
        from PIL import Image
        for p in self.paths:
            if self.cancel:
                return
            try:
                q = image_io.make_thumbnail(p, 300, 220)
                if photo_tools.is_raw(p):
                    import rawpy
                    with rawpy.imread(p) as r:
                        w, h = r.sizes.width, r.sizes.height
                else:
                    with Image.open(p) as im:
                        w, h = im.size
            except Exception:
                q, w, h = None, 0, 0
            self.ready.emit(p, q, w, h)


class SimilarDialog(ThemedDialog):
    def __init__(self, win, paths):
        super().__init__(win, t("sim_title"))
        self.win = win
        self.paths = paths
        self.hashes = None
        self.dims = {}
        self.tiles = {}            # yol → (kutu, anahtar)
        self.resize(920, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.lbl = QLabel(t("sim_scanning", a=0, b=len(paths)))
        self.lbl.setObjectName("Secondary")
        top.addWidget(self.lbl, 1)
        top.addWidget(QLabel(t("sim_strict")))
        self.sl = QSlider(Qt.Orientation.Horizontal)
        self.sl.setRange(2, 14)
        self.sl.setValue(6)
        self.sl.setFixedWidth(160)
        self.sl.setToolTip(t("sim_threshold_tip"))
        self.sl.valueChanged.connect(lambda _v: self._regroup())
        top.addWidget(self.sl)
        top.addWidget(QLabel(t("sim_loose")))
        lay.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.scroll, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        b_close = QPushButton(t("close"))
        b_close.setObjectName("Flat")
        b_close.clicked.connect(self.reject)
        self.b_trash = QPushButton(t("sim_trash", n=0))
        self.b_trash.setObjectName("Primary")
        self.b_trash.setEnabled(False)
        self.b_trash.clicked.connect(self._trash)
        foot.addWidget(b_close)
        foot.addWidget(self.b_trash)
        lay.addLayout(foot)
        self.job = _Job(paths)
        self.job.progress.connect(lambda a, b: self.lbl.setText(t("sim_scanning", a=a, b=b)))
        self.job.done.connect(self._hashed)
        self.thumb_job = None
        self.job.start()

    def _hashed(self, res):
        self.hashes = res[0]
        self._regroup()

    def _regroup(self):
        if self.hashes is None:
            return
        from .photo_tools import group_similar
        groups = group_similar(self.hashes, self.sl.value())
        self.groups = groups
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(14)
        self.tiles = {}
        if not groups:
            lbl = QLabel(t("sim_none_found"))
            lbl.setObjectName("Secondary")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(lbl, 1)
        need = []
        for n, g in enumerate(groups):
            head = QLabel(t("sim_group", n=n + 1, c=len(g)))
            head.setStyleSheet("font-weight: 700;")
            v.addWidget(head)
            row = QHBoxLayout()
            row.setSpacing(10)
            for p in g:
                tile, sw = self._tile(p)
                row.addWidget(tile)
                self.tiles[p] = (tile, sw)
                if p not in self.dims:
                    need.append(p)
            row.addStretch(1)
            v.addLayout(row)
        v.addStretch(1)
        self.scroll.setWidget(body)
        n_img = sum(len(g) for g in groups)
        self.lbl.setText(t("sim_result", g=len(groups), n=n_img) if groups else t("sim_none_found"))
        if need:
            if self.thumb_job is not None:
                self.thumb_job.cancel = True
            self.thumb_job = _Thumbs(need)
            self.thumb_job.ready.connect(self._thumb)
            self.thumb_job.start()
        self._preselect()

    def _tile(self, path):
        box = QWidget()
        box.setFixedWidth(150)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        img = QLabel()
        img.setFixedSize(150, 110)
        img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img.setStyleSheet("background: rgba(128,128,128,0.15); border-radius: 8px;")
        img.setToolTip(path)
        name = QLabel(os.path.basename(path))
        name.setToolTip(path)
        name.setMaximumWidth(150)
        meta = QLabel("")
        meta.setObjectName("Secondary")
        sw = SwitchCheckBox(t("sim_delete"))
        sw.toggled.connect(lambda _v: self._count())
        sw.clicked.connect(lambda _v, s=sw: setattr(s, "_touched", True))   # elle seçilen değişmesin
        for w in (img, name, meta, sw):
            lay.addWidget(w)
        box._img, box._meta, box._name = img, meta, name
        if path in self.dims:
            self._fill(path, box)
        return box, sw

    def _thumb(self, path, q, w, h):
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        pm = QPixmap.fromImage(q) if q is not None and not q.isNull() else None
        self.dims[path] = (pm, w, h, size)
        if path in self.tiles:
            self._fill(path, self.tiles[path][0])
        self._preselect()

    def _fill(self, path, box):
        pm, w, h, size = self.dims[path]
        if pm is not None:
            box._img.setPixmap(pm.scaled(150, 110, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        box._meta.setText(f"{w}×{h} · {human_size(size)}" if w else human_size(size))
        fm = box._name.fontMetrics()
        box._name.setText(fm.elidedText(os.path.basename(path), Qt.TextElideMode.ElideMiddle, 150))

    def _preselect(self):
        """Her grupta en iyisi (çözünürlük, sonra dosya boyutu) tutulur; bilgisi gelmeyen grup bekler."""
        for g in getattr(self, "groups", []):
            if not all(p in self.dims for p in g):
                continue
            best = max(g, key=lambda p: (self.dims[p][1] * self.dims[p][2], self.dims[p][3]))
            for p in g:
                sw = self.tiles.get(p, (None, None))[1]
                if sw is not None and not getattr(sw, "_touched", False):
                    sw.blockSignals(True)
                    sw.setChecked(p != best)
                    sw.blockSignals(False)
                    sw.update()
        self._count()

    def _selected(self):
        return [p for p, (_b, sw) in self.tiles.items() if sw.isChecked()]

    def _count(self):
        n = len(self._selected())
        self.b_trash.setText(t("sim_trash", n=n))
        self.b_trash.setEnabled(n > 0)

    def _trash(self):
        sel = self._selected()
        if not sel:
            return
        r = QMessageBox.question(self, t("sim_title"), t("sim_trash_confirm", n=len(sel)))
        if r != QMessageBox.StandardButton.Yes:
            return
        from PyQt6.QtCore import QFile
        done = [p for p in sel if QFile.moveToTrash(p)]
        for p in done:
            self.hashes.pop(p, None)
            self.dims.pop(p, None)
        self.win.similar_trashed(done)
        self.win.osd(t("sim_trashed", n=len(done)))
        self._regroup()

    def done(self, r):
        for j in (self.job, self.thumb_job):
            if j is not None:
                j.cancel = True
                j.wait(3000)
        super().done(r)
