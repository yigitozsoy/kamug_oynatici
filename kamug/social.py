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
STEP = 5            # ızgarada bir seferde gösterilen gönderi (gerisi alttaki okla açılır)

_RX_YT_CH = re.compile(r"youtube\.com/(@[^/?#\s]+|channel/[\w-]+|c/[^/?#\s]+|user/[^/?#\s]+)"
                       r"(?:/(videos|shorts|streams|featured|playlists|live))?/?(?:[?#]|$)", re.I)
_RX_TT_USER = re.compile(r"tiktok\.com/@([\w.\-]+)/?(?:[?#]|$)", re.I)
_RX_IG_USER = re.compile(r"instagram\.com/([A-Za-z0-9_.]+)/?(?:(reels|tagged|posts|highlights)/?)?(?:[?#]|$)", re.I)
# instagram.com/stories/kullanici/ (hikâyenin kendisi değil, kişinin hikâyeleri) → profil, Hikâyeler sekmesi
_RX_IG_STORIES = re.compile(r"instagram\.com/stories/([A-Za-z0-9_.]+)/?(?:[?#]|$)", re.I)
_IG_RESERVED = {"p", "reel", "reels", "stories", "explore", "accounts", "direct", "tv", "about", "legal",
                "developer", "web", "challenge", "s"}
_RX_PIN_BOARD = re.compile(r"pinterest\.[a-z.]+/([\w.\-]+)/([\w.\-]+)/?(?:[?#]|$)", re.I)
_RX_PIN_USER = re.compile(r"pinterest\.[a-z.]+/([\w.\-]+)/?(?:[?#]|$)", re.I)
_PIN_RESERVED = {"pin", "search", "ideas", "today", "settings", "business", "_"}
# X / Twitter profili (tek gönderi linki /status/ burada eşleşmez); "netflix.com/ad" gibi adresler eşleşmesin diye
# alan adı başta ya da // sonrasında olmalı
_RX_X_USER = re.compile(r"(?:^|//)(?:www\.|mobile\.)?(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})/?"
                        r"(?:(media|tweets|posts)/?)?(?:[?#]|$)", re.I)
_X_RESERVED = {"home", "explore", "i", "search", "settings", "notifications", "messages", "intent", "share",
               "hashtag", "compose", "login", "logout", "signup", "tos", "privacy", "about", "jobs"}
_RX_REDDIT = re.compile(r"reddit\.com/(r|u|user)/([\w\-]+)/?(?:(top|new|hot|submitted)/?)?(?:[?#]|$)", re.I)

SITE_NAMES = {"youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram", "twitter": "X",
              "pinterest": "Pinterest", "reddit": "Reddit"}
LOGIN_SITES = ("instagram", "twitter")       # oturumsuz liste vermeyen siteler (tarayıcı çerezi gerekir)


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
    m = _RX_IG_STORIES.search(u)
    if m and m.group(1).lower() not in ("highlights", "me"):
        return _ig_profile(m.group(1), "stories")
    m = _RX_IG_USER.search(u)
    if m and m.group(1).lower() not in _IG_RESERVED:
        return _ig_profile(m.group(1), (m.group(2) or "").lower())
    m = _RX_X_USER.search(u)
    if m and m.group(1).lower() not in _X_RESERVED:
        # gallery-dl yalnızca dosyaları verir: medya sekmesi kişinin fotoğraf / videolu gönderileri
        return {"site": "twitter", "user": "@" + m.group(1), "tool": "gallery",
                "tabs": [("media", f"https://x.com/{m.group(1)}/media")]}
    if "pinterest." in low:
        m = _RX_PIN_BOARD.search(u)
        if m and m.group(1).lower() not in _PIN_RESERVED:
            if m.group(2).lower() in ("pins", "_saved", "_created", "boards"):
                return _pin_profile(m.group(1), "pins" if m.group(2).lower() == "pins" else "boards")
            # pano (albüm): pinleri; yanında sahibinin panoları
            return {"site": "pinterest", "user": m.group(2), "tool": "gallery",
                    "tabs": [("pins", u), ("boards", f"https://www.pinterest.com/{m.group(1)}/")]}
        m = _RX_PIN_USER.search(u)
        if m and m.group(1).lower() not in _PIN_RESERVED:
            return _pin_profile(m.group(1))
    m = _RX_REDDIT.search(u)
    if m:
        kind = "r/" if m.group(1).lower() == "r" else "u/"
        return {"site": "reddit", "user": kind + m.group(2), "tool": "gallery", "tabs": [("posts", u)]}
    return None


def _pin_profile(user, want="boards"):
    """Pinterest kullanıcısı: panoları (albümler; kullanıcı sayfası her panoyu ayrı liste olarak verir) ve bütün
    pinleri (/pins/)."""
    tabs = [("boards", f"https://www.pinterest.com/{user}/"), ("pins", f"https://www.pinterest.com/{user}/pins/")]
    tabs.sort(key=lambda tb: tb[0] != want)
    return {"site": "pinterest", "user": user, "tool": "gallery", "tabs": tabs}


def _ig_profile(user, want=""):
    """Instagram profili: gönderiler, reels, hikâyeler (24 saatlik), öne çıkanlar. Linkteki sekme önce."""
    base = f"https://www.instagram.com/{user}/"
    tabs = [("posts", base + "posts/"), ("reels", base + "reels/"),
            ("stories", f"https://www.instagram.com/stories/{user}/"), ("highlights", base + "highlights/")]
    tabs.sort(key=lambda tb: tb[0] != want)
    return {"site": "instagram", "user": "@" + user, "tool": "gallery", "tabs": tabs}


def ig_story_link(url):
    """Tek bir hikâye ya da öne çıkan linki mi (instagram.com/stories/highlights/1/, /stories/ad/123/,
    paylaşım linki /s/aGlnaGxpZ2h0…)? Bunlar fotoğraf gönderisi gibi gallery-dl ile açılır."""
    low = (url or "").lower()
    return "instagram.com/" in low and (bool(re.search(r"instagram\.com/stories/[^/?#]+/\d+", low))
                                        or "instagram.com/s/aglnagxpz2h0" in low)


USER_SITES = ("youtube", "tiktok", "instagram", "twitter", "pinterest", "reddit")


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
    if site == "twitter":
        return f"https://x.com/{n}"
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


def gallery_stream_command(url, start, end, cookies="", cursor=None):
    """gallery_list_command gibi, ama her öğe bulunduğu anda ayrı JSON satırı olarak yazılır: ilk gönderiler
    listenin bitmesi beklenmeden görünür. cursor None değilse (Instagram) aralık yerine sitenin kendi sayfası okunur:
    "" = baştan, dolu = kaldığı yerden; sonraki sayfanın imleci stderr'e yazılır (stream_cursor)."""
    cmd = [gallery_path(), "-v", "-j", "-o", "output.jsonl=true"]
    if cursor is None:
        cmd += ["--range", f"{start}-{end}"]
    else:
        # gallery-dl Instagram'da her istekten önce 6-12 sn bekler (uzun indirmeler için). Burada kullanıcı her
        # bastığında yalnızca 1-2 istek gidiyor: kısa bekleme yeter
        cmd += ["--sleep-request", "1.5-3.0"]
        if cursor:
            cmd += ["-o", "cursor=" + cursor]
    if cookies:
        cmd += ["--cookies", cookies] if cookies.lower().endswith(".txt") else ["--cookies-from-browser", cookies]
    return cmd + ["--", url]


def stream_cursor(line):
    """gallery-dl günlük satırındaki sayfa imleci ("[instagram][debug] Cursor: …") ya da None."""
    m = re.match(r"\[\w+\]\[debug\] Cursor: (\S+)", line or "")
    return m.group(1) if m else None


def ig_page_url(url, uid):
    """Instagram sekmesinin linki kullanıcı numarasıyla: gallery-dl adı numaraya çevirmek için ayrıca istek atmaz."""
    return re.sub(r"(instagram\.com/)[^/?#]+/", lambda m: f"{m.group(1)}id:{uid}/", url, count=1) if uid else url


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


def _board_item(url, kw):
    """Pinterest panosu (gallery-dl alt listesi) → albüm kutusu: adı, pin sayısı, kapak resmi."""
    cov = kw.get("cover_images") if isinstance(kw.get("cover_images"), dict) else {}
    thumb = kw.get("image_cover_hd_url") or next(
        (cov[k].get("url") for k in ("236x", "200x150") if isinstance(cov.get(k), dict) and cov[k].get("url")),
        "") or kw.get("image_cover_url") or ""
    date = ""      # "Fri, 28 Aug 2026 18:02:14 +0000" (ay adı İngilizce; strptime yerele bağlı olduğu için elle)
    parts = str(kw.get("created_at") or "").split()
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    if len(parts) >= 4 and parts[1].isdigit() and parts[3].isdigit() and parts[2].lower()[:3] in months:
        date = f"{parts[3]}{months.index(parts[2].lower()[:3]) + 1:02d}{int(parts[1]):02d}"
    return {"id": "board_" + str(kw.get("id") or url), "title": _clean(kw.get("name") or url, 120), "url": url,
            "thumb": thumb, "duration": None, "views": None, "date": date, "kind": "album",
            "files": int(_num(kw.get("pin_count")) or 0), "media": [], "time": "", "media_id": ""}


def _local_hm(utc):
    """gallery-dl tarihi ("2025-03-01 10:00:00", UTC) → yerel saat "13:00" (hikâyenin atıldığı saat)."""
    import calendar
    try:
        return time.strftime("%H:%M", time.localtime(calendar.timegm(time.strptime(str(utc)[:19],
                                                                                   "%Y-%m-%d %H:%M:%S"))))
    except (ValueError, OverflowError):
        return ""


def parse_gallery_json(text, site="", split=False):
    """gallery-dl -j çıktısı → (gönderiler, dosya sayısı). Aynı gönderinin dosyaları birleştirilir.
    gönderi: parse_profile_line öğesi gibi + media: [(link, uzantı)] (fotoğraf / video / müzik)."""
    data = text if isinstance(text, list) else _load_json(text)
    posts, order, n = {}, [], 0
    for msg in data if isinstance(data, list) else []:
        # 3 = dosya; 6 = alt liste: Pinterest panosu bir albüm kutusu olur, başka alt listeler atlanır
        if isinstance(msg, list) and len(msg) >= 3 and msg[0] == 6 and isinstance(msg[2], dict) \
                and msg[2].get("type") == "board" and isinstance(msg[1], str):
            b = _board_item(msg[1], msg[2])
            if b["id"] not in posts:
                posts[b["id"]] = b
                order.append(b["id"])
            continue
        if not isinstance(msg, list) or len(msg) < 3 or msg[0] != 3 or not isinstance(msg[1], str):
            continue
        link, kw = msg[1], msg[2] if isinstance(msg[2], dict) else {}
        n += 1
        # split: öne çıkanın içi açıldı, her hikâyesi ayrı kutu (indirirken media_id ile süzülür)
        story = site == "instagram" and (kw.get("type") == "story" or split) and kw.get("media_id")
        if story:       # hikâyelerin hepsi aynı "gönderi"de gelir: her hikâye ayrı kutu olsun, ayrı seçilsin
            key = "story_" + str(kw["media_id"])
        else:           # öne çıkan: gönderi = tek bir öne çıkan (içindeki hikâyelerle birlikte)
            key = str(next((kw[k] for k in ("post_shortcode", "post_id", "tweet_id", "shortcode", "pin_id", "id")
                            if kw.get(k)), link))
        ext = str(kw.get("extension") or link.split("?", 1)[0].rsplit(".", 1)[-1]).lower()
        p = posts.get(key)
        if p is None:
            page = kw.get("post_url") or ""
            if story and kw.get("type") == "story":
                owner = kw.get("user") if isinstance(kw.get("user"), dict) else {}
                user = kw.get("username") or owner.get("username") or "_"
                page = f"https://www.instagram.com/stories/{user}/{kw['media_id']}/"
            if not page and site == "instagram" and kw.get("post_shortcode"):
                page = f"https://www.instagram.com/p/{kw['post_shortcode']}/"
            if not page and site == "pinterest" and kw.get("id"):
                page = f"https://www.pinterest.com/pin/{kw['id']}/"
            if not page and site == "tiktok" and kw.get("id"):
                user = (kw.get("author") or {}).get("uniqueId") if isinstance(kw.get("author"), dict) else ""
                page = f"https://www.tiktok.com/@{user or '_'}/photo/{kw['id']}"
            if not page and site == "twitter" and kw.get("tweet_id"):
                au = kw.get("author") if isinstance(kw.get("author"), dict) else {}
                page = f"https://x.com/{au.get('name') or 'i'}/status/{kw['tweet_id']}"
            perm = kw.get("permalink") or ""
            if not page and site == "reddit" and perm:
                page = "https://www.reddit.com" + perm if perm.startswith("/") else perm
            date = str(kw.get("date") or "")[:10].replace("-", "")
            title = "" if story else (kw.get("highlight_title") or kw.get("description") or kw.get("title")
                                      or kw.get("grid_title") or kw.get("caption") or kw.get("content") or key)
            p = {"id": key, "title": _clean(title), "url": page or link, "thumb": "",
                 "duration": _num(kw.get("video_duration") or kw.get("duration")),
                 "views": _num(kw.get("video_view_count") or kw.get("view_count") or kw.get("likes")),
                 "date": date if date.isdigit() else "", "kind": "photo", "files": 0, "media": [],
                 "time": _local_hm(kw.get("date")) if story else "",
                 "media_id": str(kw.get("media_id") or "") if story else ""}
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
                if "pbs.twimg.com/" in th and "name=orig" in th:
                    th = th.replace("name=orig", "name=small")     # ızgaraya küçüğü yeter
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
    """Tek gönderinin gallery-dl -j çıktısı → (fotoğraf linkleri, müzik linki ya da None)."""
    slides, music = post_slides(text)
    return [s["img"] for s in slides if not s["video"]], music


def post_slides(text):
    """Tek gönderinin gallery-dl -j çıktısı → (kareler, müzik linki ya da None). Kare: {img, video}; videoda img
    kapak resmidir (Instagram hikâyesi / öne çıkan), video oynatılacak adres. TikTok collage'ında müzik dosya
    olarak gelmezse gönderi bilgisindeki music.playUrl kullanılır (dinlemek için)."""
    data = _load_json(text)
    slides, music = [], None
    for msg in data if isinstance(data, list) else []:
        if not isinstance(msg, list) or len(msg) < 3 or msg[0] != 3 or not isinstance(msg[1], str):
            continue
        link, kw = msg[1], msg[2] if isinstance(msg[2], dict) else {}
        ext = str(kw.get("extension") or link.split("?", 1)[0].rsplit(".", 1)[-1]).lower()
        if ext in AUDIO_EXT:
            music = music or link
        elif ext in VIDEO_EXT:
            if not link.startswith("ytdl:"):
                slides.append({"img": kw.get("display_url") or kw.get("thumbnail") or "", "video": link})
        else:
            slides.append({"img": link, "video": None})
    if music is None:
        data = _load_json(text)
        for msg in data if isinstance(data, list) else []:
            kw = msg[-1] if isinstance(msg, list) and msg and isinstance(msg[-1], dict) else {}
            mu = kw.get("music") if isinstance(kw.get("music"), dict) else {}
            if mu.get("playUrl"):
                music = mu["playUrl"]
                break
    return slides, music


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
