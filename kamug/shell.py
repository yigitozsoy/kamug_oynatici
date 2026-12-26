"""Windows Gezgini sağ tık menüsüne "kamug ile aç" ekleme/kaldırma ve dosya türü kayıtlarının onarımı
(yalnızca geçerli kullanıcı).

Not: ProgID adları (gamma.video vb.) uygulamanın eski adından kalır ve bilerek değiştirilmez: Windows'un
"varsayılan uygulama" seçimi (UserChoice) bu adlara bağlı; ad değişirse kullanıcının seçimi boşa düşer ve
internetten inen dosyalarda güvenlik uyarısı çıkar. Kullanıcı bu adları görmez (Gezgin'in Tür sütununda Windows diliyle "Görsel" / "Image" vb. görünür)."""
import os
import sys
import winreg

from .config import BASE_DIR, asset
from .formats import ALL_MEDIA_EXT

KEY_NAME = "Kamug"
OLD_KEY_NAMES = ("GammaPlayer", "VLCPlus")    # eski sürümlerin menü anahtarları
ROOTS = [r"Software\Classes\SystemFileAssociations\video",
         r"Software\Classes\SystemFileAssociations\audio",
         r"Software\Classes\SystemFileAssociations\image",
         r"Software\Classes\Directory"]


def _command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" "%1"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    main_py = os.path.join(BASE_DIR, "main.py")
    if os.path.exists(main_py):
        return f'"{exe}" "{main_py}" "%1"'
    return f'"{exe}" -m kamug "%1"'


def _all_roots():
    roots = list(ROOTS)
    roots += [rf"Software\Classes\SystemFileAssociations\{e}" for e in sorted(ALL_MEDIA_EXT)]
    return roots


MENU_TITLE = "Open with kamug"


def register(title=MENU_TITLE):
    _delete_menu_keys(OLD_KEY_NAMES)
    cmd = _command()
    ico = sys.executable if getattr(sys, "frozen", False) else asset("logo.ico")
    for root in _all_roots():
        key = rf"{root}\shell\{KEY_NAME}"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, title)
            if os.path.exists(ico):
                winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, ico)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + r"\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
    _notify()


def unregister():
    _delete_menu_keys((KEY_NAME,) + OLD_KEY_NAMES)
    _notify()


def _delete_menu_keys(names):
    for root in _all_roots() + [r"Software\Classes\*"]:
        for name in names:
            key = rf"{root}\shell\{name}"
            for sub in (key + r"\command", key):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
                except OSError:
                    pass


# Gezgin'in "Tür" sütununda görünen ad: Windows'un diliyle, yanında uygulama adı olmadan (kurulumdaki {cm:Type…} ile aynı)
TYPE_NAMES = {"video": ("Video", "Video"), "audio": ("Ses", "Audio"), "image": ("Görsel", "Image"),
              "model": ("3D model", "3D model")}


def _windows_is_turkish():
    try:
        import ctypes
        return (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x1F
    except Exception:
        return False


def type_names():
    i = 0 if _windows_is_turkish() else 1
    return {k: v[i] for k, v in TYPE_NAMES.items()}
FTA_OPEN_IS_SAFE = 0x00010000


def cleanup_old_shell():
    """Eski sürümlerden (gamma / VLCPlus) kalan sağ tık menüsü anahtarlarını ve Başlat klasörünü temizler."""
    removed = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\SystemFileAssociations") as sfa:
            subs = []
            i = 0
            while True:
                try:
                    subs.append(winreg.EnumKey(sfa, i))
                except OSError:
                    break
                i += 1
        for sub in subs:
            for name in OLD_KEY_NAMES:
                if _delete_tree(winreg.HKEY_CURRENT_USER, rf"Software\Classes\SystemFileAssociations\{sub}\shell\{name}"):
                    removed = True
    except OSError:
        pass
    for root in (r"Software\Classes\*", r"Software\Classes\Directory"):
        for name in OLD_KEY_NAMES:
            if _delete_tree(winreg.HKEY_CURRENT_USER, rf"{root}\shell\{name}"):
                removed = True
    # Eski "gamma" Başlat menüsü klasörü (kamug klasörü zaten varsa)
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        old_menu = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "gamma")
        if os.path.isdir(old_menu):
            import shutil
            try:
                shutil.rmtree(old_menu)
                removed = True
            except OSError:
                pass
    return removed


def repair_file_types(exe=None):
    """Kurulumun yazdığı gamma.video / .audio / .image / .model kayıtlarını onarır.

    Dosya türleri kamug'a bağlıyken (Varsayılan uygulamalar) bu anahtarlar silinirse Windows, internetten
    inmiş (MOTW) her dosyada "Güvenlik uyarısı - bu dosyayı açmak istiyor musunuz?" diye sorar. EditFlags =
    FTA_OpenIsSafe bu soruyu kapatır. Yalnızca eksik ya da yanlış olan değerler yazılır. Değişiklik olduysa True."""
    if exe is None:
        if not getattr(sys, "frozen", False):
            return False
        exe = sys.executable
    cmd = f'"{exe}" "%1"'
    changed = False

    def ensure(sub, name, kind, value):
        nonlocal changed
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                cur, typ = winreg.QueryValueEx(k, name)
                if cur == value and typ == kind:
                    return
        except OSError:
            pass
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub) as k:
            winreg.SetValueEx(k, name, 0, kind, value)
        changed = True

    for prog, desc in type_names().items():
        base = rf"Software\Classes\gamma.{prog}"
        ensure(base, "", winreg.REG_SZ, desc)
        ensure(base, "EditFlags", winreg.REG_DWORD, FTA_OPEN_IS_SAFE)
        ensure(base + r"\DefaultIcon", "", winreg.REG_SZ, f"{exe},0")
        ensure(base + r"\shell\open\command", "", winreg.REG_SZ, cmd)
    app = r"Software\Classes\Applications\kamug.exe"
    ensure(app, "FriendlyAppName", winreg.REG_SZ, "kamug")
    ensure(app + r"\shell\open\command", "", winreg.REG_SZ, cmd)
    if cleanup_old_shell():
        changed = True
    if changed:
        _notify()
    return changed


def _notify():
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


# ---------------------------------------------------------------- Windows'un kendi türleri
_FILE_EXTS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"


def _ours(progid):
    return str(progid or "").lower().startswith(("gamma.", "kamug"))


def _system_progid(ext):
    """Uzantının Windows'taki asıl sahibi (HKLM; kamug'un HKCU kaydı hesaba katılmaz)."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Classes\{ext}") as k:
            v = winreg.QueryValueEx(k, "")[0]
            return v if v and not _ours(v) else None
    except OSError:
        return None


def open_with_system(path):
    """Medya olmayan dosyayı (ör. .msp kurulum yaması) Windows'un asıl programıyla açar; sahibi yoksa
    "Birlikte aç" penceresi çıkar. Başarılıysa True."""
    import ctypes
    from ctypes import wintypes
    ext = os.path.splitext(path)[1].lower()
    prog = _system_progid(ext)
    if prog:
        class SEI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
                        ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
                        ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                        ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
                        ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
        sei = SEI()
        sei.cbSize = ctypes.sizeof(SEI)
        sei.fMask = 0x00000001 | 0x00000400          # SEE_MASK_CLASSNAME | SEE_MASK_NOASYNC
        sei.lpFile = path
        sei.lpDirectory = os.path.dirname(path)
        sei.lpClass = prog
        sei.nShow = 1
        if ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
            return True
    try:
        import subprocess
        subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", path], close_fds=True)
        return True
    except OSError:
        return False


def _delete_tree(root, sub):
    try:
        with winreg.OpenKey(root, sub) as k:
            names = []
            i = 0
            while True:
                try:
                    names.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
        for n in names:
            _delete_tree(root, sub + "\\" + n)
        winreg.DeleteKey(root, sub)
        return True
    except OSError:
        return False


def release_system_types(exts=None):
    """NO_ASSOC_EXT türlerini Windows'a geri verir: kamug'un HKCU kayıtları ve kamug'u gösteren "varsayılan
    uygulama" seçimi (UserChoice) silinir; tür HKLM'deki asıl sahibine (.msp → Windows Installer) döner.
    Başka bir uygulamaya bağlı seçimlere dokunulmaz. Değişiklik olduysa True."""
    from .formats import NO_ASSOC_EXT
    changed = False
    for ext in (exts or NO_ASSOC_EXT):
        cls = rf"Software\Classes\{ext}"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, cls, 0, winreg.KEY_ALL_ACCESS) as k:
                if _ours(winreg.QueryValueEx(k, "")[0]):
                    winreg.DeleteValue(k, "")
                    changed = True
        except OSError:
            pass
        for sub in (cls + r"\OpenWithProgids", _FILE_EXTS + rf"\{ext}\OpenWithProgids"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub, 0, winreg.KEY_ALL_ACCESS) as k:
                    for name in ("gamma.image", "gamma.video", "gamma.audio", "gamma.model"):
                        try:
                            winreg.DeleteValue(k, name)
                            changed = True
                        except OSError:
                            pass
            except OSError:
                pass
        for sub, val in ((rf"{_FILE_EXTS}\{ext}\UserChoice", "ProgId"),
                         (rf"{_FILE_EXTS}\{ext}\UserChoiceLatest\ProgId", "ProgId")):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                    prog = winreg.QueryValueEx(k, val)[0]
            except OSError:
                continue
            if _ours(prog):
                key = sub[:-len(r"\ProgId")] if sub.endswith(r"\ProgId") else sub
                changed = _delete_tree(winreg.HKEY_CURRENT_USER, key) or changed
    if changed:
        _notify()
    return changed


# ---------------------------------------------------------------- internetten inen dosyalarda güvenlik uyarısı
_ASSOC_POLICY = r"Software\Microsoft\Windows\CurrentVersion\Policies\Associations"
# Betik çalıştırabilen ya da Windows'un başka işe kullandığı türler güvenli listeye hiç girmez
_NEVER_LOW_RISK = {".svg", ".svgz", ".eps", ".swf", ".msp", ".ts", ".obj"}


def low_risk_exts():
    from .formats import VIDEO_EXT, AUDIO_EXT, IMAGE_EXT, MODEL_EXT
    return sorted(e for e in (VIDEO_EXT | AUDIO_EXT | IMAGE_EXT | MODEL_EXT) if e not in _NEVER_LOW_RISK)


def _read_low_risk():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _ASSOC_POLICY) as k:
            v = winreg.QueryValueEx(k, "LowRiskFileTypes")[0]
    except OSError:
        return []
    return [x.strip().lower() for x in str(v).split(";") if x.strip()]


def media_trusted():
    cur = set(_read_low_risk())
    return all(e in cur for e in (".png", ".jpg", ".mp4"))


def set_media_trusted(on):
    """İnternetten inen (MOTW) medya dosyalarını açarken Windows'un "Bu dosyayı açmak istiyor musunuz?"
    uyarısı: Attachment Manager'ın kullanıcı başına "düşük riskli türler" listesi (yönetici izni gerekmez).
    Listede başka programların eklediği türler korunur; kapatınca yalnızca kamug'un ekledikleri çıkar."""
    cur = _read_low_risk()
    mine = set(low_risk_exts())
    new = sorted(set(cur) | mine) if on else [e for e in cur if e not in mine]
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _ASSOC_POLICY) as k:
        if new:
            winreg.SetValueEx(k, "LowRiskFileTypes", 0, winreg.REG_SZ, ";".join(new))
        else:
            try:
                winreg.DeleteValue(k, "LowRiskFileTypes")
            except OSError:
                pass
