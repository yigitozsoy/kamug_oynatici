"""Profil / kanal ızgarası için site mantığı: link tanıma, listeleme komutları ve çıktılarının okunması.

YouTube kanalı ve TikTok profili yt-dlp ile, Instagram / Pinterest / Reddit gallery-dl ile listelenir. Liste sayfa
sayfa alınır (PAGE öğe); kullanıcı ızgarada seçtiğini indirir. Instagram oturum ister: tarayıcının çerezleri
(Firefox önerilir) ya da dışa aktarılmış cookies.txt. Uygulama içi tarayıcı yok."""
import json
import re
import time
import urllib.request

from .ytdl import _common, exe_path, gallery_path

PAGE = 30

_RX_YT_CH = re.compile(r"youtube\.com/(@[^/?#\s]+|channel/[\w-]+|c/[^/?#\s]+|user/[^/?#\s]+)"
                       r"(?:/(videos|shorts|streams|featured|playlists|live))?/?(?:[?#]|$)", re.I)
_RX_TT_USER = re.compile(r"tiktok\.com/@([\w.\-]+)/?(?:[?#]|$)", re.I)
_RX_IG_USER = re.compile(r"instagram\.com/([A-Za-z0-9_.]+)/?(?:(reels|tagged|posts)/?)?(?:[?#]|$)", re.I)
_IG_RESERVED = {"p", "reel", "reels", "stories", "explore", "accounts", "direct", "tv", "about", "legal",
                "developer", "web", "challenge", "s"}
_RX_PIN_BOARD = re.compile(r"pinterest\.[a-z.]+/([\w.\-]+)/([\w.\-]+)/?(?:[?#]|$)", re.I)
_RX_PIN_USER = re.compile(r"pinterest\.[a-z.]+/([\w.\-]+)/?(?:[?#]|$)", re.I)
_PIN_RESERVED = {"pin", "search", "ideas", "today", "settings", "business", "_"}
_RX_REDDIT = re.compile(r"reddit\.com/(r|u|user)/([\w\-]+)/?(?:(top|new|hot|submitted)/?)?(?:[?#]|$)", re.I)

SITE_NAMES = {"youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram", "pinterest": "Pinterest",
              "reddit": "Reddit"}


def profile_info(url):
    """Link bir kanal / profil mi? {site, user, tool, tabs: [(anahtar, link)]} ya da None.
    tool: "yt-dlp" | "gallery". tabs[0] varsayılan sekme."""
    u = url or ""
    low = u.lower()
    m = _RX_YT_CH.search(u)
    if m and "/watch" not in low:
        base = "https://www.youtube.com/" + m.group(1)
        user = m.group(1).split("/")[-1]
        tabs = [("videos", base + "/videos"), ("shorts", base + "/shorts"), ("streams", base + "/streams")]
        want = (m.group(2) or "").lower()
        tabs.sort(key=lambda tb: tb[0] != want)        # linkteki sekme önce
        return {"site": "youtube", "user": user, "tool": "yt-dlp", "tabs": tabs}
    m = _RX_TT_USER.search(u)
    if m:
        return {"site": "tiktok", "user": "@" + m.group(1), "tool": "yt-dlp",
                "tabs": [("posts", f"https://www.tiktok.com/@{m.group(1)}")]}
    m = _RX_IG_USER.search(u)
    if m and m.group(1).lower() not in _IG_RESERVED:
        base = f"https://www.instagram.com/{m.group(1)}/"
        tabs = [("posts", base + "posts/"), ("reels", base + "reels/")]
        if (m.group(2) or "").lower() == "reels":
            tabs.reverse()
        return {"site": "instagram", "user": "@" + m.group(1), "tool": "gallery", "tabs": tabs}
    if "pinterest." in low:
        m = _RX_PIN_BOARD.search(u)
        if m and m.group(1).lower() not in _PIN_RESERVED:
            return {"site": "pinterest", "user": m.group(2), "tool": "gallery", "tabs": [("pins", u)]}
        m = _RX_PIN_USER.search(u)
        if m and m.group(1).lower() not in _PIN_RESERVED:
            # kullanıcı sayfası panoları döndürür (her biri ayrı liste): pinlerinin hepsi /pins/ altında
            return {"site": "pinterest", "user": m.group(1), "tool": "gallery",
                    "tabs": [("pins", f"https://www.pinterest.com/{m.group(1)}/pins/")]}
    m = _RX_REDDIT.search(u)
    if m:
        kind = "r/" if m.group(1).lower() == "r" else "u/"
        return {"site": "reddit", "user": kind + m.group(2), "tool": "gallery", "tabs": [("posts", u)]}
    return None


USER_SITES = ("youtube", "tiktok", "instagram", "pinterest", "reddit")


def profile_url(site, name):
    """Klavyeyle yazılan kullanıcı adı → profil linki ("@kanal", "kullanici", Reddit'te "r/ad" ya da "u/ad").
    Ad geçersizse None."""
    n = (name or "").strip().strip("/")
    if site == "reddit":
        low = n.lower()
        kind = "user" if low.startswith(("u/", "user/")) else "r"
        n = n.split("/", 1)[1] if low.startswith(("r/", "u/", "user/")) else n
    n = n.lstrip("@").strip()
    if not n or not re.fullmatch(r"[\w.\-]+", n):
        return None
    if site == "youtube":
        return f"https://www.youtube.com/@{n}"
    if site == "tiktok":
        return f"https://www.tiktok.com/@{n}"
    if site == "instagram":
        return f"https://www.instagram.com/{n}/"
    if site == "pinterest":
        return f"https://www.pinterest.com/{n}/"
    if site == "reddit":
        return f"https://www.reddit.com/{kind}/{n}/"
    return None


def tiktok_photo(url):
    """TikTok fotoğraf (collage / slayt) gönderisi mi?"""
    low = (url or "").lower()
    return "tiktok.com/" in low and "/photo/" in low


# ---------------------------------------------------------------- listeleme komutları
_ITEM_FIELDS = "id,title,url,webpage_url,duration,thumbnail,thumbnails,view_count,timestamp,upload_date,description"
_HEAD_FIELDS = "title,uploader,channel,channel_follower_count,playlist_count,uploader_id,id,thumbnails"


def profile_command(url, start, end, cookies=""):
    """yt-dlp: listenin start..end (1'den başlar) öğeleri, her biri "kamug-item {json}" satırı; sonunda
    "kamug-head {json}" (kanal adı, takipçi). --lazy-playlist: sonraki sayfalar istenmeden durur."""
    return ([exe_path(), "--flat-playlist", "--ignore-errors", "--no-warnings", "--lazy-playlist",
             "-I", f"{start}:{end}",
             "-O", "video:kamug-item %(.{" + _ITEM_FIELDS + "})j",
             "-O", "playlist:kamug-head %(.{" + _HEAD_FIELDS + "})j"]
            + _common(cookies) + ["--", url])


def gallery_list_command(url, start, end, cookies=""):
    """gallery-dl: dosyaları indirmeden listeler (JSON). Aralık dosya sırasıdır (bir gönderide birden çok dosya)."""
    cmd = [gallery_path(), "-j", "--range", f"{start}-{end}"]
    if cookies:
        cmd += ["--cookies", cookies] if cookies.lower().endswith(".txt") else ["--cookies-from-browser", cookies]
    return cmd + ["--", url]


def post_files_command(url, cookies=""):
    """Tek gönderinin dosyaları (indirmeden): collage önizlemesi için fotoğraf ve müzik adresleri."""
    return gallery_list_command(url, 1, 60, cookies)


def gallery_content_args(content):
    """Fotoğraf gönderisinden ne inecek: photos | music | all. Müzik dosyası TikTok'ta mp3 / m4a gelir."""
    exts = "('mp3', 'm4a', 'aac', 'ogg', 'opus')"
    if content == "photos":
        return ["--filter", f"extension not in {exts}"]
    if content == "music":
        return ["--filter", f"extension in {exts}"]
    return []


# ---------------------------------------------------------------- çıktıları okuma
def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


_THUMB_IDS = ("originCover", "cover")     # TikTok: originCover ~100 KB, cover ~230 KB, dynamicCover hareketli


def _best_thumb(d):
    th = d.get("thumbnails") or []
    if isinstance(th, list) and th:
        by_id = {x.get("id"): x.get("url") for x in th if isinstance(x, dict) and x.get("url")}
        for k in _THUMB_IDS:
            if by_id.get(k):
                return by_id[k]
        # ızgara için 300-800 px genişlik yeter (veri harcamasın); boyutu bilinmiyorsa ortadaki
        sized = [x for x in th if isinstance(x, dict) and x.get("url") and _num(x.get("width"))]
        if sized:
            ok = [x for x in sized if 300 <= _num(x["width"]) <= 800]
            return min(ok or sized, key=lambda x: abs(_num(x["width"]) - 480))["url"]
        urls = [x.get("url") for x in th if isinstance(x, dict) and x.get("url")]
        if urls:
            return urls[len(urls) // 2] if len(urls) > 2 else urls[-1]
    return d.get("thumbnail") or ""


def _clean(text, limit=200):
    return " ".join(str(text or "").split())[:limit]


def parse_profile_line(line, site=""):
    """yt-dlp profil satırı → ("item", öğe) | ("head", başlık) | None.
    öğe: {id, title, url, thumb, duration, views, date (YYYYMMDD), kind (video | short | photo), files}"""
    line = (line or "").strip()
    for tag in ("kamug-item ", "kamug-head "):
        if not line.startswith(tag):
            continue
        try:
            d = json.loads(line[len(tag):])
        except ValueError:
            return None
        if not isinstance(d, dict):
            return None
        if tag == "kamug-head ":
            return ("head", {"name": _clean(d.get("channel") or d.get("uploader") or d.get("title"), 80),
                             "followers": _num(d.get("channel_follower_count")),
                             "count": _num(d.get("playlist_count")), "avatar": _best_thumb(d)})
        vid = str(d.get("id") or "")
        page = d.get("webpage_url") or d.get("url") or ""
        if site == "youtube" and vid and not page.startswith("http"):
            page = f"https://www.youtube.com/watch?v={vid}"
        if not page.startswith("http") and site == "tiktok" and vid:
            page = f"https://www.tiktok.com/@_/video/{vid}"
        kind = "short" if "/shorts/" in page else ("photo" if "/photo/" in page else "video")
        if site == "tiktok" and not _num(d.get("duration")):
            kind = "photo"           # fotoğraf (collage) gönderisi listede /video/ linkiyle ve süresiz gelir
        date = str(d.get("upload_date") or "")
        if not date and _num(d.get("timestamp")):
            date = time.strftime("%Y%m%d", time.gmtime(_num(d["timestamp"])))
        return ("item", {"id": vid, "title": _clean(d.get("title") or d.get("description") or vid), "url": page,
                         "thumb": _best_thumb(d), "duration": _num(d.get("duration")),
                         "views": _num(d.get("view_count")), "date": date, "kind": kind, "files": 0, "media": []})
    return None


VIDEO_EXT = {"mp4", "webm", "mov", "mkv", "m4v", "m3u8"}
AUDIO_EXT = {"mp3", "m4a", "aac", "ogg", "opus", "wav"}


def _load_json(text):
    text = text or ""
    try:
        return json.loads(text)
    except ValueError:
        # önünde / arkasında uyarı satırları olabilir ("[tiktok][info] …" da köşeli parantezle başlar)
        m = re.search(r"^\[\s*$|^\[\s*\[", text, re.M)
        a, b = (m.start() if m else -1), text.rfind("]")
        try:
            return json.loads(text[a:b + 1]) if a >= 0 and b > a else []
        except ValueError:
            return []


def parse_gallery_json(text, site=""):
    """gallery-dl -j çıktısı → (gönderiler, dosya sayısı). Aynı gönderinin dosyaları birleştirilir.
    gönderi: parse_profile_line öğesi gibi + media: [(link, uzantı)] (fotoğraf / video / müzik)."""
    data = _load_json(text)
    posts, order, n = {}, [], 0
    for msg in data if isinstance(data, list) else []:
        # 3 = dosya; 6 = alt liste (ör. kullanıcının panoları) atlanır, yoksa her pano bir "gönderi" olurdu
        if not isinstance(msg, list) or len(msg) < 3 or msg[0] != 3 or not isinstance(msg[1], str):
            continue
        link, kw = msg[1], msg[2] if isinstance(msg[2], dict) else {}
        n += 1
        key = str(next((kw[k] for k in ("post_shortcode", "post_id", "shortcode", "pin_id", "id") if kw.get(k)),
                       link))
        ext = str(kw.get("extension") or link.split("?", 1)[0].rsplit(".", 1)[-1]).lower()
        p = posts.get(key)
        if p is None:
            page = kw.get("post_url") or ""
            if not page and site == "instagram" and kw.get("post_shortcode"):
                page = f"https://www.instagram.com/p/{kw['post_shortcode']}/"
            if not page and site == "pinterest" and kw.get("id"):
                page = f"https://www.pinterest.com/pin/{kw['id']}/"
            if not page and site == "tiktok" and kw.get("id"):
                user = (kw.get("author") or {}).get("uniqueId") if isinstance(kw.get("author"), dict) else ""
                page = f"https://www.tiktok.com/@{user or '_'}/photo/{kw['id']}"
            perm = kw.get("permalink") or ""
            if not page and site == "reddit" and perm:
                page = "https://www.reddit.com" + perm if perm.startswith("/") else perm
            date = str(kw.get("date") or "")[:10].replace("-", "")
            title = kw.get("description") or kw.get("title") or kw.get("grid_title") or kw.get("caption") or key
            p = {"id": key, "title": _clean(title), "url": page or link, "thumb": "",
                 "duration": _num(kw.get("video_duration") or kw.get("duration")),
                 "views": _num(kw.get("video_view_count") or kw.get("view_count") or kw.get("likes")),
                 "date": date if date.isdigit() else "", "kind": "photo", "files": 0, "media": []}
            posts[key] = p
            order.append(key)
        p["media"].append((link, ext))
        if ext not in AUDIO_EXT:
            p["files"] += 1
        if ext in VIDEO_EXT or kw.get("video_url"):
            p["kind"] = "video"
        if not p["thumb"]:
            imgs = kw.get("images") if isinstance(kw.get("images"), dict) else {}
            pin = next((imgs[k].get("url") for k in ("474x", "736x", "236x")
                        if isinstance(imgs.get(k), dict) and imgs[k].get("url")), "")
            th = pin or kw.get("display_url") or kw.get("thumbnail") or kw.get("thumbnail_url") or ""
            if not th and ext not in VIDEO_EXT and ext not in AUDIO_EXT:
                th = link
            p["thumb"] = th
    return [posts[k] for k in order], n


def gallery_errors(text):
    """gallery-dl -j çıktısındaki hata mesajları (hatalar stdout'taki JSON'a -1 türüyle yazılır)."""
    data = _load_json(text)
    out = []
    for msg in data if isinstance(data, list) else []:
        if isinstance(msg, list) and msg and msg[0] == -1 and isinstance(msg[-1], dict):
            out.append(str(msg[-1].get("message") or msg[-1].get("error") or ""))
    return [e for e in out if e]


def post_media(text):
    """Tek gönderinin gallery-dl -j çıktısı → (fotoğraf linkleri, müzik linki ya da None). TikTok collage'ında
    müzik dosya olarak gelmezse gönderi bilgisindeki music.playUrl kullanılır (dinlemek için)."""
    posts, _n = parse_gallery_json(text)
    photos, music = [], None
    for p in posts:
        for link, ext in p["media"]:
            if ext in AUDIO_EXT:
                music = music or link
            elif ext not in VIDEO_EXT:
                photos.append(link)
    if music is None:
        data = _load_json(text)
        for msg in data if isinstance(data, list) else []:
            kw = msg[-1] if isinstance(msg, list) and msg and isinstance(msg[-1], dict) else {}
            mu = kw.get("music") if isinstance(kw.get("music"), dict) else {}
            if mu.get("playUrl"):
                music = mu["playUrl"]
                break
    return photos, music


THUMB_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0 Safari/537.36")
REFERERS = {"tiktok": "https://www.tiktok.com/", "instagram": "https://www.instagram.com/",
            "pinterest": "https://www.pinterest.com/", "reddit": "https://www.reddit.com/"}


def fetch_bytes(url, referer="", limit=8 * 1024 * 1024, timeout=20):
    """Küçük resim için basit HTTP GET (iş parçacığında çağrılır). Hata olursa OSError."""
    headers = {"User-Agent": THUMB_UA}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def human_count(n, lang="tr"):
    """1234 → 1,2 B (tr) / 1.2K (en)."""
    if n is None:
        return ""
    n = float(n)
    for div, tr, en in ((1e9, " Mr", "B"), (1e6, " Mn", "M"), (1e3, " B", "K")):
        if n >= div:
            v = f"{n / div:.1f}".rstrip("0").rstrip(".")
            return (v.replace(".", ",") + tr) if lang == "tr" else v + en
    return str(int(n))
