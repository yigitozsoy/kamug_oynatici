"""Bulut depolama linkleri: herkese açık paylaşımların listelenmesi ve indirilmesi (Qt yok; iş parçacığında çalışır).

Google Drive, Mega, Dropbox, OneDrive, MediaFire, Gofile, Облако Mail.ru, Yandex Disk, pCloud, Pixeldrain.
Hepsi hesapsız: sitelerin kendi paylaşım sayfasının kullandığı adresler. Yalnızca linki olan herkesin görebildiği
dosyalar açılır. Gofile'ın listesini ve indirmesini gallery-dl yapar (sitenin denetimi sık değişiyor).

Kullanım: s = open_link(url); title, items = s.list(); s.list(item) klasörün içi; download(s, item, klasör).
Öğe: {"id", "name", "dir", "size" (bilinmiyorsa None), "date" (YYYY-AA-GG ya da ""), "thumb", ...siteye özel}."""
import base64
import ctypes
import html
import http.client
import http.cookiejar
import json
import os
import re
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
SITE_NAMES = {"gdrive": "Google Drive", "mega": "Mega", "dropbox": "Dropbox", "onedrive": "OneDrive",
              "mediafire": "MediaFire", "gofile": "Gofile", "mailru": "Cloud Mail.ru", "yandex": "Yandex Disk",
              "pcloud": "pCloud", "pixeldrain": "Pixeldrain"}
PASSWORD_SITES = ("gofile", "pcloud")
CHUNK = 256 * 1024
_q = urllib.parse.quote


class CloudError(Exception):
    """code: i18n anahtarının sonu (cl_err_<code>); detail: sitenin kendi sözü."""

    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


# ---------------------------------------------------------------------- link tanıma
_H = r"^https?://(?:www\.)?"
_RX = [
    ("gdrive", re.compile(_H + r"(?:drive|docs)\.google\.com/(?:.*?/)?(?:folders/|folderview\?|d/|open\?|uc\?)", re.I)),
    ("gdrive", re.compile(_H + r"drive\.usercontent\.google\.com/download\?", re.I)),
    ("mega", re.compile(_H + r"mega(?:\.co)?\.nz/(?:folder/|file/|#F?!)[\w-]", re.I)),
    ("dropbox", re.compile(_H + r"dropbox\.com/(?:scl/f[io]|sh|s)/\w", re.I)),
    ("onedrive", re.compile(_H + r"(?:1drv\.ms/\w|onedrive\.live\.com/.*[?&](?:id|resid|redeem|authkey)=)", re.I)),
    ("mediafire", re.compile(_H + r"mediafire\.com/(?:folder/|file/|file_premium/|view/|\?)\w", re.I)),
    ("gofile", re.compile(_H + r"gofile\.io/d/[\w-]", re.I)),
    ("mailru", re.compile(_H + r"cloud\.mail\.ru/public/\w+/\w", re.I)),
    ("yandex", re.compile(_H + r"(?:disk(?:\.360)?\.yandex\.[a-z.]+|yadi\.sk)/(?:[di]/|public\?)", re.I)),
    ("pcloud", re.compile(r"^https?://(?:\w+\.)?pcloud\.(?:link|com)/(?:#page=)?publink/?(?:show)?.*[?&]code=\w", re.I)),
    ("pixeldrain", re.compile(_H + r"pixeldrain\.(?:com|net|dev)/[uld]/\w", re.I)),
]


def site_of(url):
    """Bulut depolama linkiyse sitenin anahtarı, değilse None."""
    for site, rx in _RX:
        if rx.search(url or ""):
            return site
    return None


def file_name(name):
    """Sitenin verdiği ad → güvenli dosya / klasör adı (yol ayırıcı, "..", ayrılmış adlar yok; uzantı korunur)."""
    out = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in str(name or "")).strip().rstrip(". ")
    if not out.strip("."):
        out = "dosya"
    base, ext = os.path.splitext(out)
    if len(ext) > 12:
        base, ext = out, ""
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", base, re.I):
        base = "_" + base
    return base[:120 - len(ext)].rstrip(". ") + ext


def _item(id_, name, is_dir=False, size=None, date="", thumb="", **extra):
    try:
        size = int(size) if size not in (None, "") else None
    except (TypeError, ValueError):
        size = None
    return {"id": str(id_), "name": str(name or id_), "dir": bool(is_dir), "size": None if is_dir else size,
            "date": str(date or "")[:10], "thumb": thumb or "", **extra}


def _day(ts):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts))) if ts else ""
    except (ValueError, OSError, OverflowError, TypeError):
        return ""


# ---------------------------------------------------------------------- HTTP
def _learn_root(url):
    """Windows kök sertifikaları gerektikçe indirir, Python ise yalnızca inmiş olanları görür (pCloud'da oluyor).
    Windows'un kendi curl'ü siteye bir kez bağlanınca kök yerine gelir; doğrulama hiçbir zaman kapatılmaz."""
    p = urllib.parse.urlsplit(url)
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    try:
        subprocess.run([exe, "-sI", "-m", "10", f"https://{p.hostname}/"], capture_output=True, timeout=15,
                       creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError):
        pass


class Http:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self._make()

    def _make(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar),
                                              urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        self.op.addheaders = []

    def open(self, url, data=None, headers=None, timeout=25):
        url = _q(url, safe="%/:=&?~#+!$,;'@()*[]")          # adresteki boşluk / Türkçe harf
        h = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8", **(headers or {})}
        for last in (False, True):
            try:
                return self.op.open(urllib.request.Request(url, data=data, headers=h), timeout=timeout)
            except urllib.error.HTTPError:
                raise
            except urllib.error.URLError as e:
                if last or not isinstance(e.reason, ssl.SSLCertVerificationError):
                    raise
                _learn_root(url)
                self._make()

    def text(self, url, data=None, headers=None, limit=20_000_000):
        with self.open(url, data, headers) as r:
            return r.read(limit).decode("utf-8", "replace")

    def json(self, url, data=None, headers=None, errors_ok=False):
        try:
            return json.loads(self.text(url, data, headers))
        except urllib.error.HTTPError as e:
            if not errors_ok:
                raise
            try:
                return json.loads(e.read(100_000).decode("utf-8", "replace"))
            except ValueError:
                raise e from None


def error_code(e):
    """Hata → (kod, ayrıntı): pencere bunu okunur cümleye çevirir."""
    if isinstance(e, CloudError):
        return e.code, e.detail
    if isinstance(e, urllib.error.HTTPError):
        return {404: "gone", 410: "gone", 401: "private", 403: "private", 429: "quota", 509: "quota"}.get(
            e.code, "site"), f"HTTP {e.code}"
    if isinstance(e, (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, ssl.SSLError)):
        return "net", str(getattr(e, "reason", e))
    if isinstance(e, OSError):
        return "disk", str(e)
    return "site", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------------- siteler
class Site:
    site = ""
    streams = True          # doğrudan adres VLC'de indirmeden oynar mı

    def __init__(self, url, password=""):
        self.url = url
        self.password = password
        self.http = Http()

    def list(self, folder=None):
        """(başlık, öğeler); folder None = linkin kendisi. Tek dosya linki tek öğe döndürür."""
        raise NotImplementedError

    def direct(self, item):
        """İndirme adresi: (url, başlıklar). Süreli olabilir, indirmeden hemen önce istenir."""
        raise NotImplementedError

    def decryptor(self, item):
        """Şifreli sitelerde f(bayt, konum) → bayt (yoksa None)."""
        return None


class GDrive(Site):
    site = "gdrive"
    _DOCS = {"document": ("docx", "document"), "spreadsheets": ("xlsx", "spreadsheets"),
             "presentation": ("pptx", "presentation")}

    def _qs(self):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.url).query))

    def list(self, folder=None):
        if folder is None:
            m = re.search(r"/folders/([\w-]+)", self.url)
            fid = m[1] if m else self._qs().get("id") if "folderview" in self.url else None
            if not fid:
                return self._single()
        else:
            fid = folder["id"]
        rk = (folder or {}).get("rk") or self._qs().get("resourcekey", "")
        page = self.http.text("https://drive.google.com/embeddedfolderview?id=" + _q(fid)
                              + (f"&resourcekey={_q(rk)}" if rk else ""))
        title = re.search(r"<title>(.*?)</title>", page, re.S)
        if "flip-entries" not in page:
            raise CloudError("private" if "accounts.google.com" in page else "gone")
        return html.unescape(title[1]).strip() if title else "", self.parse(page)

    @classmethod
    def parse(cls, page):
        out = []
        for part in page.split('<div class="flip-entry" ')[1:]:
            href = re.search(r'<a href="([^"]+)"', part)
            name = re.search(r'flip-entry-title">(.*?)</div>', part, re.S)
            if not href or not name:
                continue
            link = html.unescape(href[1])
            m = re.search(r"/(?:folders|d)/([\w-]+)", link)
            if not m:
                continue
            is_dir = "/folders/" in link
            rk = re.search(r"resourcekey=([\w-]+)", link)
            img = re.search(r'flip-entry-thumb"><img src="([^"]+)"', part)
            doc = re.search(r"docs\.google\.com/(\w+)/d/", link)
            name = html.unescape(re.sub(r"<[^>]+>", "", name[1])).strip()
            kind = doc[1] if doc and doc[1] in cls._DOCS else ""
            if kind and not name.lower().endswith("." + cls._DOCS[kind][0]):
                name += "." + cls._DOCS[kind][0]            # Google belgesi Office dosyası olarak iner
            out.append(_item(m[1], name, is_dir, thumb=html.unescape(img[1]) if img else "", doc=kind,
                             rk=rk[1] if rk else ""))
        return out

    def _single(self):
        m = re.search(r"docs\.google\.com/(\w+)/(?:u/\d+/)?d/([\w-]+)", self.url)
        kind = m[1] if m and m[1] in self._DOCS else ""
        m = re.search(r"/d/([\w-]+)", self.url)
        fid = m[1] if m else self._qs().get("id")
        if not fid:
            raise CloudError("gone")
        it = _item(fid, fid, doc=kind, rk=self._qs().get("resourcekey", ""))
        with self.open(it) as r:                 # ad ve boyut indirme yanıtının başlığından
            it["name"] = _disposition(r.headers) or fid
            n = r.headers.get("Content-Length")
            it["size"] = int(n) if n and n.isdigit() else None
        return it["name"], [it]

    def direct(self, item):
        if item.get("doc"):
            ext, app = self._DOCS[item["doc"]]
            tail = f"export/{ext}" if app == "presentation" else f"export?format={ext}"
            return f"https://docs.google.com/{app}/d/{_q(item['id'])}/{tail}", {}
        url = f"https://drive.usercontent.google.com/download?id={_q(item['id'])}&export=download&confirm=t"
        return url + (f"&resourcekey={_q(item['rk'])}" if item.get("rk") else ""), {}

    def open(self, item, headers=None):
        """İndirme yanıtı. Dosya yerine sayfa gelirse: büyük dosya onayı formu ya da kota / izin iletisi."""
        url, h = self.direct(item)
        for _i in range(2):
            r = self.http.open(url, headers={**h, **(headers or {})})
            if r.headers.get("Content-Disposition"):
                return r
            page = r.read(500_000).decode("utf-8", "replace")
            r.close()
            form = re.search(r'<form[^>]+id="download-form"[^>]+action="([^"]+)"', page)
            if not form:
                raise CloudError("quota" if "quota" in page.lower() else "private")
            fields = re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', page)
            url = html.unescape(form[1]) + "?" + urllib.parse.urlencode({k: html.unescape(v) for k, v in fields})
        raise CloudError("private")


def _disposition(headers):
    """Content-Disposition → dosya adı."""
    cd = headers.get("Content-Disposition") or ""
    m = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", cd, re.I)
    if m:
        return urllib.parse.unquote(m[1].strip())
    m = re.search(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', cd, re.I) or re.search(r"filename\s*=\s*([^;]+)", cd, re.I)
    if not m:
        return ""
    name = m[1].strip()
    try:
        return name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


# ------------------------------------------------- Mega (dosyalar AES ile şifreli; Windows'un bcrypt'i çözer)
class Aes:
    """Tek anahtarlı AES-128 ECB (Windows CNG). CBC ve CTR bunun üstüne numpy ile kurulur."""

    def __init__(self, key):
        b = self.b = ctypes.WinDLL("bcrypt")
        self.alg, self.key = ctypes.c_void_p(), ctypes.c_void_p()
        self._ok(b.BCryptOpenAlgorithmProvider(ctypes.byref(self.alg), ctypes.c_wchar_p("AES"), None, 0))
        mode = ctypes.create_unicode_buffer("ChainingModeECB")
        self._ok(b.BCryptSetProperty(self.alg, ctypes.c_wchar_p("ChainingMode"), mode, ctypes.sizeof(mode), 0))
        self._ok(b.BCryptGenerateSymmetricKey(self.alg, ctypes.byref(self.key), None, 0, bytes(key), len(key), 0))

    @staticmethod
    def _ok(status):
        if status:
            raise OSError(f"bcrypt 0x{status & 0xffffffff:08x}")

    def _run(self, fn, data):
        out, n = ctypes.create_string_buffer(len(data)), ctypes.c_ulong()
        self._ok(fn(self.key, bytes(data), ctypes.c_ulong(len(data)), None, None, 0, out,
                    ctypes.c_ulong(len(data)), ctypes.byref(n), 0))
        return out.raw

    def encrypt(self, data):
        return self._run(self.b.BCryptEncrypt, data)

    def decrypt(self, data):
        return self._run(self.b.BCryptDecrypt, data)

    def cbc_decrypt(self, data):
        """Sıfır IV ile CBC."""
        plain, prev = self.decrypt(data), b"\0" * 16 + data[:-16]
        return bytes(a ^ b for a, b in zip(plain, prev))

    def ctr(self, nonce, data, offset):
        """CTR: sayaç bloğu = nonce (8 bayt) + blok numarası (8 bayt, büyük uçlu)."""
        import numpy as np
        first, skip = divmod(offset, 16)
        n = (skip + len(data) + 15) // 16
        blocks = np.empty((n, 2), dtype=">u8")
        blocks[:, 0] = int.from_bytes(nonce, "big")
        blocks[:, 1] = np.arange(first, first + n, dtype=np.uint64)
        stream = np.frombuffer(self.encrypt(blocks.tobytes()), np.uint8)[skip:skip + len(data)]
        return (np.frombuffer(data, np.uint8) ^ stream).tobytes()

    def __del__(self):
        try:
            if self.key:
                self.b.BCryptDestroyKey(self.key)
            if self.alg:
                self.b.BCryptCloseAlgorithmProvider(self.alg, 0)
        except Exception:
            pass


def _b64(s):
    s = s.replace(",", "").strip()
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Mega(Site):
    site = "mega"
    streams = False

    def __init__(self, url, password=""):
        super().__init__(url, password)
        m = re.search(r"/(folder|file)/([\w-]+)(?:#([\w-]+))?(?:/(folder|file)/([\w-]+))?", url) \
            or re.search(r"#(F?)!([\w-]+)(?:!([\w-]+))?(?:!([\w-]+))?", url)
        g = m.groups()
        self.folder = g[0] in ("folder", "F")
        self.handle, key = g[1], g[2]
        self.sub = g[-1] if len(g) == 5 or self.folder else None
        if not key:
            raise CloudError("key")
        self.key = _b64(key)
        if len(self.key) != (16 if self.folder else 32):
            raise CloudError("key")
        self.nodes = None

    def _api(self, req, folder=None):
        url = "https://g.api.mega.co.nz/cs?id=%d" % (time.time_ns() % 1_000_000_000)
        if folder:
            url += "&n=" + folder
        for wait in (0.5, 1, 2, 4, None):
            r = json.loads(self.http.text(url, json.dumps([req]).encode(), {"Content-Type": "application/json"},
                                          limit=200_000_000))
            r = r[0] if isinstance(r, list) and r else r
            if r != -3 or wait is None:         # -3: sunucu meşgul, biraz sonra yeniden
                break
            time.sleep(wait)
        if isinstance(r, int):
            raise CloudError({-9: "gone", -16: "gone", -17: "quota", -11: "private", -14: "key"}.get(r, "site"),
                             f"Mega {r}")
        return r

    @staticmethod
    def file_key(k):
        """32 baytlık düğüm anahtarı → (AES anahtarı, CTR nonce)."""
        return bytes(a ^ b for a, b in zip(k[:16], k[16:])), k[16:24]

    @staticmethod
    def attrs(data, key):
        raw = _b64(data)
        plain = Aes(key).cbc_decrypt(raw[:len(raw) // 16 * 16]).rstrip(b"\0")
        if not plain.startswith(b"MEGA{"):
            raise CloudError("key")
        return json.loads(plain[4:].decode("utf-8", "replace"))

    def _load(self):
        r = self._api({"a": "f", "c": 1, "r": 1, "ca": 1}, self.handle)
        aes, self.nodes = Aes(self.key), []
        root = r["f"][0]["h"] if r.get("f") else ""
        self.root = root
        for n in r.get("f", []):
            keys = dict(p.split(":", 1) for p in (n.get("k") or "").split("/") if ":" in p)
            enc = keys.get(root) or next(iter(keys.values()), "")
            try:
                raw = _b64(enc)
                k = aes.decrypt(raw)
                is_dir = n["t"] != 0
                ak = k[:16] if is_dir else self.file_key(k)[0]
                name = self.attrs(n["a"], ak).get("n") or n["h"]
            except (CloudError, OSError, ValueError, KeyError):
                if n["h"] == root:
                    raise CloudError("key") from None
                continue
            self.nodes.append(_item(n["h"], name, is_dir, n.get("s"), _day(n.get("ts")), parent=n.get("p"),
                                    key=k.hex()))

    def list(self, folder=None):
        if not self.folder:
            r = self._api({"a": "g", "p": self.handle})
            name = self.attrs(r["at"], self.file_key(self.key)[0]).get("n") or self.handle
            return name, [_item(self.handle, name, False, r.get("s"), key=self.key.hex())]
        if self.nodes is None:
            self._load()
        fid = folder["id"] if folder else self.sub or self.root
        me = next((n for n in self.nodes if n["id"] == fid), None)
        if me is not None and not me["dir"]:
            return me["name"], [me]
        return me["name"] if me else "", [n for n in self.nodes if n["parent"] == fid]

    def direct(self, item):
        r = self._api({"a": "g", "g": 1, "ssl": 2, "n" if self.folder else "p": item["id"]},
                      self.handle if self.folder else None)
        if not r.get("g"):
            raise CloudError("quota" if r.get("e") in (-17, -509) else "site", f"Mega {r.get('e')}")
        return r["g"], {}

    def decryptor(self, item):
        key, nonce = self.file_key(bytes.fromhex(item["key"]))
        aes = Aes(key)
        return lambda data, pos: aes.ctr(nonce, data, pos)


class Dropbox(Site):
    site = "dropbox"

    def list(self, folder=None):
        if folder is None:
            with self.http.open(self.url) as r:         # /sh/ → /scl/fo/ yönlendirmesi + "t" çerezi
                url = r.geturl()
                page = r.read(3_000_000).decode("utf-8", "replace")
            p = urllib.parse.urlsplit(url)
            if "/login" in p.path:
                raise CloudError("private")
            qs = dict(urllib.parse.parse_qsl(p.query))
            m = re.search(r"/scl/fo/([^/]+)/([^/?]+)(?:/([^?]+))?", url)
            if not m:
                if not re.search(r"/(?:scl/fi|s)/", p.path) or "No Access" in page[:20000]:
                    raise CloudError("gone")
                it = _item(url, urllib.parse.unquote(p.path.rstrip("/").split("/")[-1]), href=url)
                return it["name"], [it]
            token = {"linkKey": m[1], "secureHash": m[2], "subPath": "", "rlkey": qs.get("rlkey", ""),
                     "linkType": "c"}
        else:
            token = folder["token"]
        title, items, voucher = "", [], None
        t = next((c.value for c in self.http.jar if c.name == "t"), "")
        for _page in range(200):
            d = {"is_xhr": "true", "t": t, "link_key": token.get("linkKey"), "secure_hash": token.get("secureHash"),
                 "link_type": token.get("linkType") or "c", "sub_path": token.get("subPath") or "",
                 "rlkey": token.get("rlkey") or ""}
            if voucher:
                d["voucher"] = voucher
            try:
                j = self.http.json("https://www.dropbox.com/list_shared_link_folder_entries",
                                   urllib.parse.urlencode(d).encode(),
                                   {"Referer": self.url, "Origin": "https://www.dropbox.com",
                                    "X-Requested-With": "XMLHttpRequest"})
            except urllib.error.HTTPError as e:
                raise CloudError("private" if e.code in (400, 401, 403) else "gone", f"HTTP {e.code}") from None
            title = title or (j.get("folder") or {}).get("filename") or ""
            seen = {i["id"] for i in items}
            new = [i for i in self.parse(j) if i["id"] not in seen]
            items += new
            voucher = j.get("next_request_voucher")
            if not j.get("has_more_entries") or not voucher or not new:
                break
        return title, items

    @staticmethod
    def parse(j):
        out = []
        for e, tok in zip(j.get("entries") or [], j.get("share_tokens") or []):
            href = e.get("href") or ""
            c = ((e.get("preview") or {}).get("content") or {})
            thumb = c.get("poster_url_tmpl") or c.get("src") or e.get("thumbnail_url_tmpl") or ""
            out.append(_item(href, e.get("filename"), e.get("is_dir"), e.get("bytes"), _day(e.get("ts")),
                             thumb + ("" if "?" in thumb else "?size=256x256&size_mode=3")
                             if thumb.startswith("https://") else "", href=href, token=tok))
        return out

    def direct(self, item):
        p = urllib.parse.urlsplit(item["href"])
        qs = [(k, v) for k, v in urllib.parse.parse_qsl(p.query) if k not in ("dl", "raw", "st", "e")]
        return urllib.parse.urlunsplit(p._replace(query=urllib.parse.urlencode(qs + [("dl", "1")]))), {}


class OneDrive(Site):
    site = "onedrive"
    API = "https://my.microsoftpersonalcontent.com/_api/v2.0"
    APP = "5cbed6ac-a083-4e14-b191-b4ba07653de2"         # paylaşım sayfasının kendi (herkese açık) uygulama kimliği

    def _get(self, url):
        if not getattr(self, "token", None) or time.time() > self.until:
            r = self.http.json("https://api-badgerp.svc.ms/v1.0/token", json.dumps({"appId": self.APP}).encode(),
                               {"Content-Type": "application/json"})
            self.token, self.until = r["token"], time.time() + 1800
        return self.http.json(url, headers={"Authorization": "Badger " + self.token, "Prefer": "autoredeem"})

    def list(self, folder=None):
        title = ""
        if folder is None:
            link = self.url
            m = re.search(r"[?&]redeem=([\w-]+)", link)
            if m:
                link = _b64(m[1]).decode("utf-8", "replace")
            enc = base64.urlsafe_b64encode(link.encode()).decode().rstrip("=")
            me = self._get(f"{self.API}/shares/u!{enc}/driveitem?$expand=thumbnails")
            title = me.get("name") or ""
            if "folder" not in me:
                return title, self.parse([me])
            folder = self.parse([me])[0]
        url = f"{self.API}/drives/{folder['drive']}/items/{_q(folder['id'])}/children?$expand=thumbnails&$top=200"
        items = []
        while url:
            j = self._get(url)
            items += self.parse(j.get("value") or [])
            url = j.get("@odata.nextLink")
        return title or folder["name"], items

    @staticmethod
    def parse(rows):
        out = []
        for c in rows:
            th = (c.get("thumbnails") or [{}])[0]
            out.append(_item(c["id"], c.get("name"), "folder" in c, c.get("size"), c.get("lastModifiedDateTime"),
                             (th.get("medium") or th.get("small") or {}).get("url", ""),
                             drive=(c.get("parentReference") or {}).get("driveId", "")))
        return out

    def direct(self, item):
        j = self._get(f"{self.API}/drives/{item['drive']}/items/{_q(item['id'])}")
        url = j.get("@content.downloadUrl")
        if not url:
            raise CloudError("private")
        return url, {}


class MediaFire(Site):
    site = "mediafire"
    API = "https://www.mediafire.com/api/1.5/"

    def _api(self, path, **kw):
        kw["response_format"] = "json"
        r = self.http.json(self.API + path + "?" + urllib.parse.urlencode(kw), errors_ok=True).get("response") or {}
        if r.get("result") != "Success":
            code = {110: "gone", 112: "gone", 114: "private"}.get(int(r.get("error") or 0), "site")
            raise CloudError(code, r.get("message") or "")
        return r

    def list(self, folder=None):
        title = folder["name"] if folder else ""
        if folder is None:
            m = re.search(r"/folder/(\w+)", self.url)
            if not m:
                m = re.search(r"/(?:file|file_premium|view)/(\w+)|\?(\w+)", self.url)
                key = m[1] or m[2]
                try:
                    info = self._api("file/get_info.php", quick_key=key)["file_info"]
                    return info.get("filename") or key, self.parse_files([info])
                except CloudError:
                    if not m[2]:
                        raise                       # "?anahtar" klasör de olabilir
            fid = m[1] or m[2]
            title = (self._api("folder/get_info.php", folder_key=fid).get("folder_info") or {}).get("name") or ""
        else:
            fid = folder["id"]
        items = []
        for kind in ("folders", "files"):
            for chunk in range(1, 200):
                c = self._api("folder/get_content.php", folder_key=fid, content_type=kind, chunk=chunk,
                              chunk_size=1000).get("folder_content") or {}
                if kind == "folders":
                    items += [_item(f["folderkey"], f.get("name"), True, date=f.get("created"))
                              for f in c.get("folders") or []]
                else:
                    items += self.parse_files(c.get("files") or [])
                if c.get("more_chunks") != "yes":
                    break
        return title, items

    @staticmethod
    def parse_files(rows):
        return [_item(f["quickkey"], f.get("filename"), False, f.get("size"), f.get("created"),
                      page=(f.get("links") or {}).get("normal_download") or "") for f in rows]

    @staticmethod
    def parse_page(page):
        m = re.search(r'data-scrambled-url="([^"]+)"', page)
        if m:
            return base64.b64decode(m[1] + "=" * (-len(m[1]) % 4)).decode("utf-8", "replace")
        m = re.search(r'href="(https?://download[^"]+)"', page)
        return html.unescape(m[1]) if m else None

    def direct(self, item):
        url = self.parse_page(self.http.text(item.get("page") or f"https://www.mediafire.com/file/{item['id']}/"))
        if not url:
            raise CloudError("site")
        return url, {"Referer": "https://www.mediafire.com/"}


class MailRu(Site):
    site = "mailru"

    def _list(self, web):
        items, off, head = [], 0, {}
        while True:
            j = self.http.json("https://cloud.mail.ru/api/v4/public/list?weblink=" + _q(web, safe="")
                               + f"&sort=name&order=asc&offset={off}&limit=500&version=4")
            head = head or j
            rows = j.get("list") or []
            items += self.parse(rows)
            off += len(rows)
            total = sum((j.get("count") or {}).get(k) or 0 for k in ("folders", "files"))
            if len(rows) == 0 or off >= total:
                return head, items

    @staticmethod
    def parse(rows):
        return [_item(f["weblink"], f.get("name"), (f.get("type") or f.get("kind")) == "folder", f.get("size"),
                      _day(f.get("mtime"))) for f in rows]

    def list(self, folder=None):
        web = folder["id"] if folder else urllib.parse.unquote(
            re.search(r"/public/([^?#]+)", self.url)[1]).rstrip("/")
        try:
            head, items = self._list(web)
        except urllib.error.HTTPError as e:
            if e.code != 404 or web.count("/") < 2:
                raise
            head, items = {}, []                    # klasörün içindeki tek dosyanın linki: üst klasörde ara
        if head.get("type", head.get("kind")) == "file":
            return head.get("name") or "", self.parse([head])
        if not head:
            items = [i for i in self._list(web.rsplit("/", 1)[0])[1] if i["id"] == web]
            if not items:
                raise CloudError("gone")
            return items[0]["name"], items
        return head.get("name") or "", items

    def direct(self, item):
        d = self.http.json("https://cloud.mail.ru/api/v2/dispatcher")
        base = d["body"]["weblink_get"][0]["url"]
        return base.rstrip("/") + "/" + _q(item["id"]), {"Referer": "https://cloud.mail.ru/public/" + _q(item["id"])}


class Yandex(Site):
    site = "yandex"
    API = "https://cloud-api.yandex.net/v1/disk/public/resources"

    def __init__(self, url, password=""):
        super().__init__(url, password)
        p = urllib.parse.urlsplit(url)
        self.path = "/"
        if "/public" in p.path:
            self.key = dict(urllib.parse.parse_qsl(p.query)).get("hash", url)
        else:
            parts = p.path.strip("/").split("/")
            self.key = f"https://{p.netloc}/" + "/".join(parts[:2])
            if len(parts) > 2:
                self.path = "/" + urllib.parse.unquote("/".join(parts[2:]))

    def _get(self, path, off=0):
        return self.http.json(self.API + "?" + urllib.parse.urlencode(
            {"public_key": self.key, "path": path, "limit": 500, "offset": off, "preview_size": "M", "sort": "name"}))

    @staticmethod
    def parse(rows):
        return [_item(f.get("path") or "/", f.get("name"), f.get("type") == "dir", f.get("size"), f.get("modified"),
                      f.get("preview")) for f in rows]

    def list(self, folder=None):
        path = folder["id"] if folder else self.path
        j = self._get(path)
        if j.get("type") != "dir":
            return j.get("name") or "", self.parse([j])
        items = []
        while True:
            e = j.get("_embedded") or {}
            rows = e.get("items") or []
            items += self.parse(rows)
            if not rows or len(items) >= (e.get("total") or 0):
                return j.get("name") or "", items
            j = self._get(path, len(items))

    def direct(self, item):
        q = {"public_key": self.key}
        if item["id"] != "/":
            q["path"] = item["id"]
        return self.http.json(self.API + "/download?" + urllib.parse.urlencode(q))["href"], {}


class PCloud(Site):
    site = "pcloud"

    def __init__(self, url, password=""):
        super().__init__(url, password)
        self.code = re.search(r"[?&]code=(\w+)", url)[1]
        host = urllib.parse.urlsplit(url).hostname or ""
        self.api = "https://eapi.pcloud.com/" if host.startswith("e.") else "https://api.pcloud.com/"
        self.start = (re.search(r"#folder=(\d+)", url) or [None, None])[1]
        self.meta = None

    def _call(self, method, **kw):
        kw["code"] = self.code
        if self.password:
            kw["linkpassword"] = self.password
        r = self.http.json(self.api + method + "?" + urllib.parse.urlencode(kw), errors_ok=True)
        n = r.get("result")
        if n:
            code = {2258: "password", 1125: "password", 7001: "gone", 7002: "gone", 7004: "gone", 7005: "gone",
                    2009: "gone", 7014: "quota"}.get(n, "site")
            raise CloudError(code, r.get("error") or "")
        return r

    def list(self, folder=None):
        if self.meta is None:
            try:
                self.meta = self._call("showpublink")["metadata"]
            except CloudError as e:
                if e.code != "gone":
                    raise
                # link ABD / Avrupa veri merkezinden birinde: öbürüne de sor
                self.api = "https://api.pcloud.com/" if "eapi" in self.api else "https://eapi.pcloud.com/"
                self.meta = self._call("showpublink")["metadata"]
        fid = folder["id"] if folder else self.start
        node = self._find(self.meta, fid) if fid else self.meta
        node = node or self.meta
        if not node.get("isfolder"):
            return node.get("name") or "", self.parse([node])
        return node.get("name") or "", self.parse(node.get("contents") or [])

    def _find(self, node, fid):
        if str(node.get("folderid")) == str(fid):
            return node
        for c in node.get("contents") or []:
            r = self._find(c, fid) if c.get("isfolder") else None
            if r:
                return r
        return None

    def parse(self, rows):
        out = []
        for f in rows:
            is_dir = bool(f.get("isfolder"))
            m = re.search(r"(\d{1,2}) (\w{3}) (\d{4})", f.get("modified") or "")
            mon = "JanFebMarAprMayJunJulAugSepOctNovDec".find(m[2]) if m else -1
            date = f"{m[3]}-{mon // 3 + 1:02d}-{int(m[1]):02d}" if mon >= 0 else ""
            fid = f.get("folderid") if is_dir else f.get("fileid")
            thumb = f"{self.api}getpubthumb?code={self.code}&fileid={fid}&size=240x160" if f.get("thumb") else ""
            out.append(_item(fid, f.get("name"), is_dir, f.get("size"), date, thumb))
        return out

    def direct(self, item):
        r = self._call("getpublinkdownload", fileid=item["id"], forcedownload=1)
        return "https://" + r["hosts"][0] + r["path"], {}


class Pixeldrain(Site):
    site = "pixeldrain"
    ROOT = "https://pixeldrain.com/api/"

    def list(self, folder=None):
        m = re.search(r"/([uld])/([^?#]+)", self.url)
        kind, rest = m[1], urllib.parse.unquote(m[2]).rstrip("/")
        if kind == "d" or folder:
            j = self.http.json(self.ROOT + "filesystem/" + _q(folder["id"] if folder else rest) + "?stat")
            node = j["path"][j.get("base_index") or 0]
            if node.get("type") != "dir":
                return node.get("name") or "", self.parse_fs([node])
            return node.get("name") or "", self.parse_fs(j.get("children") or [])
        if kind == "l":
            j = self.http.json(self.ROOT + "list/" + _q(rest))
            return j.get("title") or "", self.parse_files(j.get("files") or [])
        # /u/ virgülle birden çok dosya olabilir
        rows = [self.http.json(self.ROOT + f"file/{_q(i)}/info") for i in rest.split(",") if i]
        return rows[0].get("name") or "", self.parse_files(rows)

    def parse_files(self, rows):
        return [_item(f["id"], f.get("name"), False, f.get("size"), f.get("date_upload"),
                      self.ROOT + f"file/{f['id']}/thumbnail", fs=False) for f in rows]

    def parse_fs(self, rows):
        out = []
        for f in rows:
            path, is_dir = f["path"].lstrip("/"), f.get("type") == "dir"
            out.append(_item(path, f.get("name"), is_dir, f.get("file_size"), f.get("modified"),
                             "" if is_dir else self.ROOT + "filesystem/" + _q(path) + "?thumbnail", fs=True))
        return out

    def direct(self, item):
        if item.get("fs"):
            return self.ROOT + "filesystem/" + _q(item["id"]) + "?attach", {}
        return self.ROOT + "file/" + _q(item["id"]) + "?download", {}


class Gofile(Site):
    """gallery-dl listeler ve indirir. Site misafir oturumu ister; onu gallery-dl açar ve saklar."""
    site = "gofile"
    streams = False

    def _cmd(self, *args):
        from .ytdl import gallery_path
        cmd = [gallery_path(), "--config-ignore"]
        if self.password:
            cmd += ["-o", "password=" + self.password]
        return cmd + list(args)

    def list(self, folder=None):
        url = "https://gofile.io/d/" + folder["id"] if folder else self.url
        try:
            p = subprocess.run(self._cmd("-j", "--", url), capture_output=True, timeout=90, creationflags=0x08000000,
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise CloudError("net", "gallery-dl") from None
        title, items = self.parse(p.stdout.decode("utf-8", "replace"))
        for i in items:
            i["src"] = url
        return title or (folder or {}).get("name", ""), items

    @staticmethod
    def parse(text):
        try:
            rows = json.loads(text)
        except ValueError:
            raise CloudError("site", text.strip()[-200:]) from None
        title, items = "", []
        for r in rows:
            if r[0] == -1:
                msg = f"{r[1].get('error', '')}: {r[1].get('message', '')}"
                low = msg.lower()
                raise CloudError("password" if "password" in low else "gone" if "notfound" in low else "site", msg)
            kw = r[-1] if isinstance(r[-1], dict) else {}
            if r[0] == 2:
                title = kw.get("name") or title
            elif r[0] in (3, 6):
                items.append(_item(kw.get("id"), kw.get("name"), r[0] == 6, kw.get("size"),
                                   _day(kw.get("createTime"))))
        return title, items

    def direct(self, item):
        raise CloudError("site")

    def fetch(self, item, dest, progress, cancelled):
        """Tek dosyayı dest'e indir. gallery-dl ilerleme yazmaz: büyüyen .part dosyasına bakılır."""
        folder, name = os.path.split(dest)
        tmp = name + ".gofile"
        fmt = tmp.replace("{", "{{").replace("}", "}}")
        cmd = self._cmd("-D", folder, "--no-mtime", "-f", fmt, "--filter", f"id == {item['id']!r}", "--", item["src"])
        full = os.path.join(folder, tmp)
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                             creationflags=0x08000000)
        err = []
        reader = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)
        reader.start()
        try:
            while p.poll() is None:
                if cancelled():
                    raise Cancelled
                try:
                    progress(os.path.getsize(full + ".part"), item["size"])
                except OSError:
                    pass
                time.sleep(0.3)
            reader.join(2)
            if not os.path.isfile(full):
                text = (err[0] if err else b"").decode("utf-8", "replace").strip()
                raise CloudError("site", text.splitlines()[-1] if text else "gallery-dl")
            os.replace(full, dest)
        finally:
            if p.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True,
                               creationflags=0x08000000)
                p.wait(5)
            for f in (full, full + ".part"):
                _remove(f)


SITES = {c.site: c for c in (GDrive, Mega, Dropbox, OneDrive, MediaFire, Gofile, MailRu, Yandex, PCloud, Pixeldrain)}


def open_link(url, password=""):
    site = site_of(url)
    if site is None:
        raise CloudError("gone")
    return SITES[site](url, password)


# ---------------------------------------------------------------------- indirme
class Cancelled(Exception):
    pass


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _mark_web(path):
    """Tarayıcılar gibi "internetten indi" işareti: indirilen program / arşiv açılırken Windows denetlesin.
    Medya dosyalarına konmaz (her açılışta uyarı sorulmasın)."""
    from .formats import is_media
    if is_media(path):
        return
    try:
        with open(path + ":Zone.Identifier", "w", encoding="ascii") as f:
            f.write("[ZoneTransfer]\r\nZoneId=3\r\n")
    except OSError:
        pass


_names = threading.Lock()


def _reserve(folder, name, size):
    """(yol, zaten var mı). Aynı ad ve boyutta dosya varsa yeniden inmez; farklıysa "ad (2)". Yer .part ile tutulur."""
    base, ext = os.path.splitext(name)
    with _names:
        os.makedirs(folder, exist_ok=True)
        for i in range(1, 1000):
            path = os.path.join(folder, name if i == 1 else f"{base} ({i}){ext}")
            if os.path.exists(path):
                if size is not None and os.path.isfile(path) and os.path.getsize(path) == size:
                    return path, True
                continue
            if os.path.exists(path + ".part"):
                continue
            open(path + ".part", "xb").close()
            return path, False
    raise OSError(name)


def download(s, item, folder, progress=lambda got, total: None, cancelled=lambda: False):
    """Dosyayı folder içine indirir, yolunu döndürür. Bağlantı koparsa kaldığı yerden sürer (4 deneme)."""
    dest, exists = _reserve(folder, file_name(item["name"]), item["size"])
    if exists:
        return dest
    part = dest + ".part"
    try:
        if hasattr(s, "fetch"):
            s.fetch(item, dest, progress, cancelled)
        else:
            _http_download(s, item, part, progress, cancelled)
            os.replace(part, dest)
    finally:
        _remove(part)
    _mark_web(dest)
    return dest


def _http_download(s, item, part, progress, cancelled):
    dec = s.decryptor(item)
    got, total, fails = 0, item["size"], 0
    with open(part, "r+b") as f:
        while True:
            if cancelled():
                raise Cancelled
            try:
                head = {"Range": f"bytes={got}-"} if got else {}
                if hasattr(s, "open"):
                    r = s.open(item, head)
                else:
                    url, h = s.direct(item)
                    r = s.http.open(url, headers={**h, **head})
                with r:
                    if (r.headers.get("Content-Type") or "").startswith("text/html") \
                            and not r.headers.get("Content-Disposition") \
                            and not item["name"].lower().endswith((".html", ".htm")):
                        raise CloudError("site", "HTML")            # dosya yerine site sayfası geldi
                    if got and r.status != 206:                     # kaldığı yerden vermedi: baştan
                        got = 0
                    n = r.headers.get("Content-Length")
                    if n and n.isdigit() and not r.headers.get("Content-Encoding"):
                        total = got + int(n)
                    f.seek(got)
                    f.truncate()
                    while True:
                        if cancelled():
                            raise Cancelled
                        data = r.read(CHUNK)
                        if not data:
                            break
                        f.write(dec(data, got) if dec else data)
                        got += len(data)
                        fails = 0
                        progress(got, total)
                if total is None or got >= total:
                    return
                raise ConnectionError(f"{got} / {total}")
            except (urllib.error.HTTPError, CloudError):
                raise
            except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, ssl.SSLError):
                fails += 1
                if fails > 4:
                    raise
                for _i in range(fails * 10):
                    if cancelled():
                        raise Cancelled from None
                    time.sleep(0.2)


def walk(s, item, sub="", cancelled=lambda: False, depth=0):
    """Seçilen öğe → (dosya, alt klasör yolu) çiftleri; klasörler içleriyle birlikte gezilir."""
    if not item["dir"]:
        yield item, sub
        return
    if depth > 30:
        return
    if cancelled():
        raise Cancelled
    sub = os.path.join(sub, file_name(item["name"]))
    for it in s.list(item)[1]:
        yield from walk(s, it, sub, cancelled, depth + 1)
