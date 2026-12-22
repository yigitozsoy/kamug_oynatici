"""Video sayfası: VLC'nin çizdiği yerel pencereyi (host) tam görüntü boyutunda tutar, çevresini kendisi boyar.

VLC'ye bütün alan verilince siyah kenarları VLC çiziyor (rengi değişmiyor) ve pencere boyutlanırken görüntüyü kendi
iş parçacığında, bir kare geriden ortalıyordu: video kasarak kayıyordu. Host görüntüyle aynı boyda olunca ortalamayı
Qt aynı anda yapar, kenarlar da temanın rengidir."""
import ctypes
import sys
from ctypes import wintypes

from PyQt6.QtCore import QRect, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

_WIN = sys.platform == "win32"
if _WIN:
    # Ayrı WinDLL örnekleri: argtypes ayarı window.py'deki user32'yi etkilemesin
    _u32 = ctypes.WinDLL("user32")
    _g32 = ctypes.WinDLL("gdi32")
    _ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _u32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUM, wintypes.LPARAM]
    _u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.UINT]
    _u32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    _u32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    _u32.SetClassLongPtrW.restype = ctypes.c_void_p
    _g32.CreateSolidBrush.argtypes = [wintypes.DWORD]
    _g32.CreateSolidBrush.restype = ctypes.c_void_p

# NOZORDER | NOACTIVATE | NOCOPYBITS | ASYNCWINDOWPOS: VLC'nin iş parçacığı beklenmez, arayüz kilitlenmez
_SWP = 0x0004 | 0x0010 | 0x0100 | 0x4000
_GCLP_HBRBACKGROUND = -10


def _client_size(hwnd):
    r = wintypes.RECT()
    _u32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right, r.bottom


class VideoPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.host = QWidget(self)
        self.host.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.host.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self._ratio = None           # görüntünün en/boy oranı; None = bilinmiyor, host bütün alanı kaplar
        self._fit = True             # yakınlaştırma "sığdır" değilse VLC bütün alanı kullanır
        self._color = "#000000"
        self._brushes = {}           # renk → GDI fırçası (VLC pencere sınıfı kullandığı için silinmez)
        self._painted = None         # (VLC penceresi, renk): fırçası ayarlanmış pencere
        self.set_color(self._color)

    # ------------------------------------------------------------------ dışarıdan
    def set_color(self, color):
        self._color = QColor(color).name()
        self.host.setStyleSheet(f"background: {self._color};")
        self._paint_vlc()
        self.update()

    def color(self):
        return self._color

    def set_fit(self, on):
        if on != self._fit:
            self._fit = on
            self.place()

    def set_ratio(self, ratio):
        """Yeni video / oran değişimi: ratio bilinmiyorsa None; VLC yerleştirince check() ölçer."""
        self._ratio = ratio if ratio and 0.02 < ratio < 50 else None
        self.place()

    def settle(self):
        """VLC görüntü penceresini açarken ya da oranı değiştirirken birkaç kez ölç."""
        for ms in (0, 40, 120, 300, 700):
            QTimer.singleShot(ms, self.check)

    # ------------------------------------------------------------------ yerleşim
    def place(self):
        area = self.rect()
        r = QRect(area)
        if self._fit and self._ratio and area.width() > 0 and area.height() > 0:
            w, h = area.width(), round(area.width() / self._ratio)
            if h > area.height():
                w, h = round(area.height() * self._ratio), area.height()
            w, h = max(1, w), max(1, h)
            r = QRect((area.width() - w) // 2, (area.height() - h) // 2, w, h)
        if self.host.geometry() == r:
            return
        resized = self.host.size() != r.size()
        self.host.setGeometry(r)
        if resized:
            self._stretch_vlc()

    def _vlc_windows(self):
        """VLC'nin host içindeki pencereleri: (ana, görüntü) ya da None."""
        if not _WIN:
            return None
        found = {}

        def cb(hwnd, _):
            b = ctypes.create_unicode_buffer(64)
            _u32.GetClassNameW(hwnd, b, 64)
            for key in ("main", "output"):
                if b.value.startswith("VLC video " + key):
                    found[key] = hwnd
            return True
        _u32.EnumChildWindows(int(self.host.winId()), _ENUM(cb), 0)
        return (found["main"], found["output"]) if len(found) == 2 else None

    def _stretch_vlc(self):
        """VLC'nin pencerelerini hemen yeni boya getir (kendi güncellemesini bir kare sonra yapıyor)."""
        v = self._vlc_windows()
        if not v or not (self._fit and self._ratio):
            return
        w, h = _client_size(int(self.host.winId()))
        for hwnd in v:
            _u32.SetWindowPos(hwnd, None, 0, 0, w, h, _SWP)

    def _paint_vlc(self, v=None):
        v = v or self._vlc_windows()
        if not v or self._painted == (v[0], self._color):
            return
        if self._color not in self._brushes:
            c = QColor(self._color)
            self._brushes[self._color] = _g32.CreateSolidBrush(c.red() | c.green() << 8 | c.blue() << 16)
        _u32.SetClassLongPtrW(v[0], _GCLP_HBRBACKGROUND, self._brushes[self._color])
        _u32.InvalidateRect(v[0], None, True)
        self._painted = (v[0], self._color)

    def check(self):
        """VLC görüntüyü host'tan küçük çizdiyse (yeni video, oran, kırpma, döndürme) oranı ondan öğren."""
        if not self.isVisible():
            return
        v = self._vlc_windows()
        if not v:
            return
        self._paint_vlc(v)
        if not self._fit:
            return
        host, main, out = (_client_size(h) for h in (int(self.host.winId()), *v))
        if main != host or min(out) < 8:
            return                              # VLC henüz yeni boya geçmedi
        if self._ratio and abs(out[0] - main[0]) <= 2 and abs(out[1] - main[1]) <= 2:
            return
        self.set_ratio(out[0] / out[1])

    # ------------------------------------------------------------------ olaylar
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.place()

    def paintEvent(self, e):
        QPainter(self).fillRect(e.rect(), QColor(self._color))
