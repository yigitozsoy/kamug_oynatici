"""Salt okunur belge okuyucuları (Qt widget'ı içermez, iş parçacığında güvenli).

Desteklenen biçimler:
- Metin / kod / Markdown
- Word (.docx), OpenDocument (.odt, .ods, .odp), Zengin metin (.rtf)
- Sunum (.pptx, .odp)
- E-kitap (.epub)
- Çizgi roman arşivi (.cbz, .cbr)
- Tablo (.xlsx, .xlsm, .xls, .ods, .csv, .tsv)
- E-posta (.eml) ve takvim (.ics)
"""
import base64
import bz2
import csv
import email
import gzip
import html
import io
import json
import lzma
import mimetypes
import os
import posixpath
import re
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

from .formats import ext_of
from .i18n import t

MAX_TEXT_MB = 5
MAX_SHEET_ROWS = 50_000
MAX_SHEET_COLS = 200
MAX_EMBED_IMG_BYTES = 2 * 1024 * 1024

_COMIC_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".jxl"}
_WIN_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _natural_key(s: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", s)]


def _data_uri(raw: bytes, name: str = "", mime: str = "") -> str:
    if not raw or len(raw) > MAX_EMBED_IMG_BYTES:
        return ""
    if not mime:
        mime, _ = mimetypes.guess_type(name)
    if not mime or not mime.startswith("image/"):
        if raw.startswith(b"\x89PNG"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8"):
            mime = "image/jpeg"
        elif raw.startswith(b"GIF8"):
            mime = "image/gif"
        elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return ""
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


# ------------------------------------------------------------------ Düz metin
def read_text_file(path: str, max_mb: int = MAX_TEXT_MB):
    """Metin dosyasını güvenli biçimde okur -> (metin, kesildi_mi).

    UTF-16/UTF-32 BOM'larını (Windows .txt/.reg/.ini) tanır; Qt'nin metni erken kesmemesi için
    ikili NUL baytlarını temizler.
    """
    limit = max_mb * 1024 * 1024
    with open(path, "rb") as f:
        raw = f.read(limit + 1)
    truncated = len(raw) > limit
    if truncated:
        raw = raw[:limit]
    text = None
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        try:
            text = raw.decode("utf-32")
        except UnicodeDecodeError:
            text = None
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = raw.decode("utf-16")
        except UnicodeDecodeError:
            text = None
    if text is None:
        for enc in ("utf-8-sig", "utf-8", "cp1254", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", errors="replace")
    if "\x00" in text:
        text = text.replace("\x00", " ")
    return text, truncated


# ------------------------------------------------------------------ DOCX
def read_docx_html(path: str) -> str:
    """DOCX dosyasının paragraf, başlık ve tablolarını ek kütüphane olmadan HTML'e çevirir."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{W}body")
    if body is None:
        return ""
    out = []

    def para_html(p):
        style = ""
        ppr = p.find(f"{W}pPr")
        if ppr is not None:
            ps = ppr.find(f"{W}pStyle")
            if ps is not None:
                style = ps.attrib.get(f"{W}val", "")
        chunks = []
        for r in p.findall(f".//{W}r"):
            texts = [el.text or "" for el in r.findall(f"{W}t")]
            if not texts:
                if r.find(f"{W}br") is not None:
                    chunks.append("<br/>")
                continue
            s = html.escape("".join(texts))
            rpr = r.find(f"{W}rPr")
            if rpr is not None:
                if rpr.find(f"{W}b") is not None:
                    s = f"<b>{s}</b>"
                if rpr.find(f"{W}i") is not None:
                    s = f"<i>{s}</i>"
                if rpr.find(f"{W}u") is not None:
                    s = f"<u>{s}</u>"
            chunks.append(s)
        txt = "".join(chunks).strip()
        if not txt:
            return ""
        sl = style.lower()
        if "heading1" in sl or sl == "title":
            return f"<h1>{txt}</h1>"
        if "heading2" in sl or sl == "subtitle":
            return f"<h2>{txt}</h2>"
        if "heading3" in sl:
            return f"<h3>{txt}</h3>"
        return f"<p>{txt}</p>"

    for child in body:
        if child.tag == f"{W}p":
            h = para_html(child)
            if h:
                out.append(h)
        elif child.tag == f"{W}tbl":
            rows_h = []
            for tr in child.findall(f"{W}tr"):
                cells = []
                for tc in tr.findall(f"{W}tc"):
                    ps = [para_html(p) for p in tc.findall(f"{W}p")]
                    cells.append(f"<td>{''.join(ps)}</td>")
                if cells:
                    rows_h.append(f"<tr>{''.join(cells)}</tr>")
            if rows_h:
                out.append(f"<table border='1' cellspacing='0' cellpadding='6'>{''.join(rows_h)}</table>")
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ ODT / ODP ortak yardımcılar
_ODF_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_ODF_TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_ODF_DRAW = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
_ODF_OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
_ODF_PRES = "{urn:oasis:names:tc:opendocument:xmlns:presentation:1.0}"
_XLINK = "{http://www.w3.org/1999/xlink}"


def _odf_inline_text(el) -> str:
    parts = []
    if el.text:
        parts.append(html.escape(el.text))
    for ch in el:
        tag = ch.tag
        if tag == f"{_ODF_TEXT}line-break":
            parts.append("<br/>")
        elif tag == f"{_ODF_TEXT}tab":
            parts.append("&nbsp;&nbsp;&nbsp;&nbsp;")
        elif tag == f"{_ODF_TEXT}s":
            cnt = int(ch.attrib.get(f"{_ODF_TEXT}c", "1") or 1)
            parts.append("&nbsp;" * min(cnt, 32))
        else:
            parts.append(_odf_inline_text(ch))
        if ch.tail:
            parts.append(html.escape(ch.tail))
    return "".join(parts)


def _odf_table_html(tbl) -> str:
    rows_h = []
    for tr in tbl.findall(f"{_ODF_TABLE}table-row"):
        cells = []
        for tc in tr.findall(f"{_ODF_TABLE}table-cell"):
            ps = [_odf_inline_text(p) for p in tc.findall(f"{_ODF_TEXT}p")]
            cells.append(f"<td>{'<br/>'.join(p for p in ps if p)}</td>")
        if cells:
            rows_h.append(f"<tr>{''.join(cells)}</tr>")
    if not rows_h:
        return ""
    return f"<table border='1' cellspacing='0' cellpadding='6' style='margin:8px 0;'>{''.join(rows_h)}</table>"


def _odf_images_html(el, zf: zipfile.ZipFile) -> str:
    imgs = []
    for img in el.findall(f".//{_ODF_DRAW}image"):
        href = img.attrib.get(f"{_XLINK}href", "")
        if href and href in zf.namelist():
            uri = _data_uri(zf.read(href), href)
            if uri:
                imgs.append(f"<p><img src='{uri}' style='max-width:100%;'/></p>")
    return "".join(imgs)


def read_odt_html(path: str) -> str:
    """OpenDocument metin (.odt) dosyasını HTML'e çevirir."""
    with zipfile.ZipFile(path, "r") as zf:
        root = ET.fromstring(zf.read("content.xml"))
        body = root.find(f".//{_ODF_OFFICE}text")
        if body is None:
            return f"<p><i>{html.escape(t('doc_empty'))}</i></p>"
        out = []

        def emit_block(el):
            tag = el.tag
            if tag == f"{_ODF_TEXT}h":
                lvl = max(1, min(4, int(el.attrib.get(f"{_ODF_TEXT}outline-level", "1") or 1)))
                txt = _odf_inline_text(el).strip()
                if txt:
                    out.append(f"<h{lvl}>{txt}</h{lvl}>")
            elif tag == f"{_ODF_TEXT}p":
                imgs = _odf_images_html(el, zf)
                txt = _odf_inline_text(el).strip()
                if txt:
                    out.append(f"<p>{txt}</p>")
                if imgs:
                    out.append(imgs)
            elif tag == f"{_ODF_TEXT}list":
                items = []
                for li in el.findall(f"{_ODF_TEXT}list-item"):
                    ps = [_odf_inline_text(p).strip() for p in li.findall(f".//{_ODF_TEXT}p")]
                    joined = "<br/>".join(p for p in ps if p)
                    if joined:
                        items.append(f"<li>{joined}</li>")
                if items:
                    out.append(f"<ul>{''.join(items)}</ul>")
            elif tag == f"{_ODF_TABLE}table":
                th = _odf_table_html(el)
                if th:
                    out.append(th)

        for child in body:
            emit_block(child)
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


def read_odp_html(path: str) -> str:
    """OpenDocument sunum (.odp) dosyasını slayt kartları halinde HTML'e çevirir."""
    with zipfile.ZipFile(path, "r") as zf:
        root = ET.fromstring(zf.read("content.xml"))
        pages = root.findall(f".//{_ODF_OFFICE}presentation/{_ODF_DRAW}page")
        total = len(pages)
        cards = []
        for idx, page in enumerate(pages, 1):
            parts = []
            notes_parts = []
            for child in page:
                if child.tag == f"{_ODF_PRES}notes":
                    for p in child.findall(f".//{_ODF_TEXT}p"):
                        txt = _odf_inline_text(p).strip()
                        if txt:
                            notes_parts.append(f"<p>{txt}</p>")
                elif child.tag == f"{_ODF_DRAW}frame":
                    cls = child.attrib.get(f"{_ODF_PRES}class", "")
                    imgs = _odf_images_html(child, zf)
                    if imgs:
                        parts.append(imgs)
                    for tbl in child.findall(f".//{_ODF_TABLE}table"):
                        th = _odf_table_html(tbl)
                        if th:
                            parts.append(th)
                    for tb in child.findall(f"{_ODF_DRAW}text-box"):
                        for sub in tb:
                            if sub.tag == f"{_ODF_TEXT}p":
                                txt = _odf_inline_text(sub).strip()
                                if txt:
                                    parts.append(f"<h2>{txt}</h2>" if cls == "title" else f"<p>{txt}</p>")
                            elif sub.tag == f"{_ODF_TEXT}list":
                                lis = []
                                for li in sub.findall(f"{_ODF_TEXT}list-item"):
                                    ps = [_odf_inline_text(p).strip() for p in li.findall(f".//{_ODF_TEXT}p")]
                                    j = "<br/>".join(p for p in ps if p)
                                    if j:
                                        lis.append(f"<li>{j}</li>")
                                if lis:
                                    parts.append(f"<ul>{''.join(lis)}</ul>")
            cards.append(_slide_card_html(idx, total, "".join(parts), "".join(notes_parts)))
    return "\n".join(cards) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ PPTX
def _slide_card_html(idx: int, total: int, body_html: str, notes_html: str = "") -> str:
    hdr = html.escape(t("doc_slide_n", n=idx, total=total))
    notes_block = ""
    if notes_html:
        nlbl = html.escape(t("doc_notes"))
        notes_block = (
            f"<div style='margin-top:12px; padding-top:8px; border-top:1px dashed rgba(128,128,128,0.35); "
            f"opacity:0.8; font-size:90%;'><b>{nlbl}:</b>{notes_html}</div>"
        )
    content = body_html or f"<p><i>—</i></p>"
    return (
        "<div style='border:1px solid rgba(128,128,128,0.32); border-radius:8px; "
        "padding:14px 18px; margin:0 0 16px 0;'>"
        f"<div style='font-size:85%; opacity:0.65; margin-bottom:8px;'>{hdr}</div>"
        f"{content}{notes_block}</div>"
    )


def _pptx_rels(zf: zipfile.ZipFile, part_path: str) -> dict:
    """Bir OOXML parçasının .rels dosyasını {rId: (type, target_zip_path)} olarak okur."""
    d, name = posixpath.split(part_path)
    rels_path = posixpath.join(d, "_rels", name + ".rels")
    if rels_path not in zf.namelist():
        return {}
    out = {}
    root = ET.fromstring(zf.read(rels_path))
    for rel in root:
        rid = rel.attrib.get("Id", "")
        rtype = rel.attrib.get("Type", "")
        target = rel.attrib.get("Target", "")
        if not rid or not target:
            continue
        if rel.attrib.get("TargetMode", "").lower() == "external":
            resolved = target
        else:
            resolved = posixpath.normpath(posixpath.join(d, target))
        out[rid] = (rtype, resolved)
    return out


def _pptx_para_html(p, A: str) -> str:
    chunks = []
    for ch in p:
        if ch.tag == f"{A}r":
            t_el = ch.find(f"{A}t")
            if t_el is None or not t_el.text:
                continue
            s = html.escape(t_el.text)
            rpr = ch.find(f"{A}rPr")
            if rpr is not None:
                if rpr.attrib.get("b") in ("1", "true"):
                    s = f"<b>{s}</b>"
                if rpr.attrib.get("i") in ("1", "true"):
                    s = f"<i>{s}</i>"
                if rpr.attrib.get("u") not in (None, "", "none"):
                    s = f"<u>{s}</u>"
            chunks.append(s)
        elif ch.tag == f"{A}br":
            chunks.append("<br/>")
        elif ch.tag == f"{A}fld":
            t_el = ch.find(f"{A}t")
            if t_el is not None and t_el.text:
                chunks.append(html.escape(t_el.text))
    return "".join(chunks).strip()


def read_pptx_html(path: str) -> str:
    """PowerPoint (.pptx) slaytlarını, tablolarını, görsellerini ve notlarını HTML'e çevirir."""
    P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        slide_paths = []
        if "ppt/presentation.xml" in names:
            pres_rels = _pptx_rels(zf, "ppt/presentation.xml")
            pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
            for sld_id in pres_root.findall(f".//{P}sldIdLst/{P}sldId"):
                rid = sld_id.attrib.get(f"{R}id", "")
                if rid in pres_rels and pres_rels[rid][1] in names:
                    slide_paths.append(pres_rels[rid][1])
        if not slide_paths:
            slide_paths = sorted(
                (n for n in names if re.match(r"^ppt/slides/slide\d+\.xml$", n)),
                key=_natural_key,
            )

        total = len(slide_paths)
        cards = []
        for idx, spath in enumerate(slide_paths, 1):
            sroot = ET.fromstring(zf.read(spath))
            srels = _pptx_rels(zf, spath)
            parts = []

            sp_tree = sroot.find(f".//{P}cSld/{P}spTree")
            nodes = list(sp_tree) if sp_tree is not None else []
            for node in nodes:
                if node.tag == f"{P}sp":
                    ph = node.find(f".//{P}nvSpPr/{P}nvPr/{P}ph")
                    ph_type = ph.attrib.get("type", "") if ph is not None else ""
                    if ph_type in ("sldNum", "ftr", "dt"):
                        continue
                    is_title = ph_type in ("title", "ctrTitle")
                    tx = node.find(f"{P}txBody")
                    if tx is None:
                        continue
                    for p in tx.findall(f"{A}p"):
                        txt = _pptx_para_html(p, A)
                        if not txt:
                            continue
                        if is_title:
                            parts.append(f"<h2>{txt}</h2>")
                        else:
                            ppr = p.find(f"{A}pPr")
                            lvl = int(ppr.attrib.get("lvl", "0") or 0) if ppr is not None else 0
                            pad = lvl * 18
                            parts.append(f"<p style='margin-left:{pad}px;'>{txt}</p>")
                elif node.tag == f"{P}pic":
                    blip = node.find(f".//{A}blip")
                    if blip is not None:
                        rid = blip.attrib.get(f"{R}embed", "")
                        if rid in srels and srels[rid][1] in names:
                            target = srels[rid][1]
                            uri = _data_uri(zf.read(target), target)
                            if uri:
                                parts.append(f"<p><img src='{uri}' style='max-width:100%;'/></p>")
                elif node.tag == f"{P}graphicFrame":
                    for tbl in node.findall(f".//{A}tbl"):
                        rows_h = []
                        for tr in tbl.findall(f"{A}tr"):
                            cells = []
                            for tc in tr.findall(f"{A}tc"):
                                ps = [_pptx_para_html(p, A) for p in tc.findall(f".//{A}p")]
                                cells.append(f"<td>{'<br/>'.join(x for x in ps if x)}</td>")
                            if cells:
                                rows_h.append(f"<tr>{''.join(cells)}</tr>")
                        if rows_h:
                            parts.append(
                                f"<table border='1' cellspacing='0' cellpadding='6' style='margin:8px 0;'>"
                                f"{''.join(rows_h)}</table>"
                            )

            notes_html = ""
            for _rid, (rtype, target) in srels.items():
                if "notesSlide" in rtype and target in names:
                    nroot = ET.fromstring(zf.read(target))
                    n_paras = []
                    for sp in nroot.findall(f".//{P}sp"):
                        ph = sp.find(f".//{P}nvSpPr/{P}nvPr/{P}ph")
                        if ph is not None and ph.attrib.get("type") == "body":
                            for p in sp.findall(f".//{A}p"):
                                txt = _pptx_para_html(p, A)
                                if txt:
                                    n_paras.append(f"<p>{txt}</p>")
                    notes_html = "".join(n_paras)
                    break

            cards.append(_slide_card_html(idx, total, "".join(parts), notes_html))
    return "\n".join(cards) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ EPUB
def _epub_opf_info(zf: zipfile.ZipFile):
    """EPUB içinden OPF yolunu, kök klasörünü, manifest'i ve spine'ı döndürür."""
    names = set(zf.namelist())
    opf_path = ""
    if "META-INF/container.xml" in names:
        croot = ET.fromstring(zf.read("META-INF/container.xml"))
        for rf in croot.iter():
            if rf.tag.endswith("rootfile") and rf.attrib.get("full-path"):
                opf_path = rf.attrib["full-path"]
                break
    if not opf_path:
        for n in names:
            if n.lower().endswith(".opf"):
                opf_path = n
                break
    if not opf_path or opf_path not in names:
        return None
    opf_dir = posixpath.dirname(opf_path)
    root = ET.fromstring(zf.read(opf_path))

    title, author, cover_id = "", "", ""
    manifest = {}
    spine = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "title" and not title and el.text:
            title = el.text.strip()
        elif tag == "creator" and not author and el.text:
            author = el.text.strip()
        elif tag == "meta" and el.attrib.get("name") == "cover" and el.attrib.get("content"):
            cover_id = el.attrib["content"]
        elif tag == "item" and el.attrib.get("id") and el.attrib.get("href"):
            href = posixpath.normpath(posixpath.join(opf_dir, el.attrib["href"]))
            manifest[el.attrib["id"]] = (
                href,
                el.attrib.get("media-type", ""),
                el.attrib.get("properties", ""),
            )
        elif tag == "itemref" and el.attrib.get("idref"):
            spine.append(el.attrib["idref"])
    return title, author, cover_id, manifest, spine


def extract_epub_cover(path: str) -> bytes:
    """EPUB dosyasının kapak görselini ham bayt olarak döndürür (yoksa b'')."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            info = _epub_opf_info(zf)
            if not info:
                return b""
            _, _, cover_id, manifest, _ = info
            names = set(zf.namelist())
            candidates = []
            for mid, (href, mtype, props) in manifest.items():
                if not mtype.startswith("image/"):
                    continue
                if "cover-image" in props or (cover_id and mid == cover_id):
                    candidates.insert(0, href)
                elif "cover" in mid.lower() or "cover" in href.lower():
                    candidates.append(href)
            for href in candidates:
                if href in names:
                    return zf.read(href)
    except Exception:
        pass
    return b""


def read_epub_html(path: str) -> str:
    """EPUB e-kitabını görselleriyle birlikte tek akışlı HTML'e çevirir."""
    with zipfile.ZipFile(path, "r") as zf:
        info = _epub_opf_info(zf)
        if not info:
            return f"<p><i>{html.escape(t('doc_empty'))}</i></p>"
        title, author, _, manifest, spine = info
        names = set(zf.namelist())
        out = []
        if title or author:
            hdr = f"<h1>{html.escape(title)}</h1>" if title else ""
            sub = f"<p style='opacity:0.7;'><i>{html.escape(author)}</i></p>" if author else ""
            out.append(hdr + sub + "<hr/>")

        img_rx = re.compile(r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'])', re.IGNORECASE)
        svg_img_rx = re.compile(r'(<image\b[^>]*?(?:xlink:)?href=["\'])([^"\']+)(["\'])', re.IGNORECASE)

        def rewrite_imgs(chapter_html: str, base_dir: str) -> str:
            def _sub(m):
                src = m.group(2)
                if src.startswith(("data:", "http://", "https://")):
                    return m.group(0)
                rel = src.split("#", 1)[0].split("?", 1)[0]
                target = posixpath.normpath(posixpath.join(base_dir, rel))
                if target in names:
                    uri = _data_uri(zf.read(target), target)
                    if uri:
                        return m.group(1) + uri + m.group(3)
                return m.group(0)
            chapter_html = img_rx.sub(_sub, chapter_html)
            chapter_html = svg_img_rx.sub(_sub, chapter_html)
            return chapter_html

        total_chars = 0
        limit_chars = MAX_TEXT_MB * 1024 * 1024
        for idref in spine:
            if idref not in manifest:
                continue
            href, _mtype, _props = manifest[idref]
            if href not in names:
                continue
            raw = zf.read(href)
            txt = raw.decode("utf-8", errors="replace")
            m = re.search(r"<body\b[^>]*>(.*?)</body>", txt, re.IGNORECASE | re.DOTALL)
            body = m.group(1) if m else txt
            body = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", body, flags=re.IGNORECASE | re.DOTALL)
            body = rewrite_imgs(body, posixpath.dirname(href))
            out.append(body)
            out.append("<hr style='opacity:0.25;'/>")
            total_chars += len(body)
            if total_chars > limit_chars:
                break
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ RTF (saf Python)
_RTF_SKIP_DESTS = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "footer",
    "headerl", "headerr", "headerf", "footerl", "footerr", "footerf", "listtable",
    "listoverridetable", "revtbl", "rsidtbl", "generator", "themedata", "colorschememapping",
    "datastore", "latentstyles", "xmlnstbl", "mmathPr", "fldinst", "footnote",
}


def read_rtf_html(path: str) -> str:
    """RTF (Zengin Metin) dosyasını ek kütüphane olmadan HTML'e çevirir."""
    with open(path, "rb") as f:
        data = f.read(MAX_TEXT_MB * 1024 * 1024)
    text = data.decode("latin-1")

    m_cp = re.search(r"\\ansicpg(\d+)", text[:4096])
    enc = f"cp{m_cp.group(1)}" if m_cp else "cp1254"
    try:
        b"a".decode(enc)
    except LookupError:
        enc = "cp1252"

    # Durum yığını: [uc, skip, bold, italic, underline]
    stack = []
    uc, skip, bold, italic, underline = 1, False, False, False, False
    out = []
    cur_bytes = bytearray()

    def flush_bytes():
        if cur_bytes:
            out.append(html.escape(cur_bytes.decode(enc, errors="replace")))
            cur_bytes.clear()

    def apply_fmt(nb, ni, nu):
        nonlocal bold, italic, underline
        if (nb, ni, nu) == (bold, italic, underline):
            return
        flush_bytes()
        if underline:
            out.append("</u>")
        if italic:
            out.append("</i>")
        if bold:
            out.append("</b>")
        bold, italic, underline = nb, ni, nu
        if bold:
            out.append("<b>")
        if italic:
            out.append("<i>")
        if underline:
            out.append("<u>")

    i, n = 0, len(text)
    ignorable = False
    while i < n:
        ch = text[i]
        if ch == "{":
            flush_bytes()
            stack.append((uc, skip, bold, italic, underline))
            ignorable = False
            i += 1
        elif ch == "}":
            flush_bytes()
            if stack:
                puc, pskip, pb, pi, pu = stack.pop()
                apply_fmt(pb, pi, pu)
                uc, skip = puc, pskip
            ignorable = False
            i += 1
        elif ch == "\\":
            i += 1
            if i >= n:
                break
            c2 = text[i]
            if c2 in ("\\", "{", "}"):
                if not skip:
                    flush_bytes()
                    out.append(html.escape(c2))
                i += 1
            elif c2 == "*":
                ignorable = True
                i += 1
            elif c2 == "'":
                hx = text[i + 1:i + 3]
                if len(hx) == 2 and all(x in "0123456789abcdefABCDEF" for x in hx):
                    if not skip:
                        cur_bytes.append(int(hx, 16))
                    i += 3
                else:
                    i += 1
            elif c2 == "~":
                if not skip:
                    flush_bytes()
                    out.append("&nbsp;")
                i += 1
            elif c2 == "_":
                if not skip:
                    flush_bytes()
                    out.append("-")
                i += 1
            elif c2 in ("\r", "\n"):
                if not skip:
                    flush_bytes()
                    out.append("<br/>")
                i += 1
            elif c2.isalpha():
                j = i
                while j < n and text[j].isalpha():
                    j += 1
                word = text[i:j]
                k = j
                if k < n and text[k] == "-":
                    k += 1
                while k < n and text[k].isdigit():
                    k += 1
                param = int(text[j:k]) if k > j and text[j:k] != "-" else None
                i = k + 1 if (k < n and text[k] == " ") else k

                if ignorable or word in _RTF_SKIP_DESTS:
                    skip = True
                    ignorable = False
                    continue
                if skip:
                    continue
                if word == "uc" and param is not None:
                    uc = max(0, param)
                elif word == "u" and param is not None:
                    flush_bytes()
                    cp_val = param + 65536 if param < 0 else param
                    if 0 <= cp_val <= 0x10FFFF:
                        out.append(html.escape(chr(cp_val)))
                    # uc adet yedek karakteri atla
                    rem = uc
                    while rem > 0 and i < n:
                        if text[i] == "\\" and i + 1 < n and text[i + 1] == "'":
                            i += 4
                        else:
                            i += 1
                        rem -= 1
                elif word == "par":
                    flush_bytes()
                    out.append("<br/><br/>")
                elif word == "line":
                    flush_bytes()
                    out.append("<br/>")
                elif word == "tab":
                    flush_bytes()
                    out.append("&nbsp;&nbsp;&nbsp;&nbsp;")
                elif word == "b":
                    apply_fmt(param != 0, italic, underline)
                elif word == "i":
                    apply_fmt(bold, param != 0, underline)
                elif word == "ul":
                    apply_fmt(bold, italic, param != 0)
                elif word == "ulnone":
                    apply_fmt(bold, italic, False)
                elif word == "plain":
                    apply_fmt(False, False, False)
            else:
                i += 1
        elif ch in ("\r", "\n"):
            i += 1
        else:
            if not skip:
                flush_bytes()
                out.append(html.escape(ch))
            i += 1

    apply_fmt(False, False, False)
    flush_bytes()
    body = "".join(out).strip()
    return f"<div style='line-height:1.5;'>{body}</div>" if body else f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ EML (E-posta)
def read_eml_html(path: str) -> str:
    """EML e-posta dosyasını başlık kartı, gövde ve ek listesiyle HTML'e çevirir."""
    import email.parser
    import email.policy
    with open(path, "rb") as f:
        msg = email.parser.BytesParser(policy=email.policy.default).parse(f)

    rows = []
    for key, lbl in (
        ("Subject", t("doc_eml_subject")),
        ("From", t("doc_eml_from")),
        ("To", t("doc_eml_to")),
        ("Cc", t("doc_eml_cc")),
        ("Date", t("doc_eml_date")),
    ):
        val = msg.get(key)
        if val:
            rows.append(
                f"<tr><td style='opacity:0.65; padding:3px 12px 3px 0; white-space:nowrap;'><b>{html.escape(lbl)}</b></td>"
                f"<td style='padding:3px 0;'>{html.escape(str(val))}</td></tr>"
            )

    html_body = ""
    plain_body = ""
    cids = {}
    attachments = []

    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disp = str(part.get_content_disposition() or "").lower()
            ctype = part.get_content_type()
            fname = part.get_filename()
            cid = str(part.get("Content-ID") or "").strip("<> ")
            payload = part.get_payload(decode=True) or b""
            if cid and ctype.startswith("image/"):
                uri = _data_uri(payload, fname or "", ctype)
                if uri:
                    cids[cid] = uri
            if disp == "attachment" or (fname and ctype not in ("text/plain", "text/html")):
                attachments.append(f"{fname or ctype} ({_human_size(len(payload))})")
            elif ctype == "text/html" and not html_body:
                charset = part.get_content_charset() or "utf-8"
                html_body = payload.decode(charset, errors="replace")
            elif ctype == "text/plain" and not plain_body:
                charset = part.get_content_charset() or "utf-8"
                plain_body = payload.decode(charset, errors="replace")
    else:
        payload = msg.get_payload(decode=True) or b""
        charset = msg.get_content_charset() or "utf-8"
        if msg.get_content_type() == "text/html":
            html_body = payload.decode(charset, errors="replace")
        else:
            plain_body = payload.decode(charset, errors="replace")

    if attachments:
        rows.append(
            f"<tr><td style='opacity:0.65; padding:3px 12px 3px 0; white-space:nowrap;'><b>{html.escape(t('doc_eml_attach'))}</b></td>"
            f"<td style='padding:3px 0;'>{html.escape(', '.join(attachments))}</td></tr>"
        )

    hdr_card = (
        "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:8px; padding:12px 16px; margin-bottom:16px;'>"
        f"<table cellspacing='0' cellpadding='0'>{''.join(rows)}</table></div>"
    ) if rows else ""

    if html_body:
        body = re.sub(r"<script\b[^>]*>.*?</script>", "", html_body, flags=re.IGNORECASE | re.DOTALL)
        for cid, uri in cids.items():
            body = body.replace(f"cid:{cid}", uri)
    elif plain_body:
        body = f"<pre style='white-space:pre-wrap; font-family:inherit;'>{html.escape(plain_body)}</pre>"
    else:
        body = f"<p><i>{html.escape(t('doc_empty'))}</i></p>"
    return hdr_card + body


# ------------------------------------------------------------------ ICS (Takvim)
def _ics_unescape(val: str) -> str:
    return val.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _ics_fmt_dt(val: str) -> str:
    v = val.strip()
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(?:\d{2})?(Z)?)?$", v)
    if not m:
        return v
    y, mo, d, hh, mm, z = m.groups()
    if hh is None:
        return f"{y}-{mo}-{d}"
    return f"{y}-{mo}-{d} {hh}:{mm}{' UTC' if z else ''}"


def read_ics_html(path: str) -> str:
    """iCalendar (.ics) etkinlik ve görevlerini kart görünümünde HTML'e çevirir."""
    raw_text, _ = read_text_file(path)
    # RFC 5545 satır katlamasını aç
    unfolded = re.sub(r"\r?\n[ \t]", "", raw_text)
    lines = unfolded.splitlines()

    items = []
    cur = None
    for line in lines:
        u = line.strip().upper()
        if u in ("BEGIN:VEVENT", "BEGIN:VTODO"):
            cur = {"_kind": u.split(":")[1], "ATTENDEE": []}
            continue
        if u in ("END:VEVENT", "END:VTODO"):
            if cur is not None:
                items.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        left, val = line.split(":", 1)
        prop = left.split(";", 1)[0].upper()
        val = _ics_unescape(val.strip())
        if prop == "ATTENDEE":
            cn_m = re.search(r"CN=([^;:]+)", left, re.IGNORECASE)
            addr = val.replace("mailto:", "").replace("MAILTO:", "")
            cur["ATTENDEE"].append(cn_m.group(1).strip('"') if cn_m else addr)
        elif prop == "ORGANIZER":
            cn_m = re.search(r"CN=([^;:]+)", left, re.IGNORECASE)
            addr = val.replace("mailto:", "").replace("MAILTO:", "")
            cur[prop] = f"{cn_m.group(1).strip('\"')} ({addr})" if cn_m and addr else (cn_m.group(1).strip('"') if cn_m else addr)
        else:
            cur[prop] = val

    cards = []
    for it in items:
        title = it.get("SUMMARY") or it.get("_kind", "Event")
        dt_start = _ics_fmt_dt(it.get("DTSTART", ""))
        dt_end = _ics_fmt_dt(it.get("DTEND", "") or it.get("DUE", ""))
        when = f"{dt_start} — {dt_end}" if (dt_start and dt_end) else (dt_start or dt_end)
        meta_rows = []
        for lbl, val in (
            (t("doc_ics_when"), when),
            (t("doc_ics_where"), it.get("LOCATION", "")),
            (t("doc_ics_org"), it.get("ORGANIZER", "")),
            (t("doc_ics_attendees"), ", ".join(it.get("ATTENDEE", []))),
            (t("doc_ics_status"), it.get("STATUS", "")),
            (t("doc_ics_repeat"), it.get("RRULE", "")),
        ):
            if val:
                meta_rows.append(
                    f"<tr><td style='opacity:0.65; padding:3px 12px 3px 0; white-space:nowrap;'><b>{html.escape(lbl)}</b></td>"
                    f"<td style='padding:3px 0;'>{html.escape(val)}</td></tr>"
                )
        desc = it.get("DESCRIPTION", "")
        desc_h = f"<p style='margin-top:10px; white-space:pre-wrap;'>{html.escape(desc)}</p>" if desc else ""
        cards.append(
            "<div style='border:1px solid rgba(128,128,128,0.32); border-radius:8px; padding:14px 18px; margin-bottom:14px;'>"
            f"<h2 style='margin-top:0;'>{html.escape(title)}</h2>"
            f"<table cellspacing='0' cellpadding='0'>{''.join(meta_rows)}</table>"
            f"{desc_h}</div>"
        )
    return "\n".join(cards) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ Tablolar (.xlsx, .xlsm, .xls, .ods, .csv, .tsv)
def _read_ods_sheets(path: str):
    T = _ODF_TABLE
    TX = _ODF_TEXT
    sheets = []
    with zipfile.ZipFile(path, "r") as zf:
        root = ET.fromstring(zf.read("content.xml"))
    for tbl in root.findall(f".//{T}table"):
        name = tbl.attrib.get(f"{T}name", f"Sheet {len(sheets) + 1}")
        rows = []
        for tr in tbl.findall(f"{T}table-row"):
            if len(rows) >= MAX_SHEET_ROWS:
                break
            row_rep = int(tr.attrib.get(f"{T}number-rows-repeated", "1") or 1)
            vals = []
            for tc in tr.findall(f"{T}table-cell"):
                if len(vals) >= MAX_SHEET_COLS:
                    break
                col_rep = int(tc.attrib.get(f"{T}number-columns-repeated", "1") or 1)
                ps = ["".join(p.itertext()) for p in tc.findall(f"{TX}p")]
                txt = "\n".join(p for p in ps if p)
                if not txt and col_rep > 100:
                    continue
                take = min(col_rep, MAX_SHEET_COLS - len(vals))
                vals.extend([txt] * take)
            while vals and vals[-1] == "":
                vals.pop()
            if not vals and row_rep > 100:
                continue
            for _ in range(min(row_rep, MAX_SHEET_ROWS - len(rows))):
                rows.append(list(vals))
        while rows and not rows[-1]:
            rows.pop()
        sheets.append((name, rows))
    return sheets


def _read_xls_sheets(path: str):
    import xlrd
    wb = xlrd.open_workbook(path)
    sheets = []
    for sh in wb.sheets():
        rows = []
        nrows = min(sh.nrows, MAX_SHEET_ROWS)
        ncols = min(sh.ncols, MAX_SHEET_COLS)
        for r in range(nrows):
            vals = []
            for c in range(ncols):
                cell = sh.cell(r, c)
                v = cell.value
                if cell.ctype == xlrd.XL_CELL_EMPTY:
                    vals.append("")
                elif cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        y, mo, d, hh, mm, ss = xlrd.xldate_as_tuple(v, wb.datemode)
                        vals.append(f"{y:04d}-{mo:02d}-{d:02d}" + (f" {hh:02d}:{mm:02d}" if (hh or mm or ss) else ""))
                    except Exception:
                        vals.append(str(v))
                elif cell.ctype == xlrd.XL_CELL_NUMBER:
                    vals.append(str(int(v)) if float(v).is_integer() else str(v))
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    vals.append("TRUE" if v else "FALSE")
                else:
                    vals.append(str(v))
            while vals and vals[-1] == "":
                vals.pop()
            rows.append(vals)
        while rows and not rows[-1]:
            rows.pop()
        sheets.append((sh.name, rows))
    return sheets


def _read_sqlite_sheets(path: str):
    """SQLite (.sqlite/.sqlite3/.db) tablolarını Excel sekmeleri gibi salt okunur okur."""
    abs_p = os.path.abspath(path).replace("\\", "/")
    uri = "file:" + urllib.parse.quote(abs_p, safe="/:") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    sheets = []
    try:
        cur = con.cursor()
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        )
        tables = [r[0] for r in cur.fetchall()]
        for tbl in tables:
            qtbl = '"' + tbl.replace('"', '""') + '"'
            cur.execute(f"SELECT * FROM {qtbl} LIMIT {MAX_SHEET_ROWS - 1}")
            cols = [d[0] for d in (cur.description or [])][:MAX_SHEET_COLS]
            rows = [cols] if cols else []
            for r in cur.fetchall():
                vals = []
                for v in r[:MAX_SHEET_COLS]:
                    if v is None:
                        vals.append("")
                    elif isinstance(v, (bytes, bytearray, memoryview)):
                        vals.append(f"<BLOB {_human_size(len(v))}>")
                    else:
                        s = str(v)
                        vals.append(s[:500] + "…" if len(s) > 500 else s)
                rows.append(vals)
            sheets.append((tbl, rows))
    finally:
        con.close()
    return sheets or [(os.path.basename(path), [])]


def _numpy_array_to_rows(arr):
    import numpy as np
    a = np.asarray(arr)
    if a.ndim == 0:
        return [["value"], [str(a.item())]]
    if a.ndim == 1:
        n = min(len(a), MAX_SHEET_ROWS - 1)
        return [[f"shape={a.shape} · dtype={a.dtype}"]] + [[str(a[i])] for i in range(n)]
    if a.ndim == 2:
        r_lim = min(a.shape[0], MAX_SHEET_ROWS)
        c_lim = min(a.shape[1], MAX_SHEET_COLS)
        return [[str(a[r, c]) for c in range(c_lim)] for r in range(r_lim)]
    # 3B+ dizi: ilk 2B dilimi + özet satırı
    sl = a
    while sl.ndim > 2:
        sl = sl[0]
    r_lim = min(sl.shape[0], MAX_SHEET_ROWS - 1)
    c_lim = min(sl.shape[1], MAX_SHEET_COLS)
    hdr = [f"shape={a.shape} · dtype={a.dtype} (slice [0,...])"]
    return [hdr] + [[str(sl[r, c]) for c in range(c_lim)] for r in range(r_lim)]


def _read_numpy_sheets(path: str):
    """NumPy (.npy/.npz) dizilerini güvenli (allow_pickle=False) tablo olarak okur."""
    import numpy as np
    data = np.load(path, allow_pickle=False)
    if hasattr(data, "files"):
        try:
            return [(k, _numpy_array_to_rows(data[k])) for k in data.files]
        finally:
            data.close()
    return [(os.path.basename(path), _numpy_array_to_rows(data))]


def read_ipynb_html(path: str) -> str:
    """Jupyter Notebook (.ipynb) hücrelerini ve çıktılarını HTML olarak biçimlendirir."""
    raw, _ = read_text_file(path, max_mb=15)
    nb = json.loads(raw)
    cells = nb.get("cells", [])
    out = []
    for cell in cells:
        ctype = cell.get("cell_type", "")
        src = cell.get("source", "")
        if isinstance(src, list):
            src = "".join(src)
        if ctype == "markdown":
            # Basit başlık/paragraf HTML'i
            lines = []
            for ln in src.splitlines():
                s = ln.strip()
                if s.startswith("### "):
                    lines.append(f"<h3>{html.escape(s[4:])}</h3>")
                elif s.startswith("## "):
                    lines.append(f"<h2>{html.escape(s[3:])}</h2>")
                elif s.startswith("# "):
                    lines.append(f"<h1>{html.escape(s[2:])}</h1>")
                elif s:
                    lines.append(f"<p>{html.escape(ln)}</p>")
            out.append("".join(lines))
        elif ctype == "code":
            ec = cell.get("execution_count")
            tag = f"In [{ec if ec is not None else ' '}]:"
            block = [
                "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:6px; "
                "padding:10px 14px; margin:10px 0;'>",
                f"<div style='font-size:85%; opacity:0.6; margin-bottom:4px;'>{html.escape(tag)}</div>",
                f"<pre style='margin:0; white-space:pre-wrap; font-family:Consolas,monospace;'>"
                f"{html.escape(src)}</pre>",
            ]
            for o in cell.get("outputs", []):
                otype = o.get("output_type", "")
                if otype == "stream":
                    txt = "".join(o.get("text", []))
                    if txt:
                        block.append(
                            f"<pre style='margin:8px 0 0 0; padding-top:6px; "
                            f"border-top:1px dashed rgba(128,128,128,0.28); white-space:pre-wrap; "
                            f"opacity:0.85; font-family:Consolas,monospace;'>{html.escape(txt)}</pre>"
                        )
                elif otype in ("execute_result", "display_data"):
                    d = o.get("data", {})
                    if "image/png" in d:
                        b64 = "".join(d["image/png"]).strip() if isinstance(d["image/png"], list) else str(d["image/png"]).strip()
                        block.append(f"<p style='margin:8px 0 0 0;'><img src='data:image/png;base64,{b64}' style='max-width:100%;'/></p>")
                    elif "image/jpeg" in d:
                        b64 = "".join(d["image/jpeg"]).strip() if isinstance(d["image/jpeg"], list) else str(d["image/jpeg"]).strip()
                        block.append(f"<p style='margin:8px 0 0 0;'><img src='data:image/jpeg;base64,{b64}' style='max-width:100%;'/></p>")
                    elif "text/plain" in d:
                        txt = "".join(d["text/plain"]) if isinstance(d["text/plain"], list) else str(d["text/plain"])
                        block.append(
                            f"<pre style='margin:8px 0 0 0; padding-top:6px; "
                            f"border-top:1px dashed rgba(128,128,128,0.28); white-space:pre-wrap; "
                            f"opacity:0.85; font-family:Consolas,monospace;'>{html.escape(txt)}</pre>"
                        )
                elif otype == "error":
                    ename = o.get("ename", "Error")
                    evalue = o.get("evalue", "")
                    block.append(
                        f"<pre style='margin:8px 0 0 0; color:#e06c75; white-space:pre-wrap;'>"
                        f"{html.escape(f'{ename}: {evalue}')}</pre>"
                    )
            block.append("</div>")
            out.append("".join(block))
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


def read_kml_html(path: str) -> str:
    """Google Earth (.kml) yer imlerini ve koordinatlarını kart halinde HTML'e çevirir."""
    raw, _ = read_text_file(path, max_mb=10)
    root = ET.fromstring(raw.encode("utf-8"))

    def child_text(el, name):
        for ch in el:
            if ch.tag.split("}")[-1] == name and ch.text:
                return ch.text.strip()
        return ""

    out = []
    doc_el = next((el for el in root.iter() if el.tag.split("}")[-1] == "Document"), None)
    if doc_el is not None:
        dname = child_text(doc_el, "name")
        ddesc = child_text(doc_el, "description")
        if dname:
            out.append(f"<h1>{html.escape(dname)}</h1>")
        if ddesc:
            out.append(f"<p style='opacity:0.8;'>{html.escape(ddesc)}</p>")

    for pm in root.iter():
        if pm.tag.split("}")[-1] != "Placemark":
            continue
        pname = child_text(pm, "name") or "Placemark"
        pdesc = child_text(pm, "description")
        coords = []
        for c_el in pm.iter():
            if c_el.tag.split("}")[-1] == "coordinates" and c_el.text:
                coords.extend(c_el.text.split())
        coord_str = ""
        if len(coords) == 1:
            coord_str = coords[0]
        elif len(coords) > 1:
            coord_str = f"{coords[0]} … {coords[-1]} ({t('doc_kml_points', n=len(coords))})"
        parts = [f"<h3 style='margin:0 0 6px 0;'>{html.escape(pname)}</h3>"]
        if coord_str:
            parts.append(
                f"<div style='font-size:90%; opacity:0.75;'><b>{html.escape(t('doc_kml_coords'))}:</b> "
                f"<code>{html.escape(coord_str)}</code></div>"
            )
        if pdesc:
            parts.append(f"<p style='margin:6px 0 0 0;'>{html.escape(pdesc)}</p>")
        out.append(
            "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:8px; "
            f"padding:12px 16px; margin:0 0 12px 0;'>{''.join(parts)}</div>"
        )
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


def read_sheet_data(path: str):
    """Excel (.xlsx/.xlsm/.xls), OpenDocument (.ods) veya CSV/TSV -> [(sekme_adı, [[hücre, ...], ...]), ...]."""
    e = ext_of(path)
    if e in (".csv", ".tsv"):
        text, _ = read_text_file(path, max_mb=15)
        delim = "\t" if e == ".tsv" else ","
        if e == ".csv":
            try:
                sample = text[:8192]
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                delim = dialect.delimiter
            except Exception:
                delim = ";" if sample.count(";") > sample.count(",") else ","
        rows = []
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        for i, row in enumerate(reader):
            if i >= MAX_SHEET_ROWS:
                break
            rows.append(row[:MAX_SHEET_COLS])
        return [(os.path.basename(path), rows)]
    if e == ".ods":
        return _read_ods_sheets(path)
    if e == ".xls":
        return _read_xls_sheets(path)
    if e in (".sqlite", ".sqlite3", ".db"):
        return _read_sqlite_sheets(path)
    if e in (".npy", ".npz"):
        return _read_numpy_sheets(path)
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = []
    try:
        for name in wb.sheetnames:
            ws = wb[name]
            rows = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i >= MAX_SHEET_ROWS:
                    break
                vals = ["" if v is None else str(v) for v in row[:MAX_SHEET_COLS]]
                while vals and vals[-1] == "":
                    vals.pop()
                rows.append(vals)
            while rows and not rows[-1]:
                rows.pop()
            sheets.append((name, rows))
    finally:
        wb.close()
    return sheets


# ------------------------------------------------------------------ Çizgi roman arşivi (.cbz / .cbr)
def _find_rar_tool():
    for exe in ("7z", "7za", "UnRAR"):
        p = shutil.which(exe)
        if p:
            return exe.lower(), p
    for cand in (
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
        r"C:\Program Files\WinRAR\UnRAR.exe",
    ):
        if os.path.isfile(cand):
            return ("7z" if "7z" in cand.lower() else "unrar"), cand
    return None, None


class ComicArchive:
    """CBZ (ZIP) ve CBR (RAR/7z) arşivlerinden görsel sayfaları tembel okur."""

    def __init__(self, path: str):
        self.path = path
        self._zf = None
        self._tmp_dir = None
        self._pages = []   # zip içindeki adlar ya da geçici dosya yolları

        if zipfile.is_zipfile(path):
            self._zf = zipfile.ZipFile(path, "r")
            names = [
                n for n in self._zf.namelist()
                if not n.endswith("/") and not os.path.basename(n).startswith("._")
                and ext_of(n) in _COMIC_IMG_EXT
            ]
            self._pages = sorted(names, key=_natural_key)
        else:
            # CBR: sistemdeki 7-Zip veya UnRAR ile geçici klasöre aç
            kind, exe = _find_rar_tool()
            if not exe:
                raise RuntimeError(t("doc_cbr_missing"))
            self._tmp_dir = tempfile.mkdtemp(prefix="kamug_cbr_")
            cmd = [exe, "x", "-y", f"-o{self._tmp_dir}", path] if kind.startswith("7z") else [exe, "x", "-y", path, self._tmp_dir + os.sep]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_WIN_NO_WINDOW, timeout=60)
            if r.returncode != 0:
                self.close()
                raise RuntimeError(t("doc_cbr_missing"))
            found = []
            for root, _, files in os.walk(self._tmp_dir):
                for fn in files:
                    if not fn.startswith("._") and ext_of(fn) in _COMIC_IMG_EXT:
                        found.append(os.path.join(root, fn))
            self._pages = sorted(found, key=_natural_key)

    def __len__(self):
        return len(self._pages)

    def read_page(self, idx: int) -> bytes:
        item = self._pages[idx]
        if self._zf is not None:
            return self._zf.read(item)
        with open(item, "rb") as f:
            return f.read()

    def close(self):
        if self._zf is not None:
            try:
                self._zf.close()
            except Exception:
                pass
            self._zf = None
        if self._tmp_dir is not None:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None


def extract_comic_cover(path: str) -> bytes:
    """CBZ/CBR arşivinin ilk sayfasını bayt olarak döndürür (küçük resim için)."""
    try:
        if not zipfile.is_zipfile(path):
            return b""
        with zipfile.ZipFile(path, "r") as zf:
            names = sorted(
                (n for n in zf.namelist()
                 if not n.endswith("/") and not os.path.basename(n).startswith("._")
                 and ext_of(n) in _COMIC_IMG_EXT),
                key=_natural_key,
            )
            return zf.read(names[0]) if names else b""
    except Exception:
        return b""


# ------------------------------------------------------------------ Arşiv okuyucu (.zip, .7z, .rar, .tar, .gz, .bz2, .xz, .jar, .apk, .whl)
MAX_ARCHIVE_ENTRIES = 50_000


class ArchivePasswordError(Exception):
    """Şifreli arşiv için parola gerekiyor veya girilen parola hatalı."""


def _safe_extract_path(dest_dir: str, rel_name: str) -> str:
    """Zip-slip saldırısına karşı güvenli hedef dosya yolu döndürür."""
    norm = rel_name.replace("\\", "/").lstrip("/")
    parts = [p for p in norm.split("/") if p and p not in (".", "..")]
    out = os.path.abspath(os.path.join(dest_dir, *parts)) if parts else os.path.abspath(dest_dir)
    base = os.path.abspath(dest_dir)
    if out != base and not out.startswith(base + os.sep):
        raise ValueError("unsafe archive path")
    return out


def _7z_list_slt(exe: str, path: str, password: str = ""):
    """7z.exe `l -slt` çıktısını ayrıştırır -> [(name, size, comp, mtime, is_dir, encrypted), ...]."""
    pw_arg = f"-p{password}" if password else "-p"
    r = subprocess.run(
        [exe, "l", "-slt", "-sccUTF-8", pw_arg, path],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=_WIN_NO_WINDOW, timeout=60,
    )
    out = (r.stdout or b"").decode("utf-8", errors="replace")
    err = (r.stderr or b"").decode("utf-8", errors="replace")
    comb = (out + "\n" + err).lower()
    if r.returncode != 0:
        if any(k in comb for k in ("wrong password", "can not open encrypted", "password")):
            raise ArchivePasswordError(t("doc_arc_pw_wrong"))
        raise RuntimeError(err.strip() or "archive open failed")

    entries = []
    cur = {}
    in_list = False
    for raw_ln in out.splitlines():
        ln = raw_ln.strip()
        if ln == "----------":
            in_list = True
            cur = {}
            continue
        if not in_list:
            continue
        if not ln:
            if cur.get("Path"):
                p = cur["Path"].replace("\\", "/").strip("/")
                is_dir = cur.get("Folder") == "+" or cur.get("Attributes", "").startswith("D")
                sz = int(cur.get("Size") or 0) if (cur.get("Size") or "").isdigit() else 0
                csz = int(cur.get("Packed Size") or sz) if (cur.get("Packed Size") or "").isdigit() else sz
                mt = (cur.get("Modified") or "")[:16]
                enc = cur.get("Encrypted") == "+"
                entries.append((p + ("/" if is_dir and not p.endswith("/") else ""), sz, csz, mt, is_dir, enc))
                if len(entries) >= MAX_ARCHIVE_ENTRIES:
                    break
            cur = {}
            continue
        if " = " in ln:
            k, v = ln.split(" = ", 1)
            cur[k.strip()] = v.strip()
    if cur.get("Path") and len(entries) < MAX_ARCHIVE_ENTRIES:
        p = cur["Path"].replace("\\", "/").strip("/")
        is_dir = cur.get("Folder") == "+" or cur.get("Attributes", "").startswith("D")
        sz = int(cur.get("Size") or 0) if (cur.get("Size") or "").isdigit() else 0
        csz = int(cur.get("Packed Size") or sz) if (cur.get("Packed Size") or "").isdigit() else sz
        mt = (cur.get("Modified") or "")[:16]
        enc = cur.get("Encrypted") == "+"
        entries.append((p + ("/" if is_dir and not p.endswith("/") else ""), sz, csz, mt, is_dir, enc))
    return entries


class ArchiveReader:
    """ZIP, 7z, RAR, TAR ve tek dosyalı sıkıştırmalar için birleşik okuma ve çıkarma motoru."""

    def __init__(self, path: str, password: str = ""):
        self.path = path
        self.password = password or ""
        self.kind = ""
        self.entries = []      # [(name, size, comp_size, mtime, is_dir, encrypted), ...]
        self.total_size = 0
        self.total_comp = 0
        self.has_encrypted = False
        self._load()

    def _load(self):
        e = ext_of(self.path)
        self.entries = []
        self.total_size = 0
        self.total_comp = 0
        self.has_encrypted = False

        if zipfile.is_zipfile(self.path):
            self.kind = "zip"
            with zipfile.ZipFile(self.path, "r") as zf:
                for i, info in enumerate(zf.infolist()):
                    if i >= MAX_ARCHIVE_ENTRIES:
                        break
                    is_dir = info.is_dir()
                    enc = bool(info.flag_bits & 0x1)
                    dt = info.date_time
                    mtime = f"{dt[0]:04d}-{dt[1]:02d}-{dt[2]:02d} {dt[3]:02d}:{dt[4]:02d}" if dt and dt[0] >= 1980 else ""
                    name = info.filename.replace("\\", "/")
                    self.entries.append((name, info.file_size, info.compress_size, mtime, is_dir, enc))
                    if enc:
                        self.has_encrypted = True
                    if not is_dir:
                        self.total_size += info.file_size
                        self.total_comp += info.compress_size
            return

        if e == ".7z":
            self.kind = "7z"
            try:
                import py7zr
                try:
                    with py7zr.SevenZipFile(self.path, mode="r", password=self.password or None) as szf:
                        arc_enc = bool(szf.needs_password())
                        for i, info in enumerate(szf.list()):
                            if i >= MAX_ARCHIVE_ENTRIES:
                                break
                            is_dir = bool(info.is_directory)
                            name = info.filename.replace("\\", "/")
                            if is_dir and not name.endswith("/"):
                                name += "/"
                            sz = int(info.uncompressed or 0)
                            csz = int(info.compressed or 0)
                            dt = info.creationtime
                            mtime = dt.strftime("%Y-%m-%d %H:%M") if dt else ""
                            enc = arc_enc or bool(getattr(info, "encrypted", False))
                            self.entries.append((name, sz, csz, mtime, is_dir, enc))
                            if enc:
                                self.has_encrypted = True
                            if not is_dir:
                                self.total_size += sz
                        self.total_comp = os.path.getsize(self.path) if os.path.exists(self.path) else self.total_size
                    return
                except py7zr.exceptions.PasswordRequired as ex:
                    raise ArchivePasswordError(t("doc_arc_pw_wrong")) from ex
                except Exception as ex:
                    tkind, exe = _find_rar_tool()
                    if tkind and tkind.startswith("7z") and exe:
                        self.entries = _7z_list_slt(exe, self.path, self.password)
                        self.total_size = sum(x[1] for x in self.entries if not x[4])
                        self.total_comp = os.path.getsize(self.path) if os.path.exists(self.path) else self.total_size
                        self.has_encrypted = any(x[5] for x in self.entries)
                        return
                    raise ArchivePasswordError(t("doc_arc_pw_wrong")) from ex
            except ImportError:
                tkind, exe = _find_rar_tool()
                if tkind and tkind.startswith("7z") and exe:
                    self.entries = _7z_list_slt(exe, self.path, self.password)
                    self.total_size = sum(x[1] for x in self.entries if not x[4])
                    self.total_comp = os.path.getsize(self.path) if os.path.exists(self.path) else self.total_size
                    self.has_encrypted = any(x[5] for x in self.entries)
                    return
                raise

        if e == ".rar":
            self.kind = "rar"
            tkind, exe = _find_rar_tool()
            if not exe:
                raise RuntimeError(t("doc_arc_no_rar"))
            if tkind.startswith("7z"):
                self.entries = _7z_list_slt(exe, self.path, self.password)
            else:
                pw_arg = f"-p{self.password}" if self.password else "-p-"
                r = subprocess.run([exe, "vb", pw_arg, self.path], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=_WIN_NO_WINDOW, timeout=60)
                out = (r.stdout or b"").decode("utf-8", errors="replace")
                err = (r.stderr or b"").decode("utf-8", errors="replace")
                if r.returncode != 0:
                    if "password" in (out + err).lower():
                        raise ArchivePasswordError(t("doc_arc_pw_wrong"))
                    raise RuntimeError(err.strip() or t("doc_arc_no_rar"))
                for ln in out.splitlines()[:MAX_ARCHIVE_ENTRIES]:
                    nm = ln.strip().replace("\\", "/")
                    if nm:
                        self.entries.append((nm, 0, 0, "", nm.endswith("/"), bool(self.password)))
            self.total_size = sum(x[1] for x in self.entries if not x[4])
            self.total_comp = os.path.getsize(self.path) if os.path.exists(self.path) else self.total_size
            self.has_encrypted = any(x[5] for x in self.entries)
            return

        # Tar (.tar, .tgz, .tar.gz, .tar.bz2, .tar.xz)
        try:
            with tarfile.open(self.path, "r:*") as tf:
                self.kind = "tar"
                for i, m in enumerate(tf):
                    if i >= MAX_ARCHIVE_ENTRIES:
                        break
                    is_dir = m.isdir()
                    mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(m.mtime)) if m.mtime else ""
                    sz = 0 if is_dir else int(m.size or 0)
                    name = m.name.replace("\\", "/")
                    if is_dir and not name.endswith("/"):
                        name += "/"
                    self.entries.append((name, sz, sz, mtime, is_dir, False))
                    if not is_dir:
                        self.total_size += sz
                self.total_comp = os.path.getsize(self.path) if os.path.exists(self.path) else self.total_size
                return
        except tarfile.TarError:
            pass

        # Tek dosyalı sıkıştırma (.gz, .bz2, .xz) — bozuk ZIP/TAR buraya düşmemeli
        if e not in (".gz", ".bz2", ".xz"):
            raise ValueError("invalid archive")
        with open(self.path, "rb") as f:
            magic = f.read(6)
        valid_magic = (
            (e == ".gz" and magic.startswith(b"\x1f\x8b"))
            or (e == ".bz2" and magic.startswith(b"BZh"))
            or (e == ".xz" and magic.startswith(b"\xfd7zXZ\x00"))
        )
        if not valid_magic:
            raise ValueError("invalid compressed archive")
        self.kind = "single"
        base = os.path.basename(self.path)
        inner = os.path.splitext(base)[0] or base
        comp_sz = os.path.getsize(self.path) if os.path.exists(self.path) else 0
        mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(self.path))) if os.path.exists(self.path) else ""
        self.entries.append((inner, comp_sz, comp_sz, mtime, False, False))
        self.total_size = comp_sz
        self.total_comp = comp_sz

    def extract_member(self, member_name: str, dest_dir: str, password: str = None) -> str:
        """Arşivden tek bir dosyayı dest_dir içine çıkarıp tam yolunu döndürür."""
        pw = self.password if password is None else password
        target = member_name.rstrip("/")
        out_path = _safe_extract_path(dest_dir, target)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)

        if self.kind == "zip":
            with zipfile.ZipFile(self.path, "r") as zf:
                try:
                    data = zf.read(target, pwd=pw.encode("utf-8") if pw else None)
                    with open(out_path, "wb") as f:
                        f.write(data)
                    return out_path
                except (RuntimeError, NotImplementedError, zipfile.BadZipFile) as ex:
                    tkind, exe = _find_rar_tool()
                    if tkind and tkind.startswith("7z") and exe and pw:
                        r = subprocess.run([exe, "x", "-y", f"-p{pw}", f"-o{dest_dir}", self.path, target],
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                           creationflags=_WIN_NO_WINDOW, timeout=60)
                        if r.returncode == 0 and os.path.isfile(out_path):
                            return out_path
                    raise ArchivePasswordError(t("doc_arc_pw_wrong")) from ex

        if self.kind == "7z":
            import py7zr
            try:
                with py7zr.SevenZipFile(self.path, mode="r", password=pw or None) as szf:
                    szf.extract(path=dest_dir, targets=[target])
                if os.path.isfile(out_path):
                    return out_path
            except Exception as ex:
                raise ArchivePasswordError(t("doc_arc_pw_wrong")) from ex
            raise FileNotFoundError(target)

        if self.kind == "rar":
            tkind, exe = _find_rar_tool()
            if not exe:
                raise RuntimeError(t("doc_arc_no_rar"))
            pw_arg = f"-p{pw}" if pw else ("-p" if tkind.startswith("7z") else "-p-")
            cmd = (
                [exe, "x", "-y", pw_arg, f"-o{dest_dir}", self.path, target]
                if tkind.startswith("7z")
                else [exe, "x", "-y", pw_arg, self.path, target, dest_dir + os.sep]
            )
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=_WIN_NO_WINDOW, timeout=60)
            if r.returncode != 0:
                comb = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace").lower()
                if "password" in comb or "encrypted" in comb or "crc" in comb:
                    raise ArchivePasswordError(t("doc_arc_pw_wrong"))
                raise RuntimeError(comb or "extract failed")
            return out_path

        if self.kind == "tar":
            with tarfile.open(self.path, "r:*") as tf:
                m = tf.getmember(target)
                src = tf.extractfile(m)
                if src is None:
                    raise FileNotFoundError(target)
                with src, open(out_path, "wb") as f:
                    shutil.copyfileobj(src, f)
            return out_path

        if self.kind == "single":
            e = ext_of(self.path)
            opener = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}.get(e)
            if opener is None:
                raise RuntimeError("unsupported single archive")
            with opener(self.path, "rb") as src, open(out_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
            return out_path

        raise RuntimeError("unsupported archive")

    def extract_all(self, dest_dir: str, members: list = None, password: str = None) -> int:
        """Seçili öğeleri (veya tüm arşivi) dest_dir içine çıkarır; çıkarılan dosya sayısını döndürür."""
        pw = self.password if password is None else password
        os.makedirs(dest_dir, exist_ok=True)
        if members:
            cnt = 0
            for m in members:
                if m.endswith("/"):
                    pref = m
                    for e in self.entries:
                        if not e[4] and e[0].startswith(pref):
                            self.extract_member(e[0], dest_dir, pw)
                            cnt += 1
                else:
                    self.extract_member(m, dest_dir, pw)
                    cnt += 1
            return cnt

        if self.kind == "7z":
            import py7zr
            try:
                with py7zr.SevenZipFile(self.path, mode="r", password=pw or None) as szf:
                    szf.extractall(path=dest_dir)
                return sum(1 for e in self.entries if not e[4])
            except Exception as ex:
                raise ArchivePasswordError(t("doc_arc_pw_wrong")) from ex

        if self.kind == "rar":
            tkind, exe = _find_rar_tool()
            if not exe:
                raise RuntimeError(t("doc_arc_no_rar"))
            pw_arg = f"-p{pw}" if pw else ("-p" if tkind.startswith("7z") else "-p-")
            cmd = [exe, "x", "-y", pw_arg, f"-o{dest_dir}", self.path] if tkind.startswith("7z") else [exe, "x", "-y", pw_arg, self.path, dest_dir + os.sep]
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               creationflags=_WIN_NO_WINDOW, timeout=120)
            if r.returncode != 0:
                raise ArchivePasswordError(t("doc_arc_pw_wrong"))
            return sum(1 for e in self.entries if not e[4])

        cnt = 0
        for e in self.entries:
            if not e[4]:
                self.extract_member(e[0], dest_dir, pw)
                cnt += 1
        return cnt


def read_archive_entries(path: str, password: str = ""):
    """Geriye uyumlu yardımcı -> (entries, total_size, total_comp)."""
    ar = ArchiveReader(path, password=password)
    return ar.entries, ar.total_size, ar.total_comp


# ------------------------------------------------------------------ GeoJSON, GPX, vCard (.vcf), FictionBook (.fb2)
def read_geojson_html(path: str) -> str:
    """GeoJSON harita dosyasındaki özellik (Feature) kartlarını HTML olarak döndürür."""
    raw, _ = read_text_file(path, max_mb=15)
    data = json.loads(raw)
    feats = data.get("features") if isinstance(data, dict) else None
    if feats is None:
        feats = [data] if isinstance(data, dict) else []
    out = []
    for i, ft in enumerate(feats[:500], 1):
        props = ft.get("properties") or {}
        geom = ft.get("geometry") or {}
        gtype = geom.get("type", "")
        title = str(props.get("name") or props.get("title") or props.get("id") or f"Feature #{i}")
        rows = []
        if gtype:
            rows.append(f"<tr><td style='opacity:0.65; padding:2px 12px 2px 0;'><b>Geometri</b></td><td>{html.escape(gtype)}</td></tr>")
        for k, v in list(props.items())[:25]:
            if v is not None and str(v).strip():
                rows.append(
                    f"<tr><td style='opacity:0.65; padding:2px 12px 2px 0;'><b>{html.escape(str(k))}</b></td>"
                    f"<td>{html.escape(str(v)[:300])}</td></tr>"
                )
        out.append(
            "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:8px; padding:12px 16px; margin-bottom:12px;'>"
            f"<h3 style='margin:0 0 6px 0;'>{html.escape(title)}</h3>"
            f"<table cellspacing='0' cellpadding='0'>{''.join(rows)}</table></div>"
        )
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


def read_gpx_html(path: str) -> str:
    """GPX GPS rota ve yer imlerini kart görünümünde HTML'e çevirir."""
    raw, _ = read_text_file(path, max_mb=15)
    root = ET.fromstring(raw.encode("utf-8"))

    def child_text(el, name):
        for ch in el:
            if ch.tag.split("}")[-1] == name and ch.text:
                return ch.text.strip()
        return ""

    wpts = [el for el in root.iter() if el.tag.split("}")[-1] == "wpt"]
    trks = [el for el in root.iter() if el.tag.split("}")[-1] == "trk"]
    all_pts = sum(len([p for p in trk.iter() if p.tag.split("}")[-1] == "trkpt"]) for trk in trks)

    out = [f"<p style='opacity:0.75;'>{html.escape(t('doc_gpx_points', n=all_pts, w=len(wpts)))}</p>"]
    for trk in trks:
        tname = child_text(trk, "name") or "Track"
        tdesc = child_text(trk, "desc")
        pts = [p for p in trk.iter() if p.tag.split("}")[-1] == "trkpt"]
        coord = ""
        if pts:
            p0, p1 = pts[0], pts[-1]
            coord = f"{p0.attrib.get('lat','')}, {p0.attrib.get('lon','')} → {p1.attrib.get('lat','')}, {p1.attrib.get('lon','')}"
        out.append(
            "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:8px; padding:12px 16px; margin-bottom:12px;'>"
            f"<h3 style='margin:0 0 6px 0;'>{html.escape(tname)} ({len(pts)})</h3>"
            + (f"<div style='font-size:90%; opacity:0.75;'><code>{html.escape(coord)}</code></div>" if coord else "")
            + (f"<p style='margin:6px 0 0 0;'>{html.escape(tdesc)}</p>" if tdesc else "")
            + "</div>"
        )
    for w in wpts[:300]:
        wname = child_text(w, "name") or "Waypoint"
        wdesc = child_text(w, "desc")
        coord = f"{w.attrib.get('lat','')}, {w.attrib.get('lon','')}"
        out.append(
            "<div style='border:1px solid rgba(128,128,128,0.3); border-radius:8px; padding:10px 14px; margin-bottom:10px;'>"
            f"<b>{html.escape(wname)}</b> · <code>{html.escape(coord)}</code>"
            + (f"<p style='margin:4px 0 0 0;'>{html.escape(wdesc)}</p>" if wdesc else "")
            + "</div>"
        )
    return "\n".join(out)


def read_vcf_html(path: str) -> str:
    """vCard (.vcf) kişi kartlarını HTML'e çevirir."""
    raw, _ = read_text_file(path)
    unfolded = re.sub(r"\r?\n[ \t]", "", raw)
    cards, cur = [], None
    for ln in unfolded.splitlines():
        u = ln.strip().upper()
        if u == "BEGIN:VCARD":
            cur = {"TEL": [], "EMAIL": [], "ADR": []}
            continue
        if u == "END:VCARD":
            if cur is not None:
                cards.append(cur)
            cur = None
            continue
        if cur is None or ":" not in ln:
            continue
        left, val = ln.split(":", 1)
        prop = left.split(";", 1)[0].upper()
        val = val.strip()
        if prop in ("TEL", "EMAIL"):
            cur[prop].append(val)
        elif prop == "ADR":
            cur["ADR"].append(" ".join(p for p in val.split(";") if p.strip()))
        else:
            cur[prop] = val

    out = []
    for c in cards:
        name = c.get("FN") or c.get("N", "").replace(";", " ").strip() or "vCard"
        rows = []
        for lbl, val in (
            (t("doc_vcf_org"), c.get("ORG", "").replace(";", " — ")),
            (t("doc_vcf_phone"), ", ".join(c["TEL"])),
            (t("doc_vcf_email"), ", ".join(c["EMAIL"])),
            (t("doc_vcf_addr"), " | ".join(c["ADR"])),
            (t("doc_vcf_note"), c.get("NOTE", "")),
        ):
            if val:
                rows.append(
                    f"<tr><td style='opacity:0.65; padding:3px 12px 3px 0; white-space:nowrap;'><b>{html.escape(lbl)}</b></td>"
                    f"<td style='padding:3px 0;'>{html.escape(val)}</td></tr>"
                )
        out.append(
            "<div style='border:1px solid rgba(128,128,128,0.32); border-radius:8px; padding:14px 18px; margin-bottom:14px;'>"
            f"<h2 style='margin-top:0;'>{html.escape(name)}</h2>"
            f"<table cellspacing='0' cellpadding='0'>{''.join(rows)}</table></div>"
        )
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


def read_fb2_html(path: str) -> str:
    """FictionBook (.fb2) XML e-kitabını görselleriyle birlikte HTML'e çevirir."""
    raw, _ = read_text_file(path, max_mb=15)
    root = ET.fromstring(raw.encode("utf-8"))
    bins = {}
    for b in root.iter():
        if b.tag.split("}")[-1] == "binary" and b.attrib.get("id") and b.text:
            ctype = b.attrib.get("content-type", "image/jpeg")
            bins[b.attrib["id"]] = f"data:{ctype};base64,{''.join(b.text.split())}"

    out = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "book-title" and el.text:
            out.append(f"<h1>{html.escape(el.text.strip())}</h1>")
        elif tag == "title":
            txt = " ".join(x.strip() for x in el.itertext() if x.strip())
            if txt:
                out.append(f"<h2>{html.escape(txt)}</h2>")
        elif tag == "subtitle":
            txt = " ".join(x.strip() for x in el.itertext() if x.strip())
            if txt:
                out.append(f"<h3>{html.escape(txt)}</h3>")
        elif tag == "p":
            txt = "".join(el.itertext()).strip()
            if txt:
                out.append(f"<p>{html.escape(txt)}</p>")
        elif tag == "image":
            for k, v in el.attrib.items():
                if k.endswith("href"):
                    bid = v.lstrip("#")
                    if bid in bins:
                        out.append(f"<p><img src='{bins[bid]}' style='max-width:100%;'/></p>")
    return "\n".join(out) or f"<p><i>{html.escape(t('doc_empty'))}</i></p>"


# ------------------------------------------------------------------ 2B CAD (.dxf — ezdxf)
MAX_DXF_SEGMENTS = 120_000


def _dxf_entity_rgb(e, doc):
    """DXF öğesinin RGB rengini döndürür; varsayılan siyah/beyaz ise None (tema rengi kullanılır)."""
    try:
        from ezdxf.colors import aci2rgb
        tc = e.dxf.get("true_color", None)
        if tc:
            return ((tc >> 16) & 0xFF, (tc >> 8) & 0xFF, tc & 0xFF)
        aci = e.dxf.get("color", 256)
        if aci == 256:  # BYLAYER
            layer_name = e.dxf.get("layer", "0")
            if layer_name in doc.layers:
                layer = doc.layers.get(layer_name)
                if layer.dxf.hasattr("true_color"):
                    ltc = layer.dxf.true_color
                    return ((ltc >> 16) & 0xFF, (ltc >> 8) & 0xFF, ltc & 0xFF)
                aci = abs(layer.dxf.get("color", 7))
        if aci in (0, 7, 256) or not (1 <= aci <= 255):
            return None
        r, g, b = aci2rgb(aci)
        if (r, g, b) in ((0, 0, 0), (255, 255, 255)):
            return None
        return (int(r), int(g), int(b))
    except Exception:
        return None


def read_dxf_geometry(path: str) -> dict:
    """DXF modelspace çizimini 2B polylinelar ve metinler olarak okur."""
    import ezdxf
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()

    polylines = []   # [( [(x, y), ...], rgb_or_None ), ...]
    texts = []       # [(x, y, text, height, rgb_or_None), ...]
    seg_count = 0
    entity_count = 0
    minx = miny = float("inf")
    maxx = maxy = float("-inf")

    def add_poly(pts, rgb):
        nonlocal seg_count, minx, miny, maxx, maxy
        if len(pts) < 2 or seg_count >= MAX_DXF_SEGMENTS:
            return
        polylines.append((pts, rgb))
        seg_count += len(pts) - 1
        for x, y in pts:
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y

    def visit(entities, depth=0):
        nonlocal entity_count, minx, miny, maxx, maxy
        if depth > 4:
            return
        for e in entities:
            if seg_count >= MAX_DXF_SEGMENTS:
                return
            tname = e.dxftype()
            if tname == "INSERT":
                try:
                    visit(e.virtual_entities(), depth + 1)
                except Exception:
                    pass
                continue
            entity_count += 1
            rgb = _dxf_entity_rgb(e, doc)
            try:
                if tname == "LINE":
                    s, en = e.dxf.start, e.dxf.end
                    add_poly([(float(s.x), float(s.y)), (float(en.x), float(en.y))], rgb)
                elif tname == "LWPOLYLINE":
                    if e.has_arc:
                        visit(e.virtual_entities(), depth + 1)
                    else:
                        pts = [(float(x), float(y)) for x, y in e.get_points("xy")]
                        if pts:
                            if e.closed and pts[0] != pts[-1]:
                                pts.append(pts[0])
                            add_poly(pts, rgb)
                elif tname == "POLYLINE":
                    pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in e.vertices]
                    if pts:
                        if e.is_closed and pts[0] != pts[-1]:
                            pts.append(pts[0])
                        add_poly(pts, rgb)
                elif tname in ("CIRCLE", "ARC", "ELLIPSE", "SPLINE"):
                    r_hint = float(getattr(e.dxf, "radius", 10.0) or 10.0)
                    tol = max(0.05, r_hint * 0.01)
                    pts = [(float(p.x), float(p.y)) for p in e.flattening(tol)]
                    if tname == "CIRCLE" and len(pts) >= 2 and pts[0] != pts[-1]:
                        pts.append(pts[0])
                    add_poly(pts, rgb)
                elif tname in ("SOLID", "3DFACE", "TRACE"):
                    vs = [e.dxf.get(k) for k in ("vtx0", "vtx1", "vtx2", "vtx3") if e.dxf.hasattr(k)]
                    pts = [(float(v.x), float(v.y)) for v in vs]
                    if len(pts) >= 3:
                        pts.append(pts[0])
                        add_poly(pts, rgb)
                elif tname == "TEXT":
                    ins = e.dxf.insert
                    txt = str(e.dxf.text or "").strip()
                    if txt:
                        x, y = float(ins.x), float(ins.y)
                        texts.append((x, y, txt, float(e.dxf.get("height", 2.5) or 2.5), rgb))
                        minx, maxx = min(minx, x), max(maxx, x)
                        miny, maxy = min(miny, y), max(maxy, y)
                elif tname == "MTEXT":
                    ins = e.dxf.insert
                    txt = e.plain_text().strip()
                    if txt:
                        x, y = float(ins.x), float(ins.y)
                        texts.append((x, y, txt, float(e.dxf.get("char_height", 2.5) or 2.5), rgb))
                        minx, maxx = min(minx, x), max(maxx, x)
                        miny, maxy = min(miny, y), max(maxy, y)
            except Exception:
                continue

    visit(msp)
    if minx == float("inf"):
        bounds = (0.0, 0.0, 100.0, 100.0)
    else:
        bounds = (minx, miny, maxx, maxy)
    return {
        "polylines": polylines,
        "texts": texts,
        "bounds": bounds,
        "layers": len(doc.layers),
        "entities": entity_count,
    }

