"""YouTube linkinden indirme (yt-dlp). Araç kuruluma gömülmez: ilk kullanımda GitHub'dan
%LOCALAPPDATA%\\kamug\\tools\\yt-dlp.exe olarak indirilir ve günde en fazla bir kez kendini günceller.
Yalnızca kullanıcının hakkına sahip olduğu videolar için (ör. kendi videoları)."""
import os
import re
import time
import urllib.request

from .config import DATA_DIR, prefs

TOOL_DIR = os.path.join(DATA_DIR, "tools")
TOOL_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
# Fotoğraf gönderileri (Instagram, TikTok fotoğraf, X, Reddit, Pinterest…): yt-dlp yalnızca video indirir; video
# bulunamazsa gallery-dl devreye girer. O da kuruluma gömülmez, ilk gerekince tools klasörüne iner. Proje
# Codeberg'e taşındı (GitHub sürümlerinde exe yok); son sürüm API'den bulunur, SHA256SUMS ile doğrulanır.
GALLERY_API = "https://codeberg.org/api/v1/repos/mikf/gallery-dl/releases/latest"

_YT = re.compile(r"(?:https?://)?(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?\S*?v=|shorts/|live/|embed/)"
                 r"|youtu\.be/)[\w-]{6,}\S*", re.I)

_ANY = re.compile(r"https?://[^\s<>\"']+", re.I)

QUALITIES = ["best", "1080", "720", "480"]     # yalnızca ses: içerik seçimi (format_args)
# Oturum (üyelere özel / gizli videolar): tarayıcının çerezleri ya da dışa aktarılmış cookies.txt
BROWSERS = ["firefox", "chrome", "edge", "brave", "opera", "vivaldi"]


def exe_path():
    return os.path.join(TOOL_DIR, "yt-dlp.exe")


def gallery_path():
    return os.path.join(TOOL_DIR, "gallery-dl.exe")


def installed(tool="yt-dlp"):
    p = gallery_path() if tool == "gallery" else exe_path()
    return os.path.isfile(p) and os.path.getsize(p) > 1_000_000


def find_urls(text):
    """Metindeki bütün linkler, sırayla ve tekrarsız (birden çok link bir kerede yapıştırılınca hepsi sıraya)."""
    out = []
    for m in _ANY.finditer(text or ""):
        u = m.group(0).rstrip(".,;)")
        if u not in out:
            out.append(u)
    return out or ([find_url(text)] if find_url(text) else [])


def find_url(text):
    """Metindeki ilk link (yoksa None). yt-dlp YouTube dışında binlerce siteyi ve sayfaya gömülü videoları da
    tanır; "youtu.be/..." gibi http'siz YouTube linkleri de kabul edilir."""
    m = _ANY.search(text or "") or _YT.search(text or "")
    if not m:
        return None
    url = m.group(0)
    return url if url.lower().startswith("http") else "https://" + url


def default_folder():
    return prefs.get("yt_folder") or os.path.join(os.path.expanduser("~"), "Videos", "kamug")


def install(progress=None, cancelled=lambda: False, tool="yt-dlp"):
    """yt-dlp.exe'yi (tool="gallery": gallery-dl.exe'yi) indirir. progress(indirilen, toplam). Hata olursa OSError."""
    os.makedirs(TOOL_DIR, exist_ok=True)
    gallery = tool == "gallery"
    dest = gallery_path() if gallery else exe_path()
    tmp = dest + ".part"
    url, digest = (_gallery_asset() if gallery else (TOOL_URL, None))
    req = urllib.request.Request(url, headers={"User-Agent": "kamug"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                if cancelled():
                    raise InterruptedError
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
        if os.path.getsize(tmp) < 1_000_000:
            raise OSError(os.path.basename(dest))
        if digest and _sha256(tmp) != digest:
            raise OSError(os.path.basename(dest) + ": SHA256")
        os.replace(tmp, dest)
        prefs.set("gdl_checked" if gallery else "yt_checked", time.time())
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _gallery_asset():
    """(gallery-dl.exe indirme adresi, beklenen SHA256 ya da None) — Codeberg'deki son sürümden."""
    import json
    req = urllib.request.Request(GALLERY_API, headers={"User-Agent": "kamug", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        assets = {a["name"]: a["browser_download_url"] for a in json.load(r).get("assets", [])}
    url = assets.get("gallery-dl.exe")
    if not url:
        raise OSError("gallery-dl.exe")
    digest = None
    if assets.get("SHA256SUMS"):
        try:
            req = urllib.request.Request(assets["SHA256SUMS"], headers={"User-Agent": "kamug"})
            with urllib.request.urlopen(req, timeout=30) as r:
                for line in r.read().decode("utf-8", "replace").splitlines():
                    parts = line.split()
                    if len(parts) == 2 and parts[1].lstrip("*") == "gallery-dl.exe":
                        digest = parts[0].lower()
        except OSError:
            pass
    return url, digest


def needs_update_check():
    return time.time() - float(prefs.get("yt_checked", 0) or 0) > 24 * 3600


def update_command():
    return [exe_path(), "-U"]


def mark_checked():
    prefs.set("yt_checked", time.time())


def gallery_needs_update():
    return time.time() - float(prefs.get("gdl_checked", 0) or 0) > 24 * 3600


def gallery_update_command():
    prefs.set("gdl_checked", time.time())
    return [gallery_path(), "--update"]


def sub_langs():
    """İndirilecek altyazı dilleri: arayüz dili önce, sonra İngilizce."""
    first = "tr" if prefs.get("language", "tr") == "tr" else "en"
    return [first] + [x for x in ("tr", "en") if x != first]


def is_playlist(url):
    """Linkte oynatma listesi var mı (YouTube list=, /playlist)?"""
    low = (url or "").lower()
    return "list=" in low or "/playlist" in low


def playlist_only(url):
    """Link doğrudan listeyi mi gösteriyor (içinde tek bir video yok)?"""
    low = (url or "").lower()
    return is_playlist(url) and "v=" not in low and "youtu.be/" not in low


def _common(cookies="", impersonate=False):
    cmd = ["--encoding", "utf-8"]
    import shutil
    if not shutil.which("deno") and shutil.which("node"):
        cmd += ["--js-runtimes", "node"]      # YouTube'un JS denetimi için (deno yoksa node kullanılabilir)
    if cookies:
        cmd += ["--cookies", cookies] if cookies.lower().endswith(".txt") else ["--cookies-from-browser", cookies]
    if impersonate:
        # Bot korumalı siteler (Cloudflare 403): istekleri gerçek bir Chrome gibi gönder (yt-dlp'nin kendi önerisi)
        cmd += ["--impersonate", "chrome", "--extractor-args", "generic:impersonate"]
    return cmd


def format_args(quality="best", content="both"):
    """content: both (görüntü + ses) | video (yalnızca görüntü, sessiz) | audio (yalnızca ses, m4a)."""
    if quality == "audio":              # eski tercih
        content = "audio"
    if content == "audio":
        return ["-f", "ba[ext=m4a]/ba"]
    res = "res" if quality in ("best", "audio") else f"res:{quality}"
    if content == "video":
        return ["-f", "bv/bv*", "-S", f"{res},ext:mp4"]
    return ["-f", "bv*+ba/b", "-S", f"{res},ext:mp4:m4a", "--merge-output-format", "mp4"]


def download_command(url, folder, quality="best", ffmpeg=None, subs=True, cookies="", impersonate=False,
                     content="both", name=None, referer="", fmt=None, ext=None):
    """Tek video için yt-dlp komutu. İlerleme satırları "kamug-progress <inen> <toplam> <tahmini> <hız>", dosya
    bitince "kamug-file <yol>". name: uzantısız dosya adı şablonu (listede "003 - %(title)s [%(id)s]")."""
    # ext: uzantıyı zorla (sayfadan bulunan adres "remote_control.php" gibi bir yere yönlenince .php olmasın)
    out = os.path.join(folder, (name or "%(title).150B [%(id)s]") + "." + (ext or "%(ext)s"))
    cmd = [exe_path(), "--newline", "--no-playlist", "--no-mtime", "--progress",
           "--progress-template", "download:kamug-progress %(progress.downloaded_bytes)s %(progress.total_bytes)s "
                                  "%(progress.total_bytes_estimate)s %(progress.speed)s",
           "--print", "before_dl:kamug-title %(title).200s",
           "--print", "before_dl:kamug-thumb %(thumbnail|)s",
           "--print", "after_move:kamug-file %(filepath)s",
           "-o", out] + _common(cookies, impersonate)
    if ffmpeg:
        cmd += ["--ffmpeg-location", ffmpeg]
    if subs and content != "audio" and quality != "audio":
        # Elle yazılmış altyazı varsa o, yoksa otomatik; videonun yanına "<ad>.tr.srt" (VLC kendisi açar).
        # Altyazı inemezse video yine insin.
        langs = ",".join(f"{x}.*" for x in sub_langs()) + ",-live_chat"   # tr, tr-TR, en-US ... (sohbet hariç)
        cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", langs, "--convert-subs", "srt",
                "--ignore-errors"]
    if referer:
        cmd += ["--referer", referer]
    cmd += ["-f", fmt] if fmt else format_args(quality, content)
    if content == "audio" or quality == "audio":
        cmd += ["-x", "--audio-format", "m4a"]
    return cmd + ["--", url]


_INFO = ("kamug-entry %(playlist_index|0)s\t%(id)s\t%(duration|)s\t%(filesize,filesize_approx|)s\t"
         "%(playlist_title|)s\t%(playlist_count|)s\t%(webpage_url,url|)s\t%(title)s")


def info_command(url, flat=False, playlist=False, quality="best", content="both", cookies="", impersonate=False):
    """Bilgi al (indirmeden): her video için bir "kamug-entry" satırı. flat=True: listedeki adlar ve süreler hemen
    (boyut yok); flat=False: her videonun seçilen kalitedeki boyutu da (yavaş, satır satır gelir)."""
    cmd = [exe_path(), "--simulate", "--ignore-errors", "--yes-playlist" if playlist else "--no-playlist",
           "-O", _INFO] + _common(cookies, impersonate)
    if flat:
        cmd += ["--flat-playlist"]
    else:
        cmd += format_args(quality, content)
    return cmd + ["--", url]


def parse_entry(line):
    """"kamug-entry" satırı → {index, id, duration, size, playlist, count, url, title} ya da None."""
    line = line.rstrip("\r\n")
    if not line.startswith("kamug-entry "):
        return None
    parts = (line[len("kamug-entry "):].split("\t") + [""] * 8)[:8]

    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None
    idx, vid, dur, size, pl, count, url, title = parts
    return {"index": int(num(idx) or 0), "id": vid, "duration": num(dur), "size": num(size),
            "playlist": "" if pl in ("NA", "") else pl, "count": int(num(count) or 0),
            "url": "" if url in ("NA", "") else url, "title": title}


def safe_name(text, limit=100):
    """Klasör / dosya adı için Windows'ta geçersiz karakterleri at."""
    out = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in (text or "")).strip(" .")
    return out[:limit] or "playlist"


def blocked(text):
    """Site bot koruması (ör. Cloudflare) yüzünden mi reddetti?"""
    low = (text or "").lower()
    return "cloudflare" in low or "impersonate" in low or "anti-bot" in low


def progress_bytes(line):
    """İlerleme satırından (inen bayt, toplam bayt | None); ilerleme satırı değilse None."""
    if not line.startswith("kamug-progress "):
        return None
    parts = (line.split()[1:] + [None] * 3)[:3]

    def num(s):
        try:
            return float(s)
        except (TypeError, ValueError):
            return None
    got, total, est = (num(x) for x in parts)
    return got, total or est


def parse_line(line):
    """("progress", oran 0-1 | None, hız B/s | None, sıra | None, adet | None) | ("file", yol)
    | ("title", ad) | ("phase", "merge") | None"""
    line = line.strip()
    if line.startswith("kamug-title "):
        return ("title", line[len("kamug-title "):].strip())
    if line.startswith("kamug-progress "):
        parts = line.split()[1:]

        def num(s):
            try:
                return float(s)
            except (TypeError, ValueError):
                return None
        got, total, est, speed, idx, n = (num(p) for p in (parts + [None] * 6)[:6])
        total = total or est
        return ("progress", (got / total) if got is not None and total else None, speed,
                int(idx) if idx else None, int(n) if n else None)
    if line.startswith("kamug-file "):
        return ("file", line[len("kamug-file "):].strip())
    if line.startswith("[Merger]") or line.startswith("[ExtractAudio]"):
        return ("phase", "merge")
    return None


# ---------------------------------------------------------------------- sayfadaki video (yedek yol)
# yt-dlp'nin tanımadığı bazı siteler video adresini sayfaya gömülü oynatıcı verisinde (ör. HTML kodlu JSON) tutar;
# yt-dlp'nin genel yöntemi oraya bakmaz ("Unsupported URL"). Sayfa yt-dlp'nin kendisiyle, tarayıcı gibi görünerek
# alınır (Cloudflare normal isteği reddediyor), içindeki mp4/m3u8/webm adresleri çıkarılır, seçilen kalite indirilir.

def unsupported(text):
    """yt-dlp bu siteyi tanımadı mı (genel yöntem de video bulamadı)?"""
    return "unsupported url" in (text or "").lower()


def page_command(url, cookies=""):
    """Sayfayı indirmeden alır: çalışma klasörüne "*.dump" dosyaları yazılır (QProcess'te o klasörde çalıştır)."""
    return [exe_path(), "--simulate", "--no-playlist", "--write-pages"] + _common(cookies, True) + ["--", url]


_VIDEO_URL = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:mp4|m3u8|webm|mov|m4v)(?:[/?#][^\s\"'<>\\]*)?", re.I)
_SKIP_VIDEO = re.compile(r"preview|trailer|thumb|sprite|teaser|/ads?/|banner", re.I)


def scan_page(text):
    """Sayfa metninden (başlık, [{"url", "height"}]) — yüksek kalite önce. HTML/JSON kaçışları çözülür."""
    import html as _html
    s = text or ""
    for _ in range(3):                  # &amp;quot; gibi iç içe kaçışlar
        u = _html.unescape(s)
        if u == s:
            break
        s = u
    s = s.replace("\\/", "/").replace("\\u0026", "&").replace("\\u002F", "/")
    title = ""
    # içerik tırnağı eşleşen tırnakla biter (başlıktaki kesme işareti ' kesmesin)
    m = (re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=(["\'])(.*?)\1', s, re.I | re.S)
         or re.search(r"<title[^>]*>()([^<]+)</title>", s, re.I))
    if m:
        title = re.split(r"\s+[|\u2013\u2014-]\s+[^|\u2013\u2014-]+$", m.group(2).strip())[0].strip()
    out, seen = [], set()
    for v in _VIDEO_URL.finditer(s):
        u = v.group(0).rstrip(".,;)")
        if u in seen or _SKIP_VIDEO.search(u):
            continue
        seen.add(u)
        h = re.search(r"[_/.-](\d{3,4})p\b", u, re.I)
        out.append({"url": u, "height": int(h.group(1)) if h else 0})
    out.sort(key=lambda c: (c["height"], ".m3u8" in c["url"].lower()), reverse=True)
    return title, out


def direct_ext(url):
    """Sayfadan bulunan adresin dosya uzantısı (m3u8 akışı mp4 olarak birleşir)."""
    m = re.search(r"\.(mp4|m4v|webm|mov|m3u8)(?:[/?#]|$)", url or "", re.I)
    e = m.group(1).lower() if m else "mp4"
    return {"m3u8": "mp4", "m4v": "mp4"}.get(e, e)


def pick_video(cands, quality="best"):
    """Seçilen kaliteye uyan adres: "720" → 720p ya da altındaki en iyisi; "best" → en yüksek."""
    if not cands:
        return None
    known = [c for c in cands if c["height"]]
    if not known:
        return cands[0]["url"]
    if str(quality).isdigit():
        fit = [c for c in known if c["height"] <= int(quality)]
        return (fit[0] if fit else known[-1])["url"]
    return known[0]["url"]


def error_hint(text):
    """Bilinen hatalar için i18n anahtarı: oturum gerekiyor / tarayıcı çerezleri okunamadı."""
    low = (text or "").lower()
    if "cookie" in low and "permission denied" in low:
        return "yt_cookie_locked"           # Chrome / Edge açıkken çerez dosyası kilitli
    if "blocked by network security" in low or "requested user could not be found" in low:
        return "yt_need_login"              # Reddit / Instagram girişsiz isteği reddediyor
    if blocked(text):
        return "yt_blocked"
    if any(k in low for k in ("cookie", "dpapi", "decrypt")) and ("could not" in low or "failed" in low):
        return "yt_cookie_failed"
    if any(k in low for k in ("sign in", "members", "private video", "login", "confirm your age",
                              "authentication is required", "blocked by network security")):
        return "yt_need_login"
    return None


def last_error(text):
    """yt-dlp çıktısından okunur hata satırı."""
    errs = [ln.strip() for ln in (text or "").splitlines() if ln.strip().startswith("ERROR")]
    return (errs[-1] if errs else (text or "").strip()[-300:]).replace("ERROR: ", "")


# ---------------------------------------------------------------------- fotoğraf (gallery-dl)
_NO_VIDEO = ("no video", "no media", "unsupported url", "there is no video", "not a video", "no formats",
             "image post", "photo post", "only images")


def photo_first(url):
    """Doğrudan fotoğraf gösteren linkler (yt-dlp hiç denenmez): TikTok fotoğraf gönderisi, Pinterest, Reddit
    galerisi / resmi, Imgur, tek Instagram hikâyesi / öne çıkanı… Diğerlerinde (Instagram, X, Reddit gönderisi) önce video denenir."""
    low = (url or "").lower()
    from .social import ig_story_link
    return ("tiktok.com/" in low and "/photo/" in low) or ig_story_link(url) or any(
        k in low for k in ("pinterest.", "pin.it/", "i.redd.it/", "preview.redd.it/", "reddit.com/gallery/",
                           "imgur.com/", "flickr.com/", "deviantart.com/"))


def photo_candidate(text):
    """yt-dlp "burada video yok" dediyse (fotoğraf gönderisi olabilir) True."""
    low = (text or "").lower()
    return any(k in low for k in _NO_VIDEO) and not blocked(text)


def gallery_command(url, folder, cookies="", content="all", ids=None):
    """Gönderideki tüm fotoğraf (ve varsa video) dosyaları folder içine. İnen her dosyanın yolu stdout'a bir satır
    olarak yazılır ("# yol" = zaten vardı). ids: yalnızca bu media_id'ler (öne çıkanın içinden seçilen hikâyeler;
    dosya adları bütün öne çıkan inmiş gibi kalır, aynı dosya iki kez inmez)."""
    cmd = [gallery_path(), "-D", folder, "--no-mtime", "-o", "output.mode=pipe", "-o", "output.skip=true",
           # kısa, sıralı adlar: tiktok_7240568259186019630_03.jpg (gönderi metni dosya adına girmesin)
           "-f", _gallery_name(url)]
    if cookies:
        cmd += ["--cookies", cookies] if cookies.lower().endswith(".txt") else ["--cookies-from-browser", cookies]
    from .social import gallery_content_args
    args = gallery_content_args(content)
    if ids:
        vals = []
        for i in ids:
            vals += [repr(str(i))] + ([str(int(i))] if str(i).isdigit() else [])
        expr = f"media_id in ({', '.join(vals)},)"
        args = ["--filter", f"({args[1]}) and ({expr})" if args else expr]
    return cmd + args + ["--", url]


def _gallery_name(url):
    """Dosya adı biçimi. Instagram hikâyelerinde gönderi kimliği kişinin kimliğidir ve sıra her gün değişir:
    ad hikâyenin kendi kimliğinden (instagram_story_3456…jpg), yoksa ikinci hikâye birincinin üstüne "zaten var"
    sayılırdı. Öne çıkanlar: öne çıkanın kimliği + sıra."""
    low = (url or "").lower()
    if "instagram.com/stories/" in low and "/stories/highlights/" not in low:
        return "{category}_story_{media_id|id}.{extension}"
    return "{category}_{tweet_id|post_id|id}{num:?_//>02}.{extension}"


def parse_gallery_line(line):
    """gallery-dl çıktı satırı → inen dosyanın yolu (yoksa None). Yol indirme başlarken yazılır, dosya henüz
    olmayabilir: varlığı iş bitince denetlenir."""
    s = (line or "").strip()
    if s.startswith("# "):
        s = s[2:].strip()
    return s if len(s) > 3 and s[1:3] in (":\\", ":/") and not s.lower().endswith(".part") else None


def gallery_error(text):
    """gallery-dl çıktısından okunur hata satırı."""
    errs = [ln.strip() for ln in (text or "").splitlines() if "error" in ln.lower()]
    return (errs[-1] if errs else (text or "").strip()[-300:])


# ---------------------------------------------------------------- indirmeden izle (akış)
STREAM_QUALITIES = ["best", "1080", "720", "480"]


def stream_command(url, quality="1080", cookies="", impersonate=False):
    """İndirmeden oynatmak için doğrudan adresleri alır (tek JSON satırı, bkz. parse_stream).
    Ses: stereo m4a önce (YouTube'un 5.1 sesi VLC'de açılışı ~5 sn geciktiriyor); aynı çözünürlükte H.264 önce
    (her bilgisayarda donanımla çözülür)."""
    h = "" if quality == "best" else f"[height<={quality}]"
    fmt = f"bv*{h}+ba[ext=m4a][audio_channels<=2]/bv*{h}+ba/b{h}/b"
    res = "res" if quality == "best" else f"res:{quality}"
    cmd = [exe_path(), "--no-playlist", "--no-warnings", "-j", "-f", fmt, "-S", f"{res},fps,vcodec:h264,acodec:m4a"]
    return cmd + _common(cookies, impersonate) + ["--", url]


def parse_stream(text, url=""):
    """yt-dlp -j çıktısı → {page, title, url, audio, headers, video, duration_ms, width, height, thumb, live}
    ya da None. url: görüntünün (yoksa sesin) adresi; audio: ayrı ses akışının adresi (yoksa None)."""
    import json
    d = None
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
                break
            except ValueError:
                continue
    if not isinstance(d, dict):
        return None
    fs = [f for f in (d.get("requested_formats") or [d]) if isinstance(f, dict) and f.get("url")]
    if not fs:
        return None
    vid = next((f for f in fs if f.get("vcodec") != "none"), None)
    aud = next((f for f in fs if f is not vid and f.get("acodec") != "none"), None)
    main = vid or aud
    dur = d.get("duration")
    return {
        "page": d.get("webpage_url") or d.get("original_url") or url,
        "title": d.get("title") or d.get("id") or url,
        "url": main["url"],
        "audio": aud["url"] if vid is not None and aud is not None else None,
        "headers": dict(main.get("http_headers") or d.get("http_headers") or {}),
        "video": vid is not None,
        "duration_ms": int(float(dur) * 1000) if dur else -1,
        "width": int(main.get("width") or d.get("width") or 0),
        "height": int(main.get("height") or d.get("height") or 0),
        "thumb": d.get("thumbnail") or "",
        "live": bool(d.get("is_live")),
    }


def vlc_options(info):
    """Akış için VLC ortam seçenekleri: tarayıcı kimliği, yönlendiren ve ayrı ses akışı."""
    opts = []
    h = {k.lower(): v for k, v in (info.get("headers") or {}).items()}
    if h.get("user-agent"):
        opts.append(":http-user-agent=" + h["user-agent"])
    if h.get("referer"):
        opts.append(":http-referrer=" + h["referer"])
    if info.get("audio"):
        opts.append(":input-slave=" + info["audio"])
    return opts
