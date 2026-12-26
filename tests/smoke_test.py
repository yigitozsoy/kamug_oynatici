"""kamug için hızlı uçtan uca duman testi.

Çalıştırma:   python tests/smoke_test.py          (çekirdek + arayüz; pencere ekran dışında, sessiz)
              python tests/smoke_test.py --show   (pencere görünür)
              python tests/smoke_test.py --no-gui (yalnızca çekirdek)

Gerçek tercihlere dokunmaz: LOCALAPPDATA geçici bir klasöre yönlendirilir. Test medyası ffmpeg ile
geçici klasörde üretilir ve sonunda silinir.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

TMP = tempfile.mkdtemp(prefix="kamug_test_")
os.environ["LOCALAPPDATA"] = os.path.join(TMP, "appdata")
os.environ["KAMUG_SILENT"] = "1"                     # VLC sesi hoparlöre gitmesin
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import numpy as np                                   # noqa: E402
from PIL import Image, ImageDraw                     # noqa: E402
from PyQt6.QtCore import QTimer                      # noqa: E402
from PyQt6.QtWidgets import QApplication             # noqa: E402

app = QApplication(sys.argv[:1])

from kamug import image_io, thumbs, watermark  # noqa: E402
from kamug.bgremove import remove_background   # noqa: E402
from kamug.config import prefs                 # noqa: E402
from kamug.formats import kind_of              # noqa: E402
from kamug.image_editor import DEFAULT_STATE, render  # noqa: E402
from kamug.library import Library              # noqa: E402

prefs.data["single_instance"] = False
MEDIA = os.path.join(TMP, "media")
os.makedirs(MEDIA)
results = []


def check(name):
    def deco(fn):
        t0 = time.perf_counter()
        try:
            fn()
            results.append((True, name, int((time.perf_counter() - t0) * 1000), ""))
        except Exception:
            results.append((False, name, 0, traceback.format_exc(limit=3)))
        return fn
    return deco


def ff(*a):
    subprocess.run([thumbs.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *a], check=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def M(name):
    return os.path.join(MEDIA, name)


# ------------------------------------------------------------------ test medyası
@check("ffmpeg bulundu ve medya üretildi")
def _make_media():
    assert thumbs.FFMPEG and os.path.exists(thumbs.FFMPEG), thumbs.FFMPEG
    ff("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25", "-f", "lavfi", "-i", "sine=frequency=440",
       "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", M("video.mp4"))
    ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25", "-t", "3", "-c:v", "mpeg4", M("video.avi"))
    ff("-f", "lavfi", "-i", "sine=frequency=330", "-f", "lavfi", "-i", "testsrc=size=300x300", "-t", "5",
       "-map", "0:a", "-map", "1:v", "-frames:v", "1", "-c:a", "libmp3lame", "-c:v", "mjpeg",
       "-disposition:v", "attached_pic", "-metadata", "title=Deneme Şarkı", "-metadata", "artist=Sanatçı",
       M("song.mp3"))
    ff("-f", "lavfi", "-i", "sine=frequency=550", "-t", "3", "-c:a", "flac", M("tone.flac"))
    ff("-f", "lavfi", "-i", "sine=frequency=660", "-t", "8", "-c:a", "aac", M("audio_only.mp4"))
    open(M("video.srt"), "w", encoding="utf-8").write("1\n00:00:00,500 --> 00:00:04,000\nMerhaba ş ğ ı\n")
    im = Image.new("RGB", (800, 500), (255, 255, 255))
    ImageDraw.Draw(im).ellipse([250, 100, 550, 400], fill=(220, 30, 60))
    ImageDraw.Draw(im).rectangle([380, 230, 420, 270], fill=(255, 255, 255))   # içteki beyaz delik
    im.save(M("white_bg.jpg"), quality=95)
    im.save(M("image.png"))
    im.save(M("image.webp"))
    im.save(M("image.bmp"))
    im.save(M("image.tiff"))
    im.save(M("image.ico"), sizes=[(16, 16), (48, 48), (256, 256)])
    frames = [Image.new("RGB", (120, 90), (i * 20, 40, 90)) for i in range(6)]
    frames[0].save(M("anim.gif"), save_all=True, append_images=frames[1:], duration=80, loop=0)
    import pillow_heif
    pillow_heif.register_heif_opener()
    im.save(M("image.heic"), quality=70)
    im.save(M("image.avif"), quality=70)
    import imagecodecs
    open(M("image.jxl"), "wb").write(imagecodecs.jpegxl_encode(np.asarray(im)))
    open(M("vector.svg"), "w").write('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">'
                                     '<circle cx="32" cy="32" r="30" fill="#3ea6ff"/></svg>')


def _write_models():
    """Küçük bir küpü desteklenen tüm 3D biçimlerinde yazar (yalnızca numpy)."""
    import json
    import struct
    import zipfile
    V = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], dtype=np.float32)
    F = np.array([[0, 2, 3], [0, 3, 1], [4, 5, 7], [4, 7, 6], [0, 1, 5], [0, 5, 4],
                  [2, 6, 7], [2, 7, 3], [0, 4, 6], [0, 6, 2], [1, 3, 7], [1, 7, 5]], dtype=np.int64)
    tri = V[F]
    with open(M("cube.stl"), "wb") as f:
        f.write(b"\0" * 80 + struct.pack("<I", len(F)))
        for t_ in tri:
            f.write(struct.pack("<12fH", 0, 0, 0, *t_.reshape(-1), 0))
    with open(M("cube_ascii.stl"), "w") as f:
        f.write("solid c\n")
        for t_ in tri:
            f.write("facet normal 0 0 0\nouter loop\n" + "".join(f"vertex {a} {b} {c}\n" for a, b, c in t_)
                    + "endloop\nendfacet\n")
        f.write("endsolid c\n")
    open(M("cube.mtl"), "w").write("newmtl red\nKd 0.9 0.1 0.1\n")
    with open(M("cube.obj"), "w") as f:
        f.write("mtllib cube.mtl\nusemtl red\n" + "".join(f"v {a} {b} {c}\n" for a, b, c in V))
        f.write("".join(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in F))
    with open(M("cube.ply"), "wb") as f:
        f.write(f"ply\nformat binary_little_endian 1.0\nelement vertex {len(V)}\nproperty float x\n"
                f"property float y\nproperty float z\nelement face {len(F)}\n"
                f"property list uchar int vertex_indices\nend_header\n".encode())
        f.write(V.tobytes())
        for a, b, c in F:
            f.write(struct.pack("<B3i", 3, a, b, c))
    with open(M("cube.off"), "w") as f:
        f.write(f"OFF\n{len(V)} {len(F)} 0\n" + "".join(f"{a} {b} {c}\n" for a, b, c in V)
                + "".join(f"3 {a} {b} {c}\n" for a, b, c in F))
    idx = F.astype(np.uint16).tobytes()
    binb = idx + b"\0" * (-len(idx) % 4) + V.tobytes()
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"mesh": 0, "translation": [5, 0, 0]}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 1}, "indices": 0, "material": 0}]}],
          "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.1, 0.4, 0.9, 1]}}],
          "buffers": [{"byteLength": len(binb)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(idx)},
                          {"buffer": 0, "byteOffset": len(idx) + (-len(idx) % 4), "byteLength": V.nbytes}],
          "accessors": [{"bufferView": 0, "componentType": 5123, "count": F.size, "type": "SCALAR"},
                        {"bufferView": 1, "componentType": 5126, "count": len(V), "type": "VEC3",
                         "min": [0, 0, 0], "max": [1, 1, 1]}]}
    jb = json.dumps(js).encode()
    jb += b" " * (-len(jb) % 4)
    with open(M("cube.glb"), "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(jb) + 8 + len(binb)))
        f.write(struct.pack("<I4s", len(jb), b"JSON") + jb)
        f.write(struct.pack("<I4s", len(binb), b"BIN\0") + binb)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/'
           'core/2015/02"><resources><object id="1" type="model"><mesh><vertices>'
           + "".join(f'<vertex x="{a}" y="{b}" z="{c}"/>' for a, b, c in V) + "</vertices><triangles>"
           + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F)
           + '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    with zipfile.ZipFile(M("cube.3mf"), "w") as z:
        z.writestr("3D/3dmodel.model", xml)


MODEL_FILES = ("cube.stl", "cube_ascii.stl", "cube.obj", "cube.ply", "cube.off", "cube.glb", "cube.3mf")


@check("3D modeller üretildi")
def _models_written():
    _write_models()


# ------------------------------------------------------------------ çekirdek
@check("dosya türleri tanınıyor")
def _formats():
    exp = {"video.mp4": "video", "video.avi": "video", "song.mp3": "audio", "tone.flac": "audio",
           "image.jxl": "image", "image.heic": "image", "image.ico": "image", "anim.gif": "image",
           "vector.svg": "image", "video.srt": None, "cube.stl": "model", "x.GLB": "model", "x.gltf": "model",
           "cube.3mf": "model", "cube.obj": "model", "cube.ply": "model"}
    for f, k in exp.items():
        assert kind_of(f) == k, (f, kind_of(f))


@check("tüm görsel biçimleri açılıyor")
def _images():
    for f in ("white_bg.jpg", "image.png", "image.webp", "image.bmp", "image.tiff", "image.ico", "anim.gif",
              "image.heic", "image.avif", "image.jxl", "vector.svg"):
        li = image_io.load_image(M(f))
        assert li is not None and not li.first.isNull(), f
    assert image_io.load_image(M("anim.gif")).animated


@check("3D biçimleri açılıyor (stl/obj/ply/off/glb/3mf) + küçük resim")
def _models():
    from kamug.model_io import load_model, render_preview
    for f in MODEL_FILES:
        m = load_model(M(f))
        assert m.triangles == 12, (f, m.triangles)
        assert np.allclose(m.size, 1.0, atol=1e-4), (f, m.size)
    assert load_model(M("cube.stl")).vertices == 8
    assert load_model(M("cube.obj")).parts[0].color[:3] == (0.9, 0.1, 0.1)
    assert abs(load_model(M("cube.glb")).bmin[0] - 5) < 1e-5     # düğüm dönüşümü uygulandı
    img = render_preview(load_model(M("cube.glb")), 160, 90)
    assert img.width() == 160 and img.pixelColor(80, 45) != img.pixelColor(2, 2), "küçük resim boş"


@check("Draco sıkıştırılmış GLB (geometri + normal + UV doku)")
def _draco_glb():
    import io
    import json
    import struct
    import DracoPy
    from PIL import Image
    from kamug.model_io import load_model, render_preview

    pts = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=np.float32)
    faces = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
    uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], dtype=np.float64)
    nrm = np.array([[0, 0, 1], [0, 0, 1], [0, 0, 1], [0, 0, 1]], dtype=np.float64)
    draco_buf = DracoPy.encode(pts, faces=faces, tex_coord=uv, normals=nrm)
    dec = DracoPy.decode(draco_buf)
    uid = {0: "POSITION", 1: "NORMAL", 3: "TEXCOORD_0"}
    d_attrs = {uid[a["attribute_type"]]: a["unique_id"] for a in dec.attributes if a.get("attribute_type") in uid}

    pbuf = io.BytesIO()
    Image.new("RGB", (32, 32), (220, 40, 40)).save(pbuf, format="PNG")
    png = pbuf.getvalue()
    d_pad = draco_buf + b"\x00" * (-len(draco_buf) % 4)
    binb = d_pad + png + b"\x00" * (-(len(d_pad) + len(png)) % 4)
    js = {
        "asset": {"version": "2.0"},
        "extensionsUsed": ["KHR_draco_mesh_compression"],
        "extensionsRequired": ["KHR_draco_mesh_compression"],
        "buffers": [{"byteLength": len(binb)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(draco_buf)},
            {"buffer": 0, "byteOffset": len(d_pad), "byteLength": len(png)},
        ],
        "accessors": [
            {"componentType": 5126, "count": 4, "type": "VEC3"},
            {"componentType": 5126, "count": 4, "type": "VEC3"},
            {"componentType": 5126, "count": 4, "type": "VEC2"},
            {"componentType": 5125, "count": 6, "type": "SCALAR"},
        ],
        "images": [{"bufferView": 1, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "meshes": [{"primitives": [{
            "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
            "indices": 3, "material": 0,
            "extensions": {"KHR_draco_mesh_compression": {"bufferView": 0, "attributes": d_attrs}},
        }]}],
        "nodes": [{"mesh": 0, "translation": [2, 0, 0]}],
        "scenes": [{"nodes": [0]}], "scene": 0,
    }
    jb = json.dumps(js).encode()
    jb += b" " * (-len(jb) % 4)
    p = os.path.join(TMP, "draco_tex.glb")
    with open(p, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(jb) + 8 + len(binb)))
        f.write(struct.pack("<I4s", len(jb), b"JSON") + jb)
        f.write(struct.pack("<I4s", len(binb), b"BIN\0") + binb)
    m = load_model(p)
    assert m.triangles == 2 and abs(m.bmin[0] - 2.0) < 1e-4, (m.triangles, m.bmin)
    part = m.parts[0]
    assert part.texture is not None and part.texture.width() == 32
    assert part.uv is not None and part.uv.shape == (6, 2)
    img = render_preview(m, 160, 90)
    c = img.pixelColor(80, 45)
    assert c.red() > c.blue() + 50, (c.red(), c.green(), c.blue())


@check("3D: Meshopt + Quantization + KTX2 + PBR + Animasyon + USD/DAE")
def _models_extended():
    import json
    import struct
    from compression import zstd
    import meshopt
    from kamug.model_io import load_model, _load_ktx2

    # 1. Meshopt + Quantization + Animasyon + PBR GLB
    pts = np.array([[0, 0, 0], [1000, 0, 0], [0, 1000, 0]], dtype=np.int16)
    pos_pad = np.pad(pts, ((0, 0), (0, 1)), constant_values=0)  # 8-byte stride (multiple of 4 for meshopt)
    enc_v = bytes(meshopt.encode_gltf_buffer(pos_pad, "ATTRIBUTES"))
    idx = np.array([[0, 1, 2]], dtype=np.uint32)
    enc_i = bytes(meshopt.encode_gltf_buffer(idx.reshape(-1), "TRIANGLES"))
    times = np.array([0.0, 1.0], dtype=np.float32).tobytes()
    trans = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]], dtype=np.float32).tobytes()

    # Zstd-sıkıştırılmış 4x4 RGBA8 KTX2 dokusu
    raw_px = np.tile(np.array([40, 200, 60, 255], dtype=np.uint8), (4, 4, 1)).tobytes()
    z_px = zstd.compress(raw_px)
    hdr = struct.pack("<12s9I4I2Q", b"\xabKTX 20\xbb\r\n\x1a\n",
                      37, 1, 4, 4, 0, 0, 1, 1, 2,   # VK_FORMAT_R8G8B8A8_UNORM, Zstd
                      0, 0, 0, 0, 0, 0)
    lvl_off = len(hdr) + 24
    ktx2 = hdr + struct.pack("<3Q", lvl_off, len(z_px), len(raw_px)) + z_px
    qktx = _load_ktx2(ktx2)
    assert qktx is not None and qktx.width() == 4 and qktx.pixelColor(1, 1).green() == 200

    uv_raw = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32).tobytes()
    chunks = [enc_v, enc_i, times, trans, uv_raw, ktx2]
    offs, binb = [], bytearray()
    for ch in chunks:
        pad = (-len(binb)) % 4
        binb.extend(b"\x00" * pad)
        offs.append((len(binb), len(ch)))
        binb.extend(ch)
    binb.extend(b"\x00" * ((-len(binb)) % 4))

    js = {
        "asset": {"version": "2.0"},
        "extensionsUsed": ["EXT_meshopt_compression", "KHR_mesh_quantization", "KHR_texture_basisu"],
        "extensionsRequired": ["EXT_meshopt_compression", "KHR_mesh_quantization"],
        "buffers": [{"byteLength": len(binb)}],
        "bufferViews": [
            {"buffer": 0, "byteLength": 3 * 8, "byteStride": 8,
             "extensions": {"EXT_meshopt_compression": {
                 "buffer": 0, "byteOffset": offs[0][0], "byteLength": offs[0][1],
                 "byteStride": 8, "count": 3, "mode": "ATTRIBUTES"}}},
            {"buffer": 0, "byteLength": 3 * 4,
             "extensions": {"EXT_meshopt_compression": {
                 "buffer": 0, "byteOffset": offs[1][0], "byteLength": offs[1][1],
                 "byteStride": 4, "count": 3, "mode": "TRIANGLES"}}},
            {"buffer": 0, "byteOffset": offs[2][0], "byteLength": offs[2][1]},
            {"buffer": 0, "byteOffset": offs[3][0], "byteLength": offs[3][1]},
            {"buffer": 0, "byteOffset": offs[4][0], "byteLength": offs[4][1]},
            {"buffer": 0, "byteOffset": offs[5][0], "byteLength": offs[5][1]},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5122, "count": 3, "type": "VEC3", "normalized": True},
            {"bufferView": 1, "componentType": 5125, "count": 3, "type": "SCALAR"},
            {"bufferView": 2, "componentType": 5126, "count": 2, "type": "SCALAR"},
            {"bufferView": 3, "componentType": 5126, "count": 2, "type": "VEC3"},
            {"bufferView": 4, "componentType": 5126, "count": 3, "type": "VEC2"},
        ],
        "images": [{"bufferView": 5, "mimeType": "image/ktx2"}],
        "textures": [{"extensions": {"KHR_texture_basisu": {"source": 0}}}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.4, "roughnessFactor": 0.3},
                       "normalTexture": {"index": 0}, "emissiveFactor": [0.1, 0.2, 0.3]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 4}, "indices": 1, "material": 0}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}], "scene": 0,
        "animations": [{"name": "Slide", "samplers": [{"input": 2, "output": 3, "interpolation": "LINEAR"}],
                        "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]}],
    }
    jb = json.dumps(js).encode()
    jb += b" " * (-len(jb) % 4)
    p = os.path.join(TMP, "meshopt_anim.glb")
    with open(p, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(jb) + 8 + len(binb)))
        f.write(struct.pack("<I4s", len(jb), b"JSON") + jb)
        f.write(struct.pack("<I4s", len(binb), b"BIN\0") + bytes(binb))
    m = load_model(p)
    assert m.triangles == 1 and len(m.animations) == 1 and m.animations[0]["name"] == "Slide"
    assert m.parts[0].texture is not None and m.parts[0].normal_tex is not None
    assert abs(m.parts[0].metallic - 0.4) < 1e-4

    # 2. USD / USDA
    usda = os.path.join(TMP, "tri.usda")
    with open(usda, "w", encoding="utf-8") as f:
        f.write('#usda 1.0\n(\n    upAxis = "Y"\n)\ndef Mesh "Tri" {\n'
                '    int[] faceVertexCounts = [3]\n'
                '    int[] faceVertexIndices = [0, 1, 2]\n'
                '    point3f[] points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]\n}\n')
    mu = load_model(usda)
    assert mu.triangles == 1, mu.triangles

    # 3. Collada (.dae via assimp-py, aynı motor FBX'i okur)
    dae = os.path.join(TMP, "tri.dae")
    with open(dae, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="utf-8"?>'
                '<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">'
                '<library_geometries><geometry id="g"><mesh>'
                '<source id="p"><float_array id="pa" count="9">0 0 0 1 0 0 0 1 0</float_array>'
                '<technique_common><accessor source="#pa" count="3" stride="3">'
                '<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
                '</accessor></technique_common></source>'
                '<vertices id="v"><input semantic="POSITION" source="#p"/></vertices>'
                '<triangles count="1"><input semantic="VERTEX" source="#v" offset="0"/><p>0 1 2</p></triangles>'
                '</mesh></geometry></library_geometries>'
                '<library_visual_scenes><visual_scene id="s"><node id="n"><instance_geometry url="#g"/></node></visual_scene></library_visual_scenes>'
                '<scene><instance_visual_scene url="#s"/></scene></COLLADA>')
    md = load_model(dae)
    assert md.triangles == 1, md.triangles


@check("belge görüntüleyici: PDF, Excel/CSV, DOCX, Markdown + varsayılan gizlilik")
def _doc_viewer():
    import zipfile
    from PIL import Image
    import openpyxl
    from kamug import layout_prefs as lp
    from kamug.library import Library
    from kamug.doc_viewer import DocViewer, render_pdf_thumb, read_sheet_data, read_docx_html

    d = os.path.join(TMP, "docs_test")
    os.makedirs(d, exist_ok=True)
    # 1. PDF
    pdf_p = os.path.join(d, "ornek.pdf")
    Image.new("RGB", (200, 260), (240, 245, 255)).save(pdf_p, "PDF")
    # 2. XLSX
    xlsx_p = os.path.join(d, "tablo.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Malzeme"
    ws.append(["Parça", "Adet"])
    ws.append(["Kanat", 2])
    wb.create_sheet("Notlar").append(["Test"])
    wb.save(xlsx_p)
    # 3. CSV
    csv_p = os.path.join(d, "liste.csv")
    with open(csv_p, "w", encoding="utf-8") as f:
        f.write("Ad;Deger\nA;10\nB;20\n")
    # 4. DOCX
    docx_p = os.path.join(d, "rapor.docx")
    with zipfile.ZipFile(docx_p, "w") as z:
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8"?>'
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>Merhaba kamug</w:t></w:r></w:p></w:body></w:document>')
    # 5. Markdown
    md_p = os.path.join(d, "not.md")
    with open(md_p, "w", encoding="utf-8") as f:
        f.write("# Başlık\n\n- madde 1\n")

    assert kind_of(pdf_p) == "doc" and kind_of(xlsx_p) == "doc" and kind_of(docx_p) == "doc"
    # Varsayılanda klasör taraması belgeleri gizler, ama doğrudan açılan belge yine açılır
    assert lp.get("show_docs") is False
    lib = Library()
    assert len(lib.scan_folder(d)) == 0
    cur = lib.open_path(pdf_p)
    assert cur is not None and cur.is_doc and cur.path == os.path.abspath(pdf_p)
    lp.prefs.data["show_docs"] = True
    try:
        assert len(lib.scan_folder(d)) == 5
    finally:
        lp.prefs.data.pop("show_docs", None)

    # Küçük resim ve okuyucular
    th = render_pdf_thumb(pdf_p, 160, 90)
    assert not th.isNull() and th.width() > 0
    sheets = read_sheet_data(xlsx_p)
    assert len(sheets) == 2 and sheets[0][0] == "Malzeme" and sheets[0][1][1] == ["Kanat", "2"]
    csheets = read_sheet_data(csv_p)
    assert csheets[0][1][1] == ["A", "10"]
    assert "Merhaba kamug" in read_docx_html(docx_p)

    # DocViewer bileşeni (ekran dışı)
    dv = DocViewer()
    for path in (pdf_p, xlsx_p, csv_p, docx_p, md_p):
        dv.load(path)
    dv.zoom_by(1.1)
    dv.reset_view()
    dv.clear()


@check("belge görüntüleyici 2: PPTX, ODP, ODT, ODS, EPUB, CBZ, RTF, EML, ICS, TTF")
def _doc_viewer_ext():
    import io
    import zipfile
    from PIL import Image
    from kamug.doc_viewer import (
        DocViewer, render_doc_thumb, read_sheet_data, read_pptx_html, read_odp_html,
        read_odt_html, read_epub_html, read_rtf_html, read_eml_html, read_ics_html,
    )

    d = os.path.join(TMP, "docs_ext_test")
    os.makedirs(d, exist_ok=True)

    # Küçük PNG baytları
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (80, 140, 220)).save(buf, "PNG")
    png_bytes = buf.getvalue()

    # 1. PPTX
    pptx_p = os.path.join(d, "sunum.pptx")
    with zipfile.ZipFile(pptx_p, "w") as z:
        z.writestr("ppt/presentation.xml",
                   '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>')
        z.writestr("ppt/_rels/presentation.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
                   '</Relationships>')
        z.writestr("ppt/slides/slide1.xml",
                   '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                   '<p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
                   '<p:txBody><a:p><a:r><a:t>KINESIS Sunum</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>')
        z.writestr("ppt/slides/_rels/slide1.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
                   '</Relationships>')
        z.writestr("ppt/notesSlides/notesSlide1.xml",
                   '<p:notes xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                   '<p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr>'
                   '<p:txBody><a:p><a:r><a:t>Konusmaci notu</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:notes>')

    # 2. ODT
    odt_p = os.path.join(d, "yazi.odt")
    with zipfile.ZipFile(odt_p, "w") as z:
        z.writestr("content.xml",
                   '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<office:body><office:text><text:h text:outline-level="1">Baslik</text:h>'
                   '<text:p>ODT metni</text:p></office:text></office:body></office:document-content>')

    # 3. ODS
    ods_p = os.path.join(d, "hesap.ods")
    with zipfile.ZipFile(ods_p, "w") as z:
        z.writestr("content.xml",
                   '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<office:body><office:spreadsheet><table:table table:name="Veri">'
                   '<table:table-row><table:table-cell><text:p>X</text:p></table:table-cell>'
                   '<table:table-cell table:number-columns-repeated="2"><text:p>42</text:p></table:table-cell></table:table-row>'
                   '</table:table></office:spreadsheet></office:body></office:document-content>')

    # 4. ODP
    odp_p = os.path.join(d, "slayt.odp")
    with zipfile.ZipFile(odp_p, "w") as z:
        z.writestr("content.xml",
                   '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
                   'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<office:body><office:presentation><draw:page>'
                   '<draw:frame presentation:class="title"><draw:text-box><text:p>ODP Slayt</text:p></draw:text-box></draw:frame>'
                   '</draw:page></office:presentation></office:body></office:document-content>')

    # 5. EPUB
    epub_p = os.path.join(d, "kitap.epub")
    with zipfile.ZipFile(epub_p, "w") as z:
        z.writestr("META-INF/container.xml",
                   '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<metadata><dc:title>Deneme Kitap</dc:title><dc:creator>Yazar</dc:creator></metadata>'
                   '<manifest>'
                   '<item id="cov" href="cover.png" media-type="image/png" properties="cover-image"/>'
                   '<item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
                   '</manifest><spine><itemref idref="ch1"/></spine></package>')
        z.writestr("OEBPS/cover.png", png_bytes)
        z.writestr("OEBPS/ch1.xhtml", '<html><body><p>Bolum bir icerigi</p><img src="cover.png"/></body></html>')

    # 6. CBZ
    cbz_p = os.path.join(d, "cizgi.cbz")
    with zipfile.ZipFile(cbz_p, "w") as z:
        z.writestr("page_01.png", png_bytes)
        z.writestr("page_02.png", png_bytes)

    # 7. RTF (Türkçe cp1254 + Unicode)
    rtf_p = os.path.join(d, "not.rtf")
    with open(rtf_p, "wb") as f:
        f.write(rb"{\rtf1\ansi\ansicpg1254 {\fonttbl{\f0 Arial;}} \b Merhaba \u287?\'fe\b0 \par Satir 2}")

    # 8. EML
    eml_p = os.path.join(d, "ileti.eml")
    with open(eml_p, "w", encoding="utf-8") as f:
        f.write("From: ali@example.com\nTo: veli@example.com\nSubject: Toplanti\n\nMerhaba dunya.\n")

    # 9. ICS
    ics_p = os.path.join(d, "takvim.ics")
    with open(ics_p, "w", encoding="utf-8") as f:
        f.write("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Tasarim Gozden Gecirme\n"
                "DTSTART:20261226T140000Z\nDTEND:20261226T150000Z\nLOCATION:Ankara\nEND:VEVENT\nEND:VCALENDAR\n")

    # Okuyucu doğrulamaları
    pptx_h = read_pptx_html(pptx_p)
    assert "KINESIS Sunum" in pptx_h and "Konusmaci notu" in pptx_h
    assert "ODT metni" in read_odt_html(odt_p)
    assert "ODP Slayt" in read_odp_html(odp_p)
    ods_s = read_sheet_data(ods_p)
    assert ods_s[0][0] == "Veri" and ods_s[0][1][0] == ["X", "42", "42"]
    epub_h = read_epub_html(epub_p)
    assert "Deneme Kitap" in epub_h and "Bolum bir icerigi" in epub_h and "data:image/png;base64," in epub_h
    rtf_h = read_rtf_html(rtf_p)
    assert "<b>Merhaba" in rtf_h and "Satir 2" in rtf_h
    assert "Toplanti" in read_eml_html(eml_p) and "Merhaba dunya." in read_eml_html(eml_p)
    assert "Tasarim Gozden Gecirme" in read_ics_html(ics_p) and "Ankara" in read_ics_html(ics_p)

    # CBZ ve EPUB küçük resimleri
    th_cbz = render_doc_thumb(cbz_p, 160, 90)
    assert not th_cbz.isNull() and th_cbz.width() > 0
    th_epub = render_doc_thumb(epub_p, 160, 90)
    assert not th_epub.isNull() and th_epub.width() > 0

    # DocViewer bileşeniyle hepsini yükle
    dv = DocViewer()
    all_paths = [pptx_p, odt_p, ods_p, odp_p, epub_p, cbz_p, rtf_p, eml_p, ics_p]
    win_font = r"C:\Windows\Fonts\arial.ttf"
    if os.path.isfile(win_font):
        all_paths.append(win_font)
    for p in all_paths:
        assert kind_of(p) == "doc", p
        dv.load(p)
    dv.load(cbz_p)
    dv.comic.goto_page(1)
    assert dv.comic._idx == 1
    dv.zoom_by(1.1)
    dv.reset_view()
    dv.clear()


@check("arşiv (ZIP/TAR), 2B CAD (DXF) ve tek başına G-code")
def _doc_archive_dxf_gcode():
    import tarfile
    import zipfile
    import ezdxf
    from kamug.model_io import load_model, render_preview
    from kamug.doc_viewer import DocViewer, render_doc_thumb, read_archive_entries, read_dxf_geometry

    d = os.path.join(TMP, "docs_ext3_test")
    os.makedirs(d, exist_ok=True)

    # 1. ZIP & TAR.GZ
    zip_p = os.path.join(d, "paket.zip")
    with zipfile.ZipFile(zip_p, "w") as z:
        z.writestr("klasor/a.txt", "merhaba")
        z.writestr("klasor/b.json", '{"x": 1}')
    tar_p = os.path.join(d, "arsiv.tar.gz")
    with tarfile.open(tar_p, "w:gz") as tf:
        tf.add(zip_p, arcname="paket.zip")

    z_ent, z_sz, _ = read_archive_entries(zip_p)
    assert len(z_ent) == 2 and z_sz > 0
    t_ent, t_sz, _ = read_archive_entries(tar_p)
    assert len(t_ent) == 1 and t_ent[0][0] == "paket.zip"

    # 2. DXF
    dxf_p = os.path.join(d, "parca.dxf")
    ddoc = ezdxf.new()
    msp = ddoc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"color": 1})
    msp.add_line((100, 0), (100, 50))
    msp.add_circle((50, 25), 15, dxfattribs={"color": 3})
    msp.add_text("KINESIS", dxfattribs={"height": 5}).set_placement((10, 10))
    ddoc.saveas(dxf_p)

    geom = read_dxf_geometry(dxf_p)
    assert geom["entities"] >= 4 and len(geom["polylines"]) >= 3 and len(geom["texts"]) == 1
    th_dxf = render_doc_thumb(dxf_p, 160, 90)
    assert not th_dxf.isNull() and th_dxf.width() == 160

    dv = DocViewer()
    for p in (zip_p, tar_p, dxf_p):
        assert kind_of(p) == "doc", p
        dv.load(p)
    dv.load(zip_p)
    dv.archive.edit_filter.setText("json")
    assert dv.archive.model.rowCount() == 1
    dv.load(dxf_p)
    dv.zoom_by(1.2)
    dv.reset_view()
    dv.clear()

    # 3. Tek başına G-code (3B model olarak)
    gc_p = os.path.join(d, "baski.gcode")
    with open(gc_p, "w", encoding="utf-8") as f:
        f.write(
            "; filament_colour = #4A90E2\n"
            "G90\nM83\n"
            "G1 Z0.2 F1200\n"
            "G0 X0 Y0\n"
            "G1 X20 Y0 E1.2 F1800\n"
            "G1 X20 Y20 E1.2\n"
            "G1 X0 Y20 E1.2\n"
            "G1 X0 Y0 E1.2\n"
            "G1 Z0.4\n"
            "G1 X20 Y0 E1.2\n"
        )
    assert kind_of(gc_p) == "model"
    m = load_model(gc_p)
    assert m.triangles > 0 and m.fmt == "GCODE"
    im = render_preview(m, 160, 120)
    assert not im.isNull() and im.width() == 160


@check("veritabanı (SQLite/NumPy), Jupyter (IPYNB), KML, JAR ve kod renklendirme")
def _doc_db_code():
    import json
    import sqlite3
    import zipfile
    from kamug.doc_viewer import DocViewer, read_sheet_data, read_ipynb_html, read_kml_html

    d = os.path.join(TMP, "docs_db_code_test")
    os.makedirs(d, exist_ok=True)

    # 1. SQLite (.sqlite)
    db_p = os.path.join(d, "ornek.sqlite")
    if os.path.exists(db_p):
        os.remove(db_p)
    con = sqlite3.connect(db_p)
    con.execute("CREATE TABLE uyeler (id INTEGER, ad TEXT, veri BLOB)")
    con.execute("INSERT INTO uyeler VALUES (1, 'Yigit', ?)", (b"\x01\x02\x03",))
    con.execute("CREATE TABLE notlar (baslik TEXT)")
    con.execute("INSERT INTO notlar VALUES ('Deneme')")
    con.commit()
    con.close()
    sheets = read_sheet_data(db_p)
    assert len(sheets) == 2 and {s[0] for s in sheets} == {"uyeler", "notlar"}
    uyeler = dict(sheets)["uyeler"]
    assert uyeler[0] == ["id", "ad", "veri"] and uyeler[1][1] == "Yigit" and "<BLOB 3 B>" in uyeler[1][2]

    # 2. NumPy (.npy / .npz)
    npy_p = os.path.join(d, "matris.npy")
    np.save(npy_p, np.array([[1, 2], [3, 4]]))
    npz_p = os.path.join(d, "paket.npz")
    np.savez(npz_p, a=np.array([10, 20]), b=np.array([[5, 6]]))
    assert read_sheet_data(npy_p)[0][1] == [["1", "2"], ["3", "4"]]
    assert len(read_sheet_data(npz_p)) == 2

    # 3. Jupyter Notebook (.ipynb)
    nb_p = os.path.join(d, "analiz.ipynb")
    with open(nb_p, "w", encoding="utf-8") as f:
        json.dump({
            "cells": [
                {"cell_type": "markdown", "source": ["# Analiz\n"]},
                {"cell_type": "code", "execution_count": 1, "source": ["print(42)"],
                 "outputs": [{"output_type": "stream", "text": ["42\n"]}]},
            ]
        }, f)
    nb_h = read_ipynb_html(nb_p)
    assert "Analiz" in nb_h and "print(42)" in nb_h and "42" in nb_h

    # 4. KML
    kml_p = os.path.join(d, "rota.kml")
    with open(kml_p, "w", encoding="utf-8") as f:
        f.write('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Ankara</name>'
                '<Placemark><name>Gazi</name><Point><coordinates>32.82,39.94,0</coordinates></Point></Placemark>'
                '</Document></kml>')
    kml_h = read_kml_html(kml_p)
    assert "Ankara" in kml_h and "Gazi" in kml_h and "32.82,39.94,0" in kml_h

    # 5. JAR + kod dosyası (.py, .pem)
    jar_p = os.path.join(d, "app.jar")
    with zipfile.ZipFile(jar_p, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    py_p = os.path.join(d, "ornek.py")
    with open(py_p, "w", encoding="utf-8") as f:
        f.write("def merhaba(x=42):\n    # yorum\n    return 'selam'\n")
    pem_p = os.path.join(d, "cert.pem")
    with open(pem_p, "w", encoding="utf-8") as f:
        f.write("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n")

    dv = DocViewer()
    for p in (db_p, npy_p, npz_p, nb_p, kml_p, jar_p, py_p, pem_p):
        assert kind_of(p) == "doc", p
        dv.load(p)
    dv.load(py_p)
    assert dv.text.plain.gutter_width() > 20 and dv.text.plain.highlighter._lang == "py"
    dv.load(db_p)
    assert dv.sheet.tabs.count() == 2
    dv.clear()


@check("arşiv (7z şifreli + ZIP klasör gezinti + çıkarma) ve AI/GeoJSON/GPX/VCF/FB2")
def _doc_archive_pro():
    import json
    import zipfile
    import py7zr
    from PIL import Image
    from kamug.doc_readers import ArchiveReader, ArchivePasswordError
    from kamug.doc_viewer import (
        DocViewer, read_geojson_html, read_gpx_html, read_vcf_html, read_fb2_html,
    )

    d = os.path.join(TMP, "docs_arc_pro_test")
    os.makedirs(d, exist_ok=True)

    # 1. Normal + Şifreli 7z (py7zr)
    src_txt = os.path.join(d, "gizli.txt")
    with open(src_txt, "w", encoding="utf-8") as f:
        f.write("gizli kamug icerigi")
    sz_p = os.path.join(d, "sifreli.7z")
    with py7zr.SevenZipFile(sz_p, "w", password="parola123") as z:
        z.set_encrypted_header(True)
        z.write(src_txt, arcname="ic/gizli.txt")

    # Yanlış/boş parola ArchivePasswordError vermeli
    try:
        ArchiveReader(sz_p, password="")
        raise AssertionError("boş parolayla açılmamalıydı")
    except ArchivePasswordError:
        pass

    ar7 = ArchiveReader(sz_p, password="parola123")
    assert ar7.kind == "7z" and ar7.has_encrypted and len(ar7.entries) >= 1
    out_dir = os.path.join(d, "out_7z")
    ext_p = ar7.extract_member("ic/gizli.txt", out_dir, password="parola123")
    with open(ext_p, "r", encoding="utf-8") as f:
        assert f.read() == "gizli kamug icerigi"

    # 2. Klasörlü ZIP gezintisi + çift tıkla aç sinyali
    zip_p = os.path.join(d, "proje.zip")
    with zipfile.ZipFile(zip_p, "w") as z:
        z.writestr("docs/readme.txt", "selam")
        z.writestr("src/main.py", "print(1)")
        z.writestr("kok.txt", "kok")

    dv = DocViewer()
    opened = []
    dv.open_file_requested.connect(opened.append)
    dv.load(zip_p)
    # Kök görünümde 2 klasör (docs/, src/) + 1 dosya (kok.txt) = 3 satır
    assert dv.archive.model.rowCount() == 3
    # docs/ klasörüne gir (sıra 0)
    dv.archive._on_double_click(dv.archive.model.index(0, 0))
    assert dv.archive.model._cwd == "docs/" and dv.archive.model.rowCount() == 1
    # docs/readme.txt çift tık → çıkarıp sinyal yaymalı
    dv.archive._on_double_click(dv.archive.model.index(0, 0))
    assert len(opened) == 1 and opened[0].endswith("readme.txt") and os.path.isfile(opened[0])
    dv.archive.go_up()
    assert dv.archive.model._cwd == ""

    # 2b. İç içe ZIP (ZIP içinde ZIP açılmalı ve geri dönüş sinyali çalışmalı)
    inner_z = os.path.join(d, "ic.zip")
    with zipfile.ZipFile(inner_z, "w") as z:
        z.writestr("derin.txt", "merhaba derin")
    outer_z = os.path.join(d, "dis.zip")
    with zipfile.ZipFile(outer_z, "w") as z:
        z.write(inner_z, arcname="alt/ic.zip")

    nested_opened = []
    back_hits = []
    dv.open_file_requested.disconnect()
    dv.open_file_requested.connect(nested_opened.append)
    dv.back_to_parent_requested.connect(lambda: back_hits.append(1))
    dv.load(outer_z)
    dv.archive._on_double_click(dv.archive.model.index(0, 0))  # alt/
    dv.archive._on_double_click(dv.archive.model.index(0, 0))  # ic.zip
    assert len(nested_opened) == 1 and os.path.isfile(nested_opened[0])
    # Aynı DocViewer'da iç ZIP'i aç (eskiden clear() geçici dosyayı siliyordu!)
    dv.archive.set_has_parent(True)
    dv.load(nested_opened[0])
    assert dv.archive.model.rowCount() == 1 and dv.archive.btn_up.isEnabled()
    dv.archive.go_up()
    assert len(back_hits) == 1
    dv.archive.set_has_parent(False)

    # 3. AI (PDF uyumlu), GeoJSON, GPX, VCF, FB2
    ai_p = os.path.join(d, "logo.ai")
    Image.new("RGB", (120, 120), (200, 220, 240)).save(ai_p, "PDF")

    geo_p = os.path.join(d, "alan.geojson")
    with open(geo_p, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "Ankara"}, "geometry": {"type": "Point", "coordinates": [32.85, 39.92]}}
        ]}, f)

    gpx_p = os.path.join(d, "yuruyus.gpx")
    with open(gpx_p, "w", encoding="utf-8") as f:
        f.write('<gpx version="1.1"><trk><name>Kizilay</name><trkseg>'
                '<trkpt lat="39.92" lon="32.85"/><trkpt lat="39.93" lon="32.86"/>'
                '</trkseg></trk></gpx>')

    vcf_p = os.path.join(d, "kisi.vcf")
    with open(vcf_p, "w", encoding="utf-8") as f:
        f.write("BEGIN:VCARD\nFN:Yigit Ozsoy\nORG:KINESIS\nTEL:+905550000000\nEND:VCARD\n")

    fb2_p = os.path.join(d, "roman.fb2")
    with open(fb2_p, "w", encoding="utf-8") as f:
        f.write('<FictionBook><description><title-info><book-title>Uzay</book-title></title-info></description>'
                '<body><section><p>Birinci paragraf.</p></section></body></FictionBook>')

    assert "Ankara" in read_geojson_html(geo_p)
    assert "Kizilay" in read_gpx_html(gpx_p)
    assert "Yigit Ozsoy" in read_vcf_html(vcf_p) and "KINESIS" in read_vcf_html(vcf_p)
    assert "Uzay" in read_fb2_html(fb2_p) and "Birinci paragraf." in read_fb2_html(fb2_p)

    for p in (ai_p, geo_p, gpx_p, vcf_p, fb2_p):
        assert kind_of(p) == "doc", p
        dv.load(p)
    dv.archive.load(sz_p, password="parola123")
    assert "🔒" in dv.archive.lbl_info.text()
    dv.clear()


@check("3D dönüştürme (stl/obj/3mf/glb/ply) ve ölçüler")
def _model_export():
    from kamug.model_io import load_model, export_model, dims_text, dims_values, EXPORT_FORMATS

    def mm(model):   # fiziksel boy (mm): birimler farklı olsa da aynı kalmalı
        w, d, h, unit = dims_values(model)
        k = {"mm": 1, "cm": 10, "m": 1000}[unit]
        return np.array([w, d, h]) * k
    out = os.path.join(TMP, "model_export")   # medya klasörünü kirletmesin
    os.makedirs(out, exist_ok=True)
    assert dims_text(load_model(M("cube.stl")), "tr") == "1 × 1 × 1 mm"
    assert dims_text(load_model(M("cube.glb")), "en") == "1 × 1 × 1 m"    # glTF birimi metre
    for src in ("cube.stl", "cube.glb", "cube.obj"):
        m = load_model(M(src))
        for _label, ext in EXPORT_FORMATS:
            dst = os.path.join(out, src.replace(".", "_") + ext)
            export_model(m, dst)
            m2 = load_model(dst)
            assert m2.triangles == 12, (src, ext, m2.triangles)
            assert np.allclose(mm(m2), mm(m), rtol=1e-4), (src, ext, dims_text(m2), dims_text(m))
    # hacim / alan / kapalılık: 1 mm küp
    from kamug.model_io import model_stats
    st = model_stats(load_model(M("cube.stl")))
    assert abs(st["volume"] - 1) < 1e-6 and abs(st["area"] - 6) < 1e-6 and st["closed"] is True, st
    st = model_stats(load_model(M("cube.glb")))
    assert abs(st["volume"] - 1e9) < 1 and st["closed"] is True, st   # 1 m³ = 1e9 mm³
    from kamug.model_io import Model, Part
    open_box = Model([Part(load_model(M("cube.stl")).parts[0].pos[:-3])], "STL")   # bir üçgeni eksik
    assert model_stats(open_box)["closed"] is False
    # renk korunuyor (OBJ'deki kırmızı malzeme → GLB)
    m2 = load_model(os.path.join(out, "cube_obj.glb"))
    assert np.allclose(m2.parts[0].color[:3], (0.9, 0.1, 0.1), atol=1e-3), m2.parts[0].color


@check("3MF hızlı okuma: boya öznitelikleri, üçgen renkleri, önekli ad alanı")
def _3mf_variants():
    import zipfile
    from kamug.model_io import load_model
    base = load_model(M("cube.3mf"))
    V = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
    F = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
         (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
    ns = 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"'
    verts = "".join(f'<vertex x="{a}" y="{b}" z="{c}"/>' for a, b, c in V)

    def write(name, tris, pre="", res=""):
        xml = (f'<?xml version="1.0"?><{pre}model {ns.replace("xmlns", "xmlns:m") if pre else ns}><{pre}resources>{res}'
               f'<{pre}object id="1" type="model"><{pre}mesh><{pre}vertices>'
               + verts.replace("<vertex", f"<{pre}vertex") + f"</{pre}vertices><{pre}triangles>" + tris
               + f'</{pre}triangles></{pre}mesh></{pre}object></{pre}resources><{pre}build><{pre}item objectid="1"/>'
               f'</{pre}build></{pre}model>')
        with zipfile.ZipFile(M(name), "w") as z:
            z.writestr("3D/3dmodel.model", xml)
        return load_model(M(name))
    # Bambu: yalnızca bazı üçgenlerde paint_color
    m = write("paint.3mf", "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"' + (' paint_color="4"' if i % 3 == 0 else "")
                                   + "/>" for i, (a, b, c) in enumerate(F)))
    assert m.triangles == 12 and np.allclose(m.parts[0].pos, base.parts[0].pos), "paint_color"
    # üçgen başına renk (p1)
    res = '<basematerials id="5"><base name="r" displaycolor="#FF0000"/><base name="b" displaycolor="#0000FF"/></basematerials>'
    m = write("p1.3mf", "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}" pid="5" p1="{i % 2}"/>'
                                for i, (a, b, c) in enumerate(F)), res=res)
    assert m.triangles == 12 and m.parts[0].col is not None, "p1"
    assert np.allclose(m.parts[0].col[0], (1, 0, 0)) and np.allclose(m.parts[0].col[3], (0, 0, 1)), m.parts[0].col[:6]
    # ad alanı önekli yazım (m:mesh)
    m = write("prefix.3mf", "".join(f'<m:triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in F), pre="m:")
    assert m.triangles == 12 and np.allclose(m.size, 1.0), "önek"
    for f in ("paint.3mf", "p1.3mf", "prefix.3mf"):
        os.remove(M(f))


@check("Dilimlenmiş 3MF (.gcode.3mf): yazıcı yolu 3D olarak açılıyor")
def _sliced_3mf():
    import json
    import zipfile
    from kamug.model_io import load_model
    # 10x10 mm kare, iki katman; ortada bir yay (G3); başlangıç kodu ("Custom") ve gezinme çizilmez
    g = ["M83", "G90", "; FEATURE: Custom", "G1 X0 Y-5 E5", "G1 X50 Y-5 E5",
         "; Z_HEIGHT: 0.2", "; LAYER_HEIGHT: 0.2", "; LINE_WIDTH: 0.4", "; FEATURE: Outer wall"]
    for zl in (0.2, 0.4):
        g += [f"G1 Z{zl}", "G1 X0 Y0 F3000", "G1 X10 Y0 E0.5", "G1 X10 Y10 E0.5",
              "G3 X0 Y10 I-5 J0 E0.8", "G1 X0 Y0 E0.5", "G1 E-0.8", "G1 X30 Y30"]
    with zipfile.ZipFile(M("tabla.gcode.3mf"), "w") as z:
        z.writestr("3D/3dmodel.model", '<?xml version="1.0"?><model xmlns="http://schemas.microsoft.com/'
                   '3dmanufacturing/core/2015/02"><resources/><build/></model>')
        z.writestr("Metadata/plate_1.gcode", "\n".join(g))
        z.writestr("Metadata/project_settings.config", json.dumps({"filament_colour": ["#FF0000"]}))
    m = load_model(M("tabla.gcode.3mf"))
    assert m.triangles > 0 and np.allclose(m.parts[0].color[:3], (1, 0, 0)), m.parts[0].color
    # Y-yukarı: genişlik 10 mm + çizgi kalınlığı (yay üstte 5 mm taşar); yükseklik iki katman
    assert abs(m.size[0] - 10.4) < 0.05 and abs(m.size[1] - 0.4) < 1e-3, m.size
    assert 15.0 < m.size[2] < 15.6, m.size
    os.remove(M("tabla.gcode.3mf"))


@check("3D küçük resim sınırları (dosya sayısı / MB)")
def _model_thumb_limits():
    from kamug.library import MediaItem
    from kamug import layout_prefs as lp
    svc = thumbs.ThumbnailService()
    svc.ensure = lambda it: None
    items = []
    for i in range(30):
        it = MediaItem.__new__(MediaItem)
        it.path, it.kind, it.size, it.mtime = f"C:/x/m{i:02}.stl", "model", 1024 * 1024, 0
        items.append(it)
    items[16].size = 30 * 1024 * 1024
    svc.request(items, items[15])
    skipped = [i for i, it in enumerate(items) if svc._skip_model(it)]
    assert len(skipped) == 11 and 16 in skipped and 15 not in skipped, skipped   # 20 yakın + 1 büyük dosya
    assert 0 in skipped and 29 in skipped, skipped
    lp.prefs.data["model_thumb_count"], lp.prefs.data["model_thumb_mb"] = 0, 0
    svc.request(items, items[15])
    assert not any(svc._skip_model(it) for it in items)
    del lp.prefs.data["model_thumb_count"], lp.prefs.data["model_thumb_mb"]


@check("STEP / IGES (gmsh varsa): açılış, tam hacim, Türkçe yol")
def _step():
    from kamug.model_io import cad_available, load_model, model_stats, dims_text
    if not cad_available():
        print("  (gmsh kurulu değil, STEP testi atlandı)")
        return
    # 10 × 20 × 30 mm kutu + r=5 silindir; ayrı süreçte üretilir (gmsh tek örnekli, uygulamanınkini bozmasın)
    step = os.path.join(MEDIA, "küp şekil.step")
    raw = os.path.join(TMP, "cad.step")
    code = ("import gmsh,sys; gmsh.initialize(interruptible=False); gmsh.option.setNumber('General.Terminal',0);"
            "gmsh.model.occ.addBox(0,0,0,10,20,30); gmsh.model.occ.addCylinder(50,0,0,0,0,10,5);"
            "gmsh.model.occ.synchronize(); gmsh.write(sys.argv[1]); gmsh.finalize()")
    subprocess.run([sys.executable, "-c", code, raw], check=True, timeout=60,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    shutil.copy(raw, step)
    m = load_model(step)
    assert m.fmt == "STEP" and m.triangles > 12, (m.fmt, m.triangles)
    st = model_stats(m)
    exp = 10 * 20 * 30 + np.pi * 25 * 10
    assert abs(st["volume"] - exp) < 1e-3 * exp and st["closed"] is True, st
    assert dims_text(m, "tr").endswith("mm"), dims_text(m, "tr")
    m2 = load_model(step)   # önbellekten: aynı sonuç, dönüşüm iki kez uygulanmamalı
    assert np.allclose(m2.size, m.size), (m2.size, m.size)


@check("görsel dönüştürme (png/jpg/webp/bmp/tiff/ico)")
def _convert():
    src = image_io.open_pil(M("white_bg.jpg"))
    for ext in ("png", "jpg", "webp", "bmp", "tiff", "ico"):
        out = os.path.join(TMP, "conv." + ext)
        image_io.save_pil(src, out)
        assert os.path.getsize(out) > 0, ext
        Image.open(out).load()
    ico = Image.open(os.path.join(TMP, "conv.ico"))
    assert ico.size[0] == ico.size[1], ico.size          # kare simge


@check("arka plan kaldırma (beyaz zemin, iç delik korunur)")
def _bgremove():
    src = image_io.open_pil(M("white_bg.jpg"))
    out = remove_background(src, None, 20, True, 6)
    a = np.asarray(out.getchannel("A"))
    assert a[5, 5] == 0 and a[-5, -5] == 0, "köşeler saydam değil"
    assert a[150, 400] == 255, "nesne silinmiş"
    assert a[250, 400] == 255, "nesnenin içindeki beyaz delik silinmiş (yalnızca kenar modu)"
    out2 = remove_background(src, (255, 255, 255), 20, False, 6)
    assert np.asarray(out2.getchannel("A"))[250, 400] == 0
    st = dict(DEFAULT_STATE, bg={"color": None, "tol": 20, "edge": True, "feather": 6})
    r = render(src, st, final=True)
    assert r.mode == "RGBA"
    image_io.save_pil(r, os.path.join(TMP, "nobg.ico"))
    ico = Image.open(os.path.join(TMP, "nobg.ico")).convert("RGBA")
    assert ico.getpixel((0, 0))[3] == 0, "ICO saydam değil"


@check("yapay zekâ arka plan kaldırma (BiRefNet maskesi önbellekten, model indirmeden)")
def _birefnet():
    from kamug import birefnet
    src = image_io.open_pil(M("white_bg.jpg"))
    st = dict(DEFAULT_STATE, rot=90, bg={"mode": "ai", "src": "x.jpg"})
    key = birefnet.mask_key("x.jpg#0", st)          # "#0": düzenleyicinin temel görsel sırası
    assert render(src, st).mode != "RGBA", "maske yokken önizleme değişmemeli"
    m = Image.new("L", (birefnet.SIZE, birefnet.SIZE), 0)
    m.paste(255, (256, 256, 768, 768))
    birefnet.store(key, m)
    r = render(src, st, final=True)
    a = np.asarray(r.getchannel("A"))
    assert r.mode == "RGBA" and a[2, 2] == 0 and a[a.shape[0] // 2, a.shape[1] // 2] == 255
    assert birefnet.cached(birefnet.mask_key("x.jpg#0", dict(st, rot=0))) is None   # döndürünce yeni maske
    assert birefnet.missing_downloads(), "geçici LOCALAPPDATA'da model olmamalı"


@check("fotoğraf araçları: konum, benzerler, yıldızlar, büyütme / silme modelleri")
def _photo_tools():
    from kamug import photo_tools, upscale, inpaint, image_text, formats
    src = image_io.open_pil(M("white_bg.jpg")).convert("RGB")
    ex = Image.Exif()
    ex[0x8825] = {1: "S", 2: (39.0, 55.0, 30.0), 3: "W", 4: (32.0, 51.0, 0.0)}
    gp = os.path.join(TMP, "gps.jpg")
    src.save(gp, exif=ex)
    assert photo_tools.gps(gp) == (-39.925, -32.85), photo_tools.gps(gp)
    assert photo_tools.gps(M("white_bg.jpg")) is None
    assert "openstreetmap.org" in photo_tools.map_url(1, 2)
    small = os.path.join(TMP, "gps_small.jpg")
    src.resize((src.width // 2, src.height // 2)).save(small)
    other = os.path.join(TMP, "other.png")
    Image.new("RGB", (300, 200), "black").save(other)
    g = photo_tools.find_similar([gp, small, other])
    assert len(g) == 1 and set(g[0]) == {gp, small}, g
    r = photo_tools.ratings()
    r.set(gp, stars=4, flag="pick")
    assert r.stars(gp) == 4 and r.flag(gp) == "pick"
    r.set(gp, stars=0, flag=None)
    assert r.get(gp) == {}
    assert ".cr2" in formats.IMAGE_EXT and photo_tools.is_raw("a.NEF")
    assert upscale.missing_downloads() and inpaint.missing_downloads(), "geçici LOCALAPPDATA'da model olmamalı"
    lines = image_text.parse('[[["Merhaba",1,2,30,10],["dünya",35,2,30,10]]]', 1.0)
    assert [w[0] for w in lines[0]] == ["Merhaba", "dünya"], lines


@check("ffmpeg: süre, çözünürlük, kare, kapak, etiket, dalga formu")
def _ffmpeg():
    err = thumbs.probe(M("video.mp4"))
    assert 5500 <= thumbs.parse_duration(err) <= 6500
    assert thumbs.parse_resolution(err) == (640, 360)
    assert not thumbs.grab_frame(M("video.mp4"), 2000, 320).isNull()
    assert not thumbs.grab_frame(M("video.mp4"), 4000, 320, accurate=True).isNull()
    assert not thumbs.extract_cover(M("song.mp3")).isNull()
    tg = thumbs.media_tags(M("song.mp3"))
    assert tg["tags"].get("title") == "Deneme Şarkı", tg
    assert tg["info"].get("hz"), tg
    assert not thumbs.waveform(M("tone.flac"), 400, 60).isNull()


@check("klasör tarama ve sıralama")
def _library():
    lib = Library()
    lib.open_path(M("video.mp4"))
    assert lib.current is not None and lib.current.name == "video.mp4"
    assert not any(i.path.endswith(".srt") for i in lib.all_items)
    for s in Library.SORTS:
        lib.set_sort(s)
        assert len(lib.items) == len(lib.all_items), s


@check("filigran çizimi")
def _watermark():
    prefs.data.update(wm_text_on=True, wm_text="gamma", wm_pos="br")
    img = watermark.render(640, 360)
    prefs.data.update(wm_text_on=False)
    arr = img.constBits().asstring(img.sizeInBytes())
    assert any(arr[3::4]), "yazı çizilmedi"


@check("çeviri anahtarları tanımlı")
def _i18n():
    import glob
    import re
    from kamug.i18n import S
    used = set()
    for f in glob.glob(os.path.join(ROOT, "kamug", "*.py")):
        used |= set(re.findall(r'\bt\(\s*"([a-z0-9_]+[a-z0-9])"', open(f, encoding="utf-8").read()))
    missing = sorted(k for k in used - set(S) if not k.endswith("_") and k != "anahtar")
    assert not missing, missing


@check("transkript: canlı satır, altyazıdan, paragraf, SRT; OCR an seçimi; yazıt notu")
def _transcript_core():
    import numpy as np
    from kamug import transcript as tr, screen_text as st, yazit_export as dx
    assert tr.parse_live("[00:01:02.500 --> 00:01:04.000]   Merhaba") == (62500, 64000, "Merhaba")
    assert tr.parse_live("whisper_init: ...") is None
    segs = tr.parse_subtitle_text("1\n00:00:01,000 --> 00:00:02,500\n<i>Selam</i>\n\n"
                                  "2\n00:00:03,000 --> 00:00:04,000\n[MÜZİK]\n\n"
                                  "3\n00:00:09,000 --> 00:00:10,000\nNasılsın?\n")
    assert [x["t"] for x in segs] == ["Selam", "Nasılsın?"], segs
    assert len(tr.paragraphs(segs)) == 2                 # 5 sn duraklama → yeni paragraf
    assert "00:00:01,000 --> 00:00:02,500" in tr.to_srt(segs)
    assert tr.fmt_ts(3725000) == "1:02:05"
    a = np.zeros(st.SW * st.SH, np.int16)
    b = a.copy()
    b[:200] = 255                                        # küçük bir yazı değişimi
    frames = [a, a, a, b, b, b, b]
    assert st.pick_moments(frames) == [0.0, 3.0], st.pick_moments(frames)
    assert st.dedupe([(0, "Başlık", "a"), (1, "Başlık", "b"), (2, "Başlık\nmadde 1", "c"),
                      (5, "Bambaşka slayt", "d")]) == [(0, "Başlık\nmadde 1", "c"), (5, "Bambaşka slayt", "d")]
    note = dx.build_note(r"C:\v\ders.mp4", {"speech": {"segments": segs}}, "k")
    assert note["format"] == "delta-note" and note["version"] == 2
    links = [i["ln"] for i in note["items"] if "ln" in i]
    assert links and links[0] == {"kamug": r"C:\v\ders.mp4", "t": 1.0}, links


@check("profil / kanal: link tanıma, liste satırları, gallery-dl JSON, collage dosyaları")
def _social_core():
    import json
    from kamug import social
    pi = social.profile_info
    assert pi("https://www.youtube.com/@kanal")["tabs"][0][1] == "https://www.youtube.com/@kanal/videos"
    assert pi("https://youtube.com/@kanal/shorts")["tabs"][0][0] == "shorts"
    assert pi("https://www.youtube.com/watch?v=abcdefghijk") is None
    assert pi("https://www.tiktok.com/@biri?lang=tr")["user"] == "@biri"
    assert pi("https://www.tiktok.com/@biri/video/1") is None and pi("https://www.tiktok.com/@biri/photo/1") is None
    ig = pi("https://www.instagram.com/biri/reels/")
    assert ig["tool"] == "gallery" and ig["tabs"][0][0] == "reels", ig
    assert pi("https://www.instagram.com/p/Cabc/") is None and pi("https://www.instagram.com/reel/abc/") is None
    assert pi("https://www.reddit.com/r/pics/")["user"] == "r/pics" and pi("https://www.pinterest.com/pin/1/") is None
    assert social.tiktok_photo("https://www.tiktok.com/@a/photo/7")
    cmd = social.profile_command("https://www.tiktok.com/@a", 31, 60, "firefox")
    assert "-I" in cmd and "31:60" in cmd and "--flat-playlist" in cmd and "--cookies-from-browser" in cmd
    it = social.parse_profile_line("kamug-item " + json.dumps(
        {"id": "abc", "title": "Başlık\nikinci", "url": "https://www.youtube.com/shorts/abc", "duration": 59,
         "view_count": 1234567, "thumbnails": [{"url": "k", "width": 120}, {"url": "o", "width": 480},
                                               {"url": "b", "width": 1280}]}), "youtube")[1]
    assert (it["kind"], it["thumb"], it["title"], it["views"]) == ("short", "o", "Başlık ikinci", 1234567.0), it
    h = social.parse_profile_line('kamug-head {"channel": "Kanal", "channel_follower_count": 15300}')[1]
    assert h["name"] == "Kanal" and social.human_count(h["followers"], "tr") == "15,3 B"
    assert social.human_count(2500000, "en") == "2.5M"
    kw = {"post_shortcode": "P1", "description": "Gönderi", "date": "2025-03-01 10:00:00"}
    data = [[2, kw], [3, "https://c/1.jpg", dict(kw, extension="jpg", display_url="https://c/1t.jpg")],
            [3, "https://c/2.mp4", dict(kw, extension="mp4", video_url="https://c/2.mp4")],
            [3, "https://c/3.jpg", {"post_shortcode": "P2", "extension": "jpg"}],
            [3, "https://c/m.mp3", {"id": "T", "extension": "mp3"}]]
    posts, n = social.parse_gallery_json("uyarı\n" + json.dumps(data), "instagram")
    assert n == 4 and [p["id"] for p in posts] == ["P1", "P2", "T"], posts
    assert posts[0]["kind"] == "video" and posts[0]["files"] == 2 and posts[0]["thumb"] == "https://c/1t.jpg"
    assert posts[0]["url"] == "https://www.instagram.com/p/P1/" and posts[0]["date"] == "20250301"
    photos, music = social.post_media(json.dumps(
        [[3, f"https://t/{i}.jpeg", {"id": "7", "extension": "jpeg"}] for i in range(3)]
        + [[3, "https://t/a.mp3", {"id": "7", "extension": "mp3"}]]))
    assert len(photos) == 3 and music == "https://t/a.mp3"
    # Instagram hikâyeleri (her hikâye ayrı kutu) ve öne çıkanlar (her öne çıkan tek kutu)
    ig = pi("https://www.instagram.com/biri/")
    assert [k for k, _u in ig["tabs"]] == ["posts", "reels", "stories", "highlights"], ig
    assert ig["tabs"][2][1] == "https://www.instagram.com/stories/biri/"
    assert pi("https://www.instagram.com/stories/biri/")["tabs"][0][0] == "stories"
    assert pi("https://www.instagram.com/biri/highlights/")["tabs"][0][0] == "highlights"
    assert pi("https://www.instagram.com/stories/highlights/123/") is None
    assert social.ig_story_link("https://www.instagram.com/stories/highlights/123/")
    assert social.ig_story_link("https://www.instagram.com/stories/biri/3456/")
    assert not social.ig_story_link("https://www.instagram.com/stories/biri/")
    from kamug import ytdl
    assert ytdl.photo_first("https://www.instagram.com/stories/highlights/123/")
    st = {"type": "story", "post_id": "99", "post_shortcode": "S", "username": "biri",
          "post_url": "https://www.instagram.com/stories/biri/", "date": "2025-03-01 10:00:00"}
    hl = {"type": "highlight", "post_id": "7", "post_shortcode": "H", "highlight_title": "Tatil",
          "post_url": "https://www.instagram.com/stories/highlights/7/"}
    data = [[3, "https://c/s1.jpg", dict(st, media_id="11", extension="jpg")],
            [3, "https://c/s2.mp4", dict(st, media_id="12", extension="mp4", display_url="https://c/s2.jpg",
                                         video_url="https://c/s2.mp4")],
            [3, "https://c/h1.jpg", dict(hl, media_id="21", extension="jpg")],
            [3, "https://c/h2.mp4", dict(hl, media_id="22", extension="mp4", display_url="https://c/h2.jpg")]]
    posts, n = social.parse_gallery_json(json.dumps(data), "instagram")
    assert [p["id"] for p in posts] == ["story_11", "story_12", "H"], posts
    assert posts[0]["url"] == "https://www.instagram.com/stories/biri/11/" and posts[0]["title"] == ""
    assert posts[0]["time"] and posts[1]["kind"] == "video" and posts[1]["thumb"] == "https://c/s2.jpg"
    assert posts[2]["title"] == "Tatil" and posts[2]["files"] == 2 and posts[2]["kind"] == "video"
    assert posts[2]["url"] == "https://www.instagram.com/stories/highlights/7/"
    slides, music = social.post_slides(json.dumps(data[2:]))
    assert slides == [{"img": "https://c/h1.jpg", "video": None},
                      {"img": "https://c/h2.jpg", "video": "https://c/h2.mp4"}] and music is None, slides
    # öne çıkanın içi: her hikâye ayrı kutu, link öne çıkanın kendisi, indirme media_id ile süzülür
    sub, _n = social.parse_gallery_json(json.dumps(data[2:]), "instagram", split=True)
    assert [p["id"] for p in sub] == ["story_21", "story_22"] and sub[1]["kind"] == "video", sub
    assert sub[0]["url"] == "https://www.instagram.com/stories/highlights/7/" and sub[0]["media_id"] == "21"
    fg = ytdl.gallery_command(sub[0]["url"], TMP, "", "photos", ids=["21"])
    fe = fg[fg.index("--filter") + 1]
    assert eval(fe, {}, {"extension": "jpg", "media_id": 21}) and not eval(fe, {}, {"extension": "jpg",
                                                                                   "media_id": "22"}), fe
    # Pinterest panoları (albüm kutusu) ve X / Twitter medyası
    pb = pi("https://www.pinterest.com/biri/")
    assert [k for k, _u in pb["tabs"]] == ["boards", "pins"], pb
    assert [k for k, _u in pi("https://tr.pinterest.com/biri/pano/")["tabs"]] == ["pins", "boards"]
    assert pi("https://www.pinterest.com/biri/pins/")["tabs"][0][0] == "pins"
    bj = [[6, "https://www.pinterest.com/biri/pano/", {"type": "board", "id": "5", "name": "Pano", "pin_count": 12,
                                                        "image_cover_hd_url": "https://i/c.jpg",
                                                        "created_at": "Fri, 28 Aug 2026 18:02:14 +0000"}],
          [6, "https://x/alt", {"type": "user"}]]
    bp, bn = social.parse_gallery_json(json.dumps(bj), "pinterest")
    assert bn == 0 and len(bp) == 1 and bp[0]["kind"] == "album" and bp[0]["files"] == 12, bp
    assert bp[0]["date"] == "20260828" and bp[0]["thumb"] == "https://i/c.jpg" and bp[0]["title"] == "Pano"
    xi = pi("https://x.com/biri")
    assert xi["site"] == "twitter" and xi["tabs"][0][1] == "https://x.com/biri/media", xi
    assert pi("https://twitter.com/biri/media")["user"] == "@biri"
    assert pi("https://x.com/biri/status/1") is None and pi("https://netflix.com/biri") is None
    assert pi("https://x.com/home") is None and social.profile_url("twitter", "@biri") == "https://x.com/biri"
    tw = {"tweet_id": 77, "content": "Tweet", "author": {"name": "biri"}, "date": "2025-01-02 03:04:05"}
    xp, xn = social.parse_gallery_json(json.dumps(
        [[3, "https://pbs.twimg.com/media/A?format=jpg&name=orig", dict(tw, num=1, extension="jpg")],
         [3, "https://video.twimg.com/v.mp4", dict(tw, num=2, extension="mp4")]]), "twitter")
    assert xn == 2 and len(xp) == 1 and xp[0]["url"] == "https://x.com/biri/status/77", xp
    assert xp[0]["kind"] == "video" and xp[0]["thumb"].endswith("name=small") and xp[0]["title"] == "Tweet"
    sg = ytdl.gallery_command("https://www.instagram.com/stories/biri/11/", TMP)
    assert "{media_id|id}" in sg[sg.index("-f") + 1]
    hg = ytdl.gallery_command("https://www.instagram.com/stories/highlights/7/", TMP)
    assert "{media_id" not in hg[hg.index("-f") + 1]
    g = ytdl.gallery_command("https://www.tiktok.com/@a/photo/7", TMP, "", "music")
    assert "--filter" in g and "extension in" in g[g.index("--filter") + 1]
    assert "--filter" not in ytdl.gallery_command("https://x/1", TMP)
    # Pinterest kullanıcısı panolar yerine pinler; TikTok süresiz öğe = fotoğraf gönderisi; gallery-dl hataları
    assert pi("https://www.pinterest.com/biri/")["tabs"][1][1].endswith("/biri/pins/")
    tk = social.parse_profile_line("kamug-item " + json.dumps(
        {"id": "9", "title": "x", "url": "https://www.tiktok.com/@a/video/9"}), "tiktok")[1]
    assert tk["kind"] == "photo", tk
    assert social.gallery_errors(json.dumps([[-1, {"error": "NotFoundError", "message": "Yok"}]])) == ["Yok"]
    # Linkten aç: klavyeyle yazılan kullanıcı adı → profil linki
    pu = social.profile_url
    assert pu("tiktok", "@biri") == "https://www.tiktok.com/@biri" and pu("youtube", "kanal").endswith("/@kanal")
    assert pu("reddit", "u/ad") == "https://www.reddit.com/user/ad/" and pu("reddit", "pics").endswith("/r/pics/")
    assert pu("instagram", "a b") is None and pu("instagram", "") is None
    assert pi(pu("instagram", "@biri"))["user"] == "@biri"
    from kamug import updater
    assert updater.is_newer("v3.10", "3.9") and not updater.is_newer("3.4", "3.4.0") and not updater.is_newer("x", "1")
    r = updater.parse_release({"tag_name": "v4.0.1", "body": "**Full Changelog**: https://x", "assets": [
        {"name": "kamug-setup-4.0.1.exe", "size": 9, "digest": "sha256:AB", "browser_download_url": "u"}]})
    assert r["version"] == "4.0.1" and r["notes"] == "" and r["setup"]["sha256"] == "ab" and r["portable"] is None
    assert updater.parse_release({"tag_name": "v5", "draft": True}) is None
    a = updater.install_args(os.path.join(TMP, "kamug-setup.exe"))
    assert "/SILENT" in a and "/kamugrelaunch=1" in a and ("/CURRENTUSER" in a or "/ALLUSERS" in a)


@check("Windows'un kendi türleri: .msp kaydedilmez, medya olmayan dosya asıl programına gider, uyarı listesi")
def _system_types():
    import winreg
    from kamug import formats, shell
    d = tempfile.mkdtemp(dir=TMP)

    def f(name, data):
        p = os.path.join(d, name)
        with open(p, "wb") as fh:
            fh.write(data)
        return p
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600
    assert formats.foreign_file(f("yama.msp", ole))                       # Windows Installer yaması
    assert not formats.foreign_file(f("resim.msp", b"DanM" + b"\0" * 60))  # gerçek Paint resmi
    assert formats.foreign_file(f("kod.ts", b"import x from './y';\nexport const a = 1;\n"))
    assert not formats.foreign_file(f("video.ts", bytes([0x47, 0x40, 0, 0x10]) + bytes(range(256)) * 3))
    assert formats.foreign_file(f("nesne.obj", b"\x64\x86\x03\x00" + b"\0" * 200))
    assert not formats.foreign_file(f("model.obj", b"# kamug\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n"))
    assert formats.foreign_file(f("sahte.mp4", b"MZ\x90\0" + b"\0" * 100))
    assert not formats.foreign_file(f("gercek.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 50))
    assert not formats.foreign_file(os.path.join(d, "yok.png")) and not formats.foreign_file(f("a.txt", ole))
    assert shell._system_progid(".msp") in (None, "Msi.Patch")            # yalnızca okur
    # kurulumun dosya türü listesinde .msp yok
    sys.path.insert(0, os.path.join(ROOT, "packaging"))
    import make_meta
    assert ".msp" not in make_meta.ordered(formats.IMAGE_EXT) and ".png" in make_meta.ordered(formats.IMAGE_EXT)
    # kayıt defteri: gerçek ayarlara dokunmadan, test anahtarları ve uydurma bir uzantıyla
    base = r"Software\kamug_smoke_test"
    old = (shell._FILE_EXTS, shell._ASSOC_POLICY)
    shell._FILE_EXTS, shell._ASSOC_POLICY = base + r"\FileExts", base + r"\Assoc"
    ext = ".kamugsmoketest"
    H = winreg.HKEY_CURRENT_USER
    try:
        with winreg.CreateKey(H, rf"Software\Classes\{ext}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "gamma.image")
        with winreg.CreateKey(H, rf"Software\Classes\{ext}\OpenWithProgids") as k:
            winreg.SetValueEx(k, "gamma.image", 0, winreg.REG_SZ, "")
            winreg.SetValueEx(k, "baska.uygulama", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(H, rf"{shell._FILE_EXTS}\{ext}\UserChoice") as k:
            winreg.SetValueEx(k, "ProgId", 0, winreg.REG_SZ, "gamma.image")
        with winreg.CreateKey(H, rf"{shell._FILE_EXTS}\{ext}\UserChoiceLatest\ProgId") as k:
            winreg.SetValueEx(k, "ProgId", 0, winreg.REG_SZ, "gamma.image")
        assert shell.release_system_types([ext])
        with winreg.OpenKey(H, rf"Software\Classes\{ext}\OpenWithProgids") as k:
            names = [winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])]
        assert names == ["baska.uygulama"], names                          # başkasınınkine dokunulmaz
        for sub in (rf"Software\Classes\{ext}", ):
            with winreg.OpenKey(H, sub) as k:
                try:
                    winreg.QueryValueEx(k, "")
                    raise AssertionError("varsayılan değer silinmedi")
                except FileNotFoundError:
                    pass
        for sub in ("UserChoice", "UserChoiceLatest"):
            try:
                winreg.OpenKey(H, rf"{shell._FILE_EXTS}\{ext}\{sub}").Close()
                raise AssertionError(sub + " silinmedi")
            except FileNotFoundError:
                pass
        assert not shell.release_system_types([ext])                       # ikinci kez: değişiklik yok
        # başka uygulamaya bağlı seçim korunur
        with winreg.CreateKey(H, rf"{shell._FILE_EXTS}\{ext}\UserChoice") as k:
            winreg.SetValueEx(k, "ProgId", 0, winreg.REG_SZ, "pngfile")
        assert not shell.release_system_types([ext])
        # güvenlik uyarısı listesi: başkalarının türleri korunur, kapatınca yalnızca bizimkiler çıkar
        with winreg.CreateKey(H, shell._ASSOC_POLICY) as k:
            winreg.SetValueEx(k, "LowRiskFileTypes", 0, winreg.REG_SZ, ".pdf;.zip")
        assert not shell.media_trusted()
        shell.set_media_trusted(True)
        cur = shell._read_low_risk()
        assert shell.media_trusted() and ".pdf" in cur and ".png" in cur and ".svg" not in cur and ".msp" not in cur
        shell.set_media_trusted(False)
        assert shell._read_low_risk() == [".pdf", ".zip"] and not shell.media_trusted()
    finally:
        shell._FILE_EXTS, shell._ASSOC_POLICY = old
        shell._delete_tree(H, base)
        shell._delete_tree(H, rf"Software\Classes\{ext}")


@check("indirmeden izle: yt-dlp çıktısı, VLC seçenekleri, akış öğesi, yeni düğmenin yeri")
def _stream_core():
    import json
    from kamug import ytdl, layout_prefs as lp
    from kamug.library import StreamItem, Library
    d = {"webpage_url": "https://youtu.be/x", "title": "Başlık: a/b?", "duration": 12.5, "thumbnail": "https://i/x.jpg",
         "requested_formats": [
             {"url": "https://v", "vcodec": "avc1", "acodec": "none", "width": 1920, "height": 1080,
              "http_headers": {"User-Agent": "UA"}},
             {"url": "https://a", "vcodec": "none", "acodec": "mp4a.40.2"}]}
    info = ytdl.parse_stream("[youtube] uyarı\n" + json.dumps(d))
    assert info["url"] == "https://v" and info["audio"] == "https://a" and info["video"], info
    assert info["duration_ms"] == 12500 and info["page"] == "https://youtu.be/x"
    assert ytdl.vlc_options(info) == [":http-user-agent=UA", ":input-slave=https://a"], ytdl.vlc_options(info)
    a = ytdl.parse_stream(json.dumps({"url": "https://only-audio", "vcodec": "none", "acodec": "opus", "title": "s"}))
    assert a["url"] == "https://only-audio" and not a["video"] and a["audio"] is None, a
    assert ytdl.parse_stream("ERROR: yok") is None
    cmd = ytdl.stream_command("https://youtu.be/x", "720")
    assert "-j" in cmd and cmd[-1] == "https://youtu.be/x" and "[height<=720]" in cmd[cmd.index("-f") + 1]
    it = StreamItem(info, ytdl.vlc_options(info))
    assert it.is_stream and it.is_video and it.is_playable and it.path == "https://youtu.be/x"
    lib = Library()
    assert lib.open_stream(it) is it and lib.all_items == [] and lib.neighbor(1) is None
    # Kaydedilmiş eski düzende olmayan "download" düğmesi sona değil "subtitle"ın yanına girer
    from kamug.config import prefs
    old = prefs.get("info_layout")
    prefs.data["info_layout"] = [["series", 1], ["subtitle", 0], ["more", 1]]
    try:
        keys = [k for k, _ in lp.layout("infobar")]
        assert keys.index("download") == keys.index("subtitle") + 1, keys
    finally:
        prefs.data["info_layout"] = old


@check("bulut depolama: link tanıma, güvenli dosya adı, Mega şifresi, site yanıtları")
def _cloud_parse():
    import base64
    import json
    from kamug import cloud
    for url, site in {
        "https://drive.google.com/drive/folders/1dQ4sx0-__Nvg65?usp=sharing": "gdrive",
        "https://drive.google.com/file/d/0ByeS4oOUV/view": "gdrive",
        "https://docs.google.com/document/d/1abc/edit": "gdrive",
        "https://mega.nz/folder/abcd1234#key_key": "mega", "https://mega.nz/#F!abcd!key": "mega",
        "https://www.dropbox.com/scl/fo/a/b?rlkey=c&dl=0": "dropbox", "https://1drv.ms/f/s!Abc": "onedrive",
        "https://www.mediafire.com/folder/abc/ad": "mediafire", "https://gofile.io/d/AbCd": "gofile",
        "https://cloud.mail.ru/public/AbCd/EfGh": "mailru", "https://disk.yandex.com.tr/d/abc": "yandex",
        "https://u.pcloud.link/publink/show?code=XZabc": "pcloud", "https://pixeldrain.com/l/abc": "pixeldrain",
        "https://www.youtube.com/watch?v=aaaaaaaaaaa": None, "https://ornek.com/?u=https://mega.nz/file/a#b": None,
        "https://www.instagram.com/biri/": None, "https://mega.nz/": None}.items():
        assert cloud.site_of(url) == site, (url, cloud.site_of(url))
    assert cloud.file_name("../../a:b?.txt") == ".._.._a_b_.txt" and cloud.file_name("..") == "dosya"
    assert cloud.file_name("CON.txt") == "_CON.txt" and cloud.file_name("x" * 300 + ".mp4").endswith("x.mp4")
    # AES-CTR: NIST SP 800-38A F.5.1; ortadan başlayan parça da aynı sonucu vermeli
    key, iv = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"), bytes.fromhex("f0f1f2f3f4f5f6f7")
    aes = cloud.Aes(key)
    assert aes.encrypt(bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")).hex() == "3ad77bb40d7a3660a89ecaf32466ef97"
    data = bytes(range(256)) * 4
    enc = aes.ctr(iv, data, 0)
    assert enc != data and aes.ctr(iv, enc, 0) == data and aes.ctr(iv, enc[37:500], 37) == data[37:500]
    try:
        cloud.open_link("https://mega.nz/folder/abcd1234")
        raise AssertionError("anahtarsız Mega linki kabul edildi")
    except cloud.CloudError as e:
        assert e.code == "key"
    page = ('<div class="flip-entries"><div class="flip-entry" id="entry-1a"><a href="https://drive.google.com/drive/'
            'folders/1a"><div class="flip-entry-title">Klasör &amp; 1</div></a></div><div class="flip-entry" id="entry-2">'
            '<a href="https://docs.google.com/document/d/2b/edit"><div class="flip-entry-title">Not</div></a></div></div>')
    a, b = cloud.GDrive.parse(page)
    assert (a["name"], a["dir"], a["id"]) == ("Klasör & 1", True, "1a") and (b["name"], b["dir"]) == ("Not.docx", False)
    f = cloud.MediaFire.parse_files([{"quickkey": "k", "filename": "a.mp4", "size": "12", "created": "2024-01-02 03:04:05",
                                      "links": {"normal_download": "https://m/f"}}])[0]
    assert (f["size"], f["date"], f["page"]) == (12, "2024-01-02", "https://m/f")
    link = "https://download1.mediafire.com/x/a.mp4"
    assert cloud.MediaFire.parse_page(f'<a data-scrambled-url="{base64.b64encode(link.encode()).decode()}">') == link
    assert cloud.MediaFire.parse_page(f'<a class="x" href="{link}">') == link
    title, items = cloud.Gofile.parse(json.dumps([
        [2, {"name": "Kök"}], [3, "https://s/a", {"id": "1", "name": "a.zip", "size": 5}],
        [6, "https://gofile.io/d/2", {"id": "2", "name": "alt"}]]))
    assert title == "Kök" and [(i["name"], i["dir"]) for i in items] == [("a.zip", False), ("alt", True)]
    try:
        cloud.Gofile.parse('[[-1, {"error": "AuthorizationError", "message": "Password required"}]]')
        raise AssertionError
    except cloud.CloudError as e:
        assert e.code == "password"
    p = cloud.PCloud("https://e.pcloud.link/publink/show?code=XZa")
    p.meta = {"isfolder": True, "name": "Kök", "contents": [
        {"isfolder": True, "folderid": 7, "name": "alt", "contents": [
            {"fileid": 9, "name": "b.jpg", "size": 3, "modified": "Wed, 02 Oct 2024 14:29:11 +0000"}]}]}
    top = p.list()[1][0]
    assert p.api.startswith("https://eapi") and p.list(top)[0] == "alt" and p.list(top)[1][0]["date"] == "2024-10-02"


@check("bulut depolama: indirme (kopunca sürer), klasör gezme, iptal, aynı dosya yeniden inmez")
def _cloud_download():
    import threading as th
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from kamug import cloud
    body, hits = os.urandom(900_000), []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def do_GET(self):
            rng = self.headers.get("Range")
            hits.append(rng)
            if self.path == "/page":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html>")
                return
            start = int(rng[6:-1]) if rng else 0
            self.send_response(206 if rng else 200)
            self.send_header("Content-Length", str(len(body) - start))
            self.end_headers()
            self.wfile.write(body[start:start + 500_000] if not rng else body[start:])   # ilk istek yarıda kopar

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    th.Thread(target=srv.serve_forever, daemon=True).start()

    class Fake(cloud.Site):
        def list(self, folder=None):
            return "Kök", [cloud._item("a", "../a.bin", size=len(body))]

        def direct(self, item):
            return f"http://127.0.0.1:{srv.server_port}/{item['id']}", {}
    try:
        s, out = Fake("x"), os.path.join(TMP, "bulut")
        it, sub = next(iter(cloud.walk(s, cloud._item("d", "Alt", True))))
        path = cloud.download(s, it, os.path.join(out, sub))
        assert os.path.dirname(path) == os.path.join(out, "Alt") and open(path, "rb").read() == body, path
        assert len(hits) == 2 and hits[1], hits
        assert "ZoneId=3" in open(path + ":Zone.Identifier").read()
        assert cloud.download(s, it, os.path.join(out, sub)) == path and len(hits) == 2      # zaten var
        for bad, err in ((dict(id_="page", name="b.bin"), cloud.CloudError), (dict(id_="c", name="c.bin"), cloud.Cancelled)):
            try:
                cloud.download(s, cloud._item(**bad), out, cancelled=lambda: err is cloud.Cancelled)
                raise AssertionError(bad)
            except err:
                pass
        assert os.listdir(out) == ["Alt"], os.listdir(out)            # yarım dosya kalmaz
    finally:
        srv.shutdown()


@check("Instagram listesi: sayfa imleci, kullanıcı numaralı link, akış komutu")
def _ig_stream():
    from kamug import social
    assert social.stream_cursor("[instagram][debug] Cursor: 123_45") == "123_45"
    assert social.stream_cursor("[instagram][debug] Sleeping 2.00 seconds (request)") is None
    u = "https://www.instagram.com/biri/reels/"
    assert social.ig_page_url(u, "42") == "https://www.instagram.com/id:42/reels/" and social.ig_page_url(u, "") == u
    c = social.gallery_stream_command(u, 0, 0, "firefox", "123_45")
    assert "cursor=123_45" in c and "--range" not in c and c[-1] == u, c
    assert "1-60" in social.gallery_stream_command(u, 1, 60) and "--sleep-request" not in \
        social.gallery_stream_command(u, 1, 60)
    posts, n = social.parse_gallery_json([[3, "https://x/a.jpg", {"post_shortcode": "A", "extension": "jpg"}]], "instagram")
    assert n == 1 and posts[0]["url"] == "https://www.instagram.com/p/A/", posts


@check("kamug-export: altyazı seçimi, json3, zaman damgaları, meta, kare benzerliği")
def _export_core():
    import json
    import numpy as np
    from kamug import export as ex
    info = {"language": "tr", "subtitles": {"en": [{}], "tr-TR": [{}], "live_chat": [{}]},
            "automatic_captions": {"tr-orig": [{}], "de": [{}]}}
    assert ex.pick_subtitle(info) == ("subtitles", "tr-TR")
    assert ex.pick_subtitle(dict(info, subtitles={"en": [{}]})) == ("auto_captions", "tr-orig")   # çeviri değil
    assert ex.pick_subtitle(dict(info, subtitles={}), allow_auto=False) is None
    assert ex.pick_subtitle({"subtitles": {"de": [{}], "en": [{}]}}) == ("subtitles", "en")      # dil bilinmiyor
    j3 = json.dumps({"events": [{"tStartMs": 0, "dDurationMs": 5000, "segs": [{"utf8": "merhaba "}, {"utf8": "dünya"}]},
                                {"tStartMs": 2000, "aAppend": 1, "segs": [{"utf8": "\n"}]},
                                {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "[Müzik]"}]},
                                {"tStartMs": 4000, "dDurationMs": 1500, "segs": [{"utf8": "ikinci"}]}]})
    segs = ex.parse_json3(j3)
    assert segs == [{"s": 0, "e": 4000, "t": "merhaba dünya"}, {"s": 4000, "e": 5500, "t": "ikinci"}], segs
    assert ex.transcript_text(segs[:1]) == "[00:00:00.000 --> 00:00:04.000] merhaba dünya\n"
    assert ex.ts_full(3723456) == "01:02:03.456"
    assert ex.frame_stamp(12.7) == "00m12s" and ex.frame_stamp(3725) == "01h02m05s"
    m = ex.build_meta({"title": "a", "uploader": "k", "upload_date": "20240501", "duration": 75})
    assert m["channel"] == "k" and m["upload_date"] == "2024-05-01" and m["duration_text"] == "1:15", m
    a = np.full((36, 64), 100, np.int16)
    b = a.copy()
    b[:12, :20] = 230                                   # yeni madde / başka slayt
    assert ex._same_frame(a, a + 2) and not ex._same_frame(a, b)


@check("gelişmiş okuma: çıktı temizliği, formül gösterimi, sayfa gruplama, metin dışa aktarma")
def _vlm_core():
    import numpy as np
    from kamug import vlm_ocr, screen_text as st, transcript as tr
    raw = "```markdown\n**Soru**\nz = \\frac{x-\\mu}{\\sigma} \\\\\nTekrar\nTekrar\nTekrar\n```"
    c = vlm_ocr.clean(raw)
    assert c == "**Soru**\n$z = \\frac{x-\\mu}{\\sigma}$\nTekrar", repr(c)
    assert vlm_ocr.to_display(c) == "Soru\nz = (x-μ)/σ\nTekrar", vlm_ocr.to_display(c)
    assert vlm_ocr.to_display("$x^2 \\leq \\sqrt{16}$, $e^{-x}$") == "x² ≤ √(16), e^(-x)"
    assert "-ngl" not in vlm_ocr.command("a.jpg")          # 4 GB kartta çöküyordu
    a = np.zeros(st.SW * st.SH, np.int16)
    b, c2, d = a.copy(), a.copy(), a.copy()
    b[:300] = 255                                        # sayfa yazılmaya başladı
    c2[:600] = 255                                       # aynı sayfaya eklendi
    d[5000:5600] = 255                                   # yeni sayfa
    frames = [a, b, c2, d]
    assert st.group_pages(frames, [1.0, 2.0, 3.0]) == [(1.0, 2.0), (3.0, 3.0)], st.group_pages(frames, [1.0, 2.0, 3.0])
    txt = tr.frames_txt([{"s": 1000, "t": "$a$"}, {"s": 61000, "t": ""}])
    assert txt == "[0:01]\n$a$\n", repr(txt)


@check("konuşmacı ayırma: iki farklı ses ayrılır, tek ses bölünmez")
def _speakers():
    import wave
    import numpy as np
    from kamug import speakers
    rng = np.random.default_rng(3)
    t = np.arange(int(2.5 * 16000)) / 16000

    def voice(f0, bright, k):
        f = f0 * (1 + 0.03 * np.sin(2 * np.pi * (0.7 + k * 0.13) * t))
        ph = 2 * np.pi * np.cumsum(f) / 16000
        x = sum((bright ** h) * np.sin(h * ph) for h in range(1, 25))
        env = 0.6 + 0.4 * np.abs(np.sin(2 * np.pi * (2.5 + k * 0.3) * t))
        return x * env / 8 + rng.normal(0, 0.01, len(t))
    parts, segs, pos = [], [], 0
    for i in range(6):
        a = voice(110 + 4 * i, 0.55, i) if i % 2 == 0 else voice(230 + 5 * i, 0.85, i)
        parts += [a, np.zeros(8000)]
        segs.append({"s": int(pos / 16), "e": int((pos + len(a)) / 16), "t": str(i)})
        pos += len(a) + 8000
    path = os.path.join(TMP, "spk.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(np.concatenate(parts), -1, 1) * 30000).astype(np.int16).tobytes())
    assert speakers.diarize(path, segs) == 2 and [x["spk"] for x in segs] == [1, 2, 1, 2, 1, 2], segs
    one = [dict(x) for i, x in enumerate(segs) if i % 2 == 0]
    assert speakers.diarize(path, one) == 1, [x["spk"] for x in one]


SERIES = os.path.join(MEDIA, "dizi")
_OP = ("aevalsrc='0.25*sin(2*PI*(300+100*floor(mod(t*2,8)))*t)+0.12*sin(2*PI*(800+60*floor(mod(t*3,5)))*t)"
       "+0.08*sin(2*PI*(1500+200*floor(mod(t*1.5,6)))*t)':s=22050:d=40")
SERIES_COLD = [0, 17.5, 33.2]


def _make_episode(path, cold, seed):
    """Soğuk açılış (gürültü) + aynı 40 sn opening + bölüm (farklı gürültü)."""
    parts = ([f"anoisesrc=d={cold}:c=pink:seed={seed}:a=0.3:r=22050"] if cold else []) + \
        [_OP, f"anoisesrc=d={100 - cold}:c=brown:seed={seed + 5}:a=0.4:r=22050"]
    args = []
    for p in parts:
        args += ["-f", "lavfi", "-i", p]
    n = len(parts)
    fc = "".join(f"[{k}:a]aformat=channel_layouts=mono[a{k}];" for k in range(n))
    fc += "".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[out]"
    ff(*args, "-f", "lavfi", "-i", "color=c=0x203040:s=160x90:d=140:r=5", "-filter_complex", fc,
       "-map", "[out]", "-map", f"{n}:v", "-c:a", "aac", "-b:a", "64k", "-c:v", "libx264", "-preset", "ultrafast",
       "-shortest", path)


@check("dizi: ad çözümleme, sezon/bölüm, altyazı eşleme, ad önerisi")
def _series_parse():
    from kamug import series as ser
    cases = {
        "Attack on Titan S03e13 1080p WEB x264-GRP.mkv": ("episode", "Attack on Titan", 3, 13),
        "attack.on.titan.3x14.720p.mkv": ("episode", "attack on titan", 3, 14),
        "[SubsPlease] Frieren - 07 (1080p) [ABCD1234].mkv": ("episode", "Frieren", 1, 7),
        "Breaking Bad 2. Sezon 5. Bölüm.mp4": ("episode", "Breaking Bad", 2, 5),
        "The Office S02E01E02.avi": ("episode", "The Office", 2, 1),
        "Inception.2010.1080p.BluRay.x264.mkv": ("movie", "Inception", None, None),
    }
    for name, (kind, title, s, e) in cases.items():
        p = ser.parse(name)
        assert p is not None and p.kind == kind, (name, p and p.kind)
        assert p.title.lower() == title.lower(), (name, p.title)
        if kind == "episode":
            assert (p.season, p.episode) == (s, e), (name, p.season, p.episode)
    assert ser.parse("The Office S02E01E02.avi").episode2 == 2
    assert ser.parse("Inception.2010.1080p.BluRay.x264.mkv").year == 2010
    os.makedirs(SERIES, exist_ok=True)
    for i, c in enumerate(SERIES_COLD):
        _make_episode(os.path.join(SERIES, f"test.show.s01e{i + 1:02d}.720p.WEB.x264.mp4"), c, i * 7 + 1)
    for i in range(3):   # altyazı adları videoyla aynı değil, numaradan eşlenmeli
        with open(os.path.join(SERIES, f"TestShow_1x{i + 1:02d}.tr.srt"), "w", encoding="utf-8") as f:
            f.write(f"1\n00:00:01,000 --> 00:00:04,000\nBölüm {i + 1} şğüıöç\n")
    vids = sorted(os.path.join(SERIES, n) for n in os.listdir(SERIES) if n.endswith(".mp4"))
    s = ser.series_for(vids[1], vids)
    assert s is not None and len(s.episodes) == 3, s
    subs = ser.match_subtitles(s, ser.list_subtitles(SERIES))
    assert len(subs) == 3 and all(f"1x{i + 1:02d}" in os.path.basename(subs[v]) for i, v in enumerate(vids)), subs
    plan = ser.rename_plan(s, "Test Show", "dash")
    assert [os.path.basename(n) for _, n in plan][0] == "Test Show - S01E01.mp4", plan
    assert ser.needs_cleanup(s, "dash")


@check("dizi: intro bulma (farklı soğuk açılış süreleri) ve altyazı gömme")
def _series_intro():
    from kamug import intro, series as ser
    vids = sorted(os.path.join(SERIES, n) for n in os.listdir(SERIES) if n.endswith(".mp4"))
    ref, res = intro.detect(vids[:2])
    assert ref, "referans yok"
    _, res2 = intro.detect(vids[2:], ref=ref)
    res.update(res2)
    for v, c in zip(vids, SERIES_COLD):
        r = res.get(v)
        assert r, (os.path.basename(v), "intro bulunamadı")
        assert abs(r[0] / 1000 - c) < 1.5 and abs(r[1] / 1000 - (c + 40)) < 1.5, (os.path.basename(v), c, r)
    # Farklı ses: intro olmamalı
    ff("-f", "lavfi", "-i", "anoisesrc=d=60:c=white:seed=99:a=0.3", "-c:a", "aac", M("noise.m4a"))
    _, neg = intro.detect([M("noise.m4a")], ref=ref)
    assert not neg.get(M("noise.m4a")), neg
    # Gömme: yeniden kodlamadan mkv, altyazı izi var ve varsayılan
    out = os.path.join(TMP, "embed.mkv")
    sub = os.path.join(SERIES, "TestShow_1x01.tr.srt")
    r = subprocess.run(ser.embed_command(thumbs.FFMPEG, vids[0], sub, out), capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert r.returncode == 0 and os.path.getsize(out) > 0, r.stderr[-300:]
    probe = subprocess.run([thumbs.FFMPEG, "-hide_banner", "-i", out], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stderr
    assert "Subtitle" in probe and "(tur)" in probe and "(default)" in probe.split("Subtitle")[0][-200:] + \
        probe.split("Subtitle")[1][:200], probe[-800:]


# ------------------------------------------------------------------ arayüz
def gui_tests(done):
    from kamug.theme import theme
    theme.apply()
    from kamug.window import MainWindow
    from kamug import dialogs
    w = MainWindow([M("video.mp4")])
    hidden = "--show" not in sys.argv
    if hidden:       # varsayılan: pencere ekran dışında, odak çalmadan (kullanıcıyı rahatsız etmesin)
        from PyQt6.QtCore import Qt as _Qt
        w.setAttribute(_Qt.WidgetAttribute.WA_ShowWithoutActivating)
        w.move(-30000, -30000)
    w.show()
    steps = []

    def step(delay, name):
        def deco(fn):
            steps.append((delay, name, fn))
            return fn
        return deco

    state = {}

    @step(2500, "video oynatılıyor")
    def _():
        state["hwnd"] = int(w.winId())
        assert w.engine is not None, "VLC motoru yok"
        assert w.engine.is_playing(), "oynatılmıyor"
        assert w.engine.get_length() > 5000

    @step(10, "ileri sarma ve duraklatma")
    def _():
        w.engine.set_time(3000)
        w.toggle_play()

    @step(1000, "duraklatıldı / döngü modları")
    def _():
        assert not w.engine.is_playing(), "duraklatılamadı"
        w.cycle_loop()
        w.cycle_loop()
        w.cycle_loop()

    @step(10, "video zemini gri, görüntü pencereyle birlikte boyutlanır; çubuk videonun altına sabitlenir")
    def _():
        from kamug.theme import media_bg
        vp, o = w.video_page, w.overlay
        assert vp.color() == media_bg() == "#202020", vp.color()
        assert vp._ratio, "görüntü oranı ölçülmedi"
        old = w.size()
        for dw, dh in ((240, 0), (0, 90), (-160, -40)):
            w.resize(w.width() + dw, w.height() + dh)
            h, page = vp.host.geometry(), vp.rect()
            assert abs(h.width() / h.height() - vp._ratio) < 0.02, (h, vp._ratio)
            assert abs(h.center().x() - page.center().x()) <= 1 and abs(h.center().y() - page.center().y()) <= 1, h
            assert h.width() >= page.width() - 1 or h.height() >= page.height() - 1, h
        w.resize(old)
        assert not w.dock_space.isVisible() and o.dock_h == 0        # varsayılan: videonun üstünde yüzer
        assert o._bar_opacity == 0                                   # varsayılan: çubuğun arkası saydam
        o.btn_dock.click()
        bar = o.controls.geometry()
        assert w.dock_space.isVisible() and prefs.get("controls_docked")
        assert o.height() == w.player_area.height() + o.dock_h and bar.top() >= w.player_area.height(), (bar, o.dock_h)
        assert not o._should_autohide()
        w.isFullScreen = lambda: True                                # tam ekran: siyah zemin, çubuk yine yüzer
        try:
            w._apply_layout()
            assert vp.color() == "#000000" and o.dock_h == 0 and not w.dock_space.isVisible()
        finally:
            del w.isFullScreen
            w._apply_layout()
        assert o.dock_h > 0
        o.btn_dock.click()
        assert not w.dock_space.isVisible() and o.dock_h == 0
        for docked in (False, True):                                 # dar alan: çubuk yan listenin üstüne taşmaz
            prefs.data["controls_docked"] = docked
            w._apply_dock()
            for ww in (1000, 450, 330):
                o.resize(ww, 600)
                o.layout().activate()
                assert o.width() == ww, (docked, ww, o.width())
                need = o.rows.widget(0).minimumSizeHint().width()
                assert need <= o.rows.width(), (docked, ww, need, o.rows.width())
                assert not o.btn_play.isHidden() and not o.btn_fullscreen.isHidden()
            o.resize(1000, 600)
            assert not o.btn_theater.isHidden() and not o.btn_dock.isHidden()    # yer açılınca geri gelir
        prefs.data["controls_docked"] = False
        w._apply_dock()
        w.sync_overlay()

    @step(10, "videodan görsele geçiş (<1 sn)")
    def _():
        t0 = time.perf_counter()
        w.play_item(w.lib.find(M("white_bg.jpg"), w.lib.all_items))
        ms = (time.perf_counter() - t0) * 1000
        assert ms < 1000, f"{ms:.0f} ms"

    @step(1200, "görsel gösteriliyor")
    def _():
        assert w.current.name == "white_bg.jpg"

    @step(10, "karışık klasörde sıradaki medya (tür fark etmez) ve kenar okları")
    def _():
        seq = w.lib._sequence()
        i = next(k for k, it in enumerate(seq) if it is w.current)
        state["img_back"] = w.current
        w.overlay.show_controls()
        w._sync_image_arrows(1.0)
        assert w._img_arrows["prev"].isVisible() == (i > 0), "sol ok"
        assert w._img_arrows["next"].isVisible() == (i < len(seq) - 1), "sağ ok"
        if i > 0:
            w._img_arrows["prev"].clicked.emit()
            assert w.current is seq[i - 1], (w.current.name, seq[i - 1].name)
            w.play_next()
            assert w.current is seq[i], w.current.name

    @step(1200, "görsele geri dönüldü")
    def _():
        if w.current is not state["img_back"]:
            w.play_item(state["img_back"])
        assert w.current.name == "white_bg.jpg"

    @step(10, "görsel düzenleyici açılıyor")
    def _():
        w._open_image_editor()
        assert w._edit_panel is not None, "düzenleyici açılmadı"

    @step(1500, "görsel düzenleyici: damlalıkla arka plan kaldırma")
    def _():
        from PyQt6.QtCore import QPointF
        p = w._edit_panel
        assert p.proxy is not None, "görsel yüklenmedi"
        p._bg_pick()
        assert getattr(w.viewer, "pick_mode", False)
        w.viewer.picked.emit(QPointF(3, 3))               # köşedeki beyaz piksel
        assert p.state["bg"] and tuple(p.state["bg"]["color"]) == (255, 255, 255), p.state["bg"]
        assert p._target_ext() == ".png", p._target_ext()   # jpg saydamlık için png olur
        p._save(os.path.join(TMP, "editor_out.png"))

    @step(2000, "düzenleyici çıktısı saydam PNG")
    def _():
        out = Image.open(os.path.join(TMP, "editor_out.png"))
        assert out.mode == "RGBA" and out.getpixel((2, 2))[3] == 0
        p = w._edit_panel
        p.state = dict(DEFAULT_STATE)
        p.history.clear()
        w._close_image_editor()

    @step(10, "düzenleyici: önce/sonra, temel görsel geri alma, fırça eşlemesi")
    def _():
        w._open_image_editor()
        p = w._edit_panel
        t0 = time.time()
        while p.proxy is None and time.time() - t0 < 5:
            app.processEvents()
        p._rotate(90)
        p._render_preview()
        p.btn_compare.click()
        assert p.comparing and w.viewer.compare_img is not None
        assert w.viewer.compare_img.size() == w.viewer.image().size()
        p.btn_compare.click()
        assert w.viewer.compare_img is None
        # yeni temel görsel (büyütme / silme yerine elle): geri alınca eskisine döner
        size0 = p.full.size
        p._add_base(p.full.resize((size0[0] * 2, size0[1] * 2)))
        assert p.full.size == (size0[0] * 2, size0[1] * 2)
        p.undo()
        assert p.full.size == size0 and p.state["base"] == 0
        p.redo()
        assert p.state["base"] == 1
        p.undo()
        # döndürülmüş önizlemede boyanan nokta temel görselde doğru yere düşmeli
        w.viewer.set_brush_mode(True)
        from PyQt6.QtCore import QPointF
        iw, ih = w.viewer._img_size()
        w.viewer.brush_size = 6 * w.viewer.scale()
        w.viewer._brush_paint(QPointF(iw - 10, 10), QPointF(iw - 10, 10))    # sağ üst köşe
        assert not w.viewer.brush_empty()
        m = p._brush_to_base()
        bx, by = m.getbbox()[:2]
        assert bx < m.width * 0.1 and by < m.height * 0.1, m.getbbox()       # 90° döndürmede sol üst
        w.viewer.set_brush_mode(False)
        p.state = dict(DEFAULT_STATE)
        p.history.clear()
        w._close_image_editor()

    @step(300, "görüntüleyici: yazı seçimi, histogram, ayıklama, büyüteç")
    def _():
        from PyQt6.QtCore import QRectF, Qt
        from kamug.photo_tools import ratings
        v = w.viewer
        v.set_text_boxes([(QRectF(10, 10, 50, 20), "Merhaba", "word", 0), (QRectF(70, 10, 50, 20), "dünya", "word", 0),
                          (QRectF(10, 40, 50, 20), "ikinci", "word", 1)])
        assert v.select_all_text() == "Merhaba dünya\nikinci", v.select_all_text()
        v.set_text_boxes(None)
        assert not v.text_mode
        w.toggle_histogram()
        assert w.hist_hud.isVisible() and w.hist_hud.hist is not None
        w.toggle_histogram()
        assert not w.hist_hud.isVisible()
        w.set_loupe(True)
        assert v.loupe
        w.set_loupe(False)
        w.toggle_cull()
        assert w._cull and w.cull_badge.isVisible()
        assert w.cull_key(Qt.Key.Key_3, "3")
        assert ratings().stars(w.current.path) == 3
        w.cull_key(Qt.Key.Key_0, "0")
        w.toggle_cull()
        assert not w.cull_badge.isVisible()

    @step(10, "görselle ara: bölüm, üst bilgisiz JPEG, sayfa, onay ve menü")
    def _():
        import base64
        from PyQt6.QtGui import QImage
        from PyQt6.QtWidgets import QMenu, QMessageBox
        from kamug import viewer_tools, visual_search as vs
        from kamug.config import prefs
        big = QImage(3000, 1500, QImage.Format.Format_ARGB32)
        big.fill(0)
        big.setText("GPS", "gizli-konum")
        assert (vs.crop(big, (0.5, 0.5, 0.5, 0.5)).width(), vs.crop(big, None).width()) == (1500, 3000)
        data = vs.jpeg(big)
        out = QImage.fromData(data)
        assert (out.width(), out.height()) == (1000, 500) and b"gizli-konum" not in data
        assert out.pixelColor(5, 5).lightness() > 250               # saydam yer beyaz
        for name, (_n, url, field, _k) in vs.ENGINES.items():
            html = vs.page(name, data)
            assert url.split("?")[0] in html and field in html and base64.b64encode(data).decode() in html
        opened, asked = [], []
        real_open, real_q = vs.open_page, viewer_tools.QMessageBox.question
        vs.open_page = lambda p: opened.append(p) or True            # testte tarayıcı açılmaz, ağa çıkılmaz
        answer = [QMessageBox.StandardButton.No]
        viewer_tools.QMessageBox.question = lambda *a, **k: asked.append(1) or answer[0]
        try:
            w.visual_search()
            assert not opened and asked == [1]                       # hayır: hiçbir şey gönderilmez
            answer[0] = QMessageBox.StandardButton.Yes
            w.visual_search()
            w.visual_search()
            assert len(opened) == 2 and asked == [1, 1], (opened, asked)     # onay yalnızca bir kez
        finally:
            vs.open_page, viewer_tools.QMessageBox.question = real_open, real_q
            prefs.set("vs_ok", False)
        assert all(os.path.isfile(p) for p in opened)
        vs.cleanup(0)
        assert not any(os.path.exists(p) for p in opened)
        m = QMenu()
        w._add_lens_menu(m)
        assert "Google" in m.actions()[0].text() and len(m.actions()) == 2
        assert not w.info.buttons["lens"].isVisible()                # düğme varsayılanda gizli

    @step(10, "düzenleyici: kırpma açıkken üzerine kaydet")
    def _():
        from kamug import image_editor
        from PyQt6.QtCore import QRectF
        from PyQt6.QtWidgets import QMessageBox
        w._open_image_editor()
        p = w._edit_panel
        t0 = time.time()
        while p.proxy is None and time.time() - t0 < 5:
            app.processEvents()
        p._start_crop()
        iw, ih = w.viewer._img_size()
        w.viewer.crop = QRectF(0, 0, iw / 2, ih)            # çerçeve açık, Enter'a basılmadan kaydet
        orig = image_editor.QMessageBox.question
        image_editor.QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        try:
            p.save_overwrite()
        finally:
            image_editor.QMessageBox.question = orig

    @step(2000, "kaydettikten sonra kırpma çerçevesi kalmadı")
    def _():
        assert not w.viewer.crop_mode, "kırpma çerçevesi hâlâ açık"
        im = Image.open(M("white_bg.jpg"))
        assert im.size == (400, 500), im.size              # açık kalan kırpma da uygulandı
        assert w._edit_panel is None, "düzenleyici kapanmadı"
        assert tuple(w.viewer._img_size()) == (400, 500), w.viewer._img_size()   # yeni resim gösteriliyor
        assert (w.current.width, w.current.height) == (400, 500), "listedeki çözünürlük eski"
        assert w.current.size == os.path.getsize(M("white_bg.jpg")), "listedeki dosya boyutu eski"

    @step(10, "yazı tipi yedekleri: Japonca, Göktürk, Arapça, Hintçe")
    def _():
        from PyQt6.QtGui import QTextLayout, QFont
        from kamug.theme import install_font_fallbacks
        install_font_fallbacks()
        for s in ("日本語のテキスト", "\U00010C34\U00010C07\U00010C2F", "العربية", "हिन्दी", "한국어"):
            lay = QTextLayout(s, QFont("Segoe UI Variable Text"))
            lay.beginLayout()
            lay.createLine()
            lay.endLayout()
            assert all(g != 0 for r in lay.glyphRuns() for g in r.glyphIndexes()), f"çizilemeyen harf: {s}"

    @step(10, "hızlı dönüştürme: ICO")
    def _():
        w.quick_convert(w.current, ".ico")

    @step(1500, "ICO dosyası oluştu")
    def _():
        assert os.path.exists(M("white_bg.ico"))

    @step(10, "saydam görselin zemin rengi (sağ tık)")
    def _():
        from PyQt6.QtWidgets import QMenu
        from PyQt6.QtGui import QImage, QColor
        img = QImage(40, 40, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        w.viewer.set_image(img)
        assert w.viewer.has_alpha()
        m = QMenu()
        w._add_alpha_bg_menu(m)
        acts = [a for a in m.actions()[0].menu().actions() if a.text()]
        assert acts[0].isChecked(), "varsayılan dama değil"
        acts[1].trigger()                                   # siyah
        assert prefs.get("image_alpha_bg") == "#000000" and w.viewer.alpha_bg == "#000000"
        g = w.viewer.grab().toImage()
        assert g.pixelColor(g.width() // 2, g.height() // 2).name() == "#000000"
        acts[0].trigger()
        assert w.viewer.alpha_bg == "checker"
        w._load_image(w.current)

    @step(10, "tercihler penceresi tüm kategoriler")
    def _():
        d = dialogs.PreferencesDialog(w)
        d.show()
        for i in range(d.nav.count()):
            d.nav.setCurrentRow(i)
            QApplication.processEvents()
        d.reject()

    @step(10, "tema değişimi")
    def _():
        theme.apply("light")
        theme.apply("dark")

    @step(10, "ses dosyası ve etiketler")
    def _():
        w.play_item(w.lib.find(M("song.mp3"), w.lib.all_items))

    @step(3000, "ses oynatılıyor")
    def _():
        assert w.engine.is_playing()

    @step(10, "3D model açılıyor")
    def _():
        w.play_item(w.lib.find(M("cube.glb"), w.lib.all_items))
        assert w.stack.currentIndex() == 4, w.stack.currentIndex()

    @step(1500, "3D model çiziliyor (OpenGL)")
    def _():
        v = w.viewer3d
        assert v is not None and v.model is not None, "model yüklenmedi"
        img = v.image()
        assert v._gl is not None, "OpenGL yok: " + v._gl_error
        assert v._gpu, "GPU'ya yüklenmedi"
        c = img.pixelColor(img.width() // 2, img.height() // 2)
        assert c != img.pixelColor(3, 3), "model görünmüyor"
        w.toggle_slideshow()
        assert v.autorotate
        w._fit_toggle()
        w._rotate_clicked()
        v.set_wireframe(True)
        v.image()
        w.toggle_slideshow()
        assert not v.autorotate

    @step(10, "3D: ölçü kutusu ve saydam PNG")
    def _():
        v = w.viewer3d
        v.set_wireframe(False)
        plain = v.image()
        v.set_dims(True)
        with_dims = v.image()
        assert plain.size() == with_dims.size()
        assert plain != with_dims, "ölçü kutusu çizilmedi"
        tr = v.image(transparent=True)
        assert tr.hasAlphaChannel() and tr.pixelColor(0, 0).alpha() == 0, "arka plan saydam değil"
        assert tr.pixelColor(tr.width() // 2, tr.height() // 2).alpha() > 200, "model yok"
        v.set_dims(False)

    @step(10, "3D: 1-9 kısayolları ve kesit")
    def _():
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtCore import QEvent, Qt
        v = w.viewer3d
        plain = v.image()

        def key(k, mods=Qt.KeyboardModifier.NoModifier):
            w.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, mods))
        key(Qt.Key.Key_2)
        assert v.section == "y", v.section
        cut = v.image()
        assert cut != plain, "kesit çizilmedi"
        key(Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        assert abs(v.section_pos - 0.48) < 1e-6, v.section_pos
        for _ in range(3):
            key(Qt.Key.Key_2)
        assert v.section is None
        key(Qt.Key.Key_1)
        assert v._face == 1
        key(Qt.Key.Key_4)
        assert v.wireframe
        key(Qt.Key.Key_4)
        key(Qt.Key.Key_9)
        assert v.pitch == 90.0
        key(Qt.Key.Key_0)
        assert v.pitch == v.DEF_PITCH

    @step(10, "3D: sonraki model ve bilgi")
    def _():
        cur = w.current
        w.play_next()
        assert w.current is not cur and w.current.is_model, w.current.name
        d = dialogs.MediaInfoDialog(w.current, w)
        d.show()
        d.reject()

    @step(1200, "3D modelden videoya dönüş")
    def _():
        w.play_item(w.lib.find(M("video.mp4"), w.lib.all_items))
        assert w.stack.currentIndex() == 1 and not w.viewer3d.autorotate

    @step(2500, "3D'den sonra video görüntüsü var, pencere yeniden oluşmadı")
    def _():
        assert int(w.winId()) == state["hwnd"], "ana pencere yeniden oluşturuldu (3D görüntüleyici)"
        assert w.engine.is_playing() and w.engine.has_video(), "görüntü yok (yalnızca ses)"
        assert w.stack.currentIndex() == 1, w.stack.currentIndex()

    @step(10, "yalnızca ses içeren mp4")
    def _():
        w.play_item(w.lib.find(M("audio_only.mp4"), w.lib.all_items))

    @step(3500, "yalnızca ses içeren mp4 müzik görünümünde")
    def _():
        assert w.stack.currentIndex() == 2, w.stack.currentIndex()

    @step(10, "video düzenleyici açılıyor")
    def _():
        from kamug.video_editor import VideoEditorDialog
        d = VideoEditorDialog(w.lib.find(M("video.mp4"), w.lib.all_items), w)
        d.show()
        QApplication.processEvents()
        args = d.build_args()
        assert args, "ffmpeg argümanları boş"
        d.reject()

    def ep(i):
        return sorted(os.path.join(SERIES, n) for n in os.listdir(SERIES) if n.endswith(".mp4"))[i]

    @step(10, "dizi bölümü açılıyor")
    def _():
        from kamug import series as ser
        ser.store.data.clear()
        prefs.data["intro_auto"] = True
        prefs.data["series_subs"] = True
        w.open_paths([ep(1)])

    @step(3500, "dizi algılandı, altyazı açıldı, intro bulundu")
    def _():
        assert w._series is not None and len(w._series.episodes) == 3, w._series
        assert w.info._series_mode == "series", w.info._series_mode
        assert w.info.buttons["series"].isVisible(), "Dizi düğmesi görünmüyor"
        names = " ".join(n for _, n in w.engine.sub_tracks())
        assert len(w.engine.sub_tracks()) >= 2, names   # "Devre dışı" + eklenen
        assert w._intro, "intro bulunamadı"
        a, b = w._intro
        assert abs(a - 17500) < 1500 and abs(b - 57500) < 1500, w._intro
        w.engine.set_time(25000)

    @step(900, "intro sırasında \"İntroyu atla\" düğmesi sağ altta")
    def _():
        o = w.overlay
        assert o.btn_skip.isVisible(), "atla düğmesi görünmüyor"
        g = o.btn_skip.geometry()
        assert g.right() > o.width() * 0.7 and g.bottom() > o.height() * 0.6, g
        o.btn_skip.click()

    @step(900, "intro atlandı, düğme gizlendi")
    def _():
        assert w.engine.get_time() >= 55000, w.engine.get_time()
        assert not w.overlay.btn_skip.isVisible()

    @step(10, "zaman çubuğuna tıklama tek kez atlar (aradaki an tekrar oynamaz)")
    def _():
        calls = []
        orig = w.engine.set_time
        w.engine.set_time = lambda ms: (calls.append(ms), orig(ms))
        try:
            w._last_seek = 0.0
            w._on_seek(30000, False)     # basma
            w._on_seek(30000, True)      # bırakma (aynı nokta)
            assert calls == [30000], calls
            w._last_seek = 0.0
            w._on_seek(40000, False)
            w._on_seek(60000, True)      # sürükleyip başka yerde bırakma: son konuma atlamalı
            assert calls[-1] == 60000, calls
        finally:
            w.engine.set_time = orig

    @step(10, "basılı tutunca hızlandırma (ayarlı hız, her yer / sağ yarı)")
    def _():
        prefs.data["hold_rate"], prefs.data["hold_area"] = 3.0, "anywhere"
        w._on_hold(True, 0.2)
        assert abs(w.engine.rate() - 3.0) < 0.01, w.engine.rate()
        w._on_hold(False, 0.2)
        assert abs(w.engine.rate() - 1.0) < 0.01, w.engine.rate()
        prefs.data["hold_area"] = "right"
        w._on_hold(True, 0.2)
        assert abs(w.engine.rate() - 1.0) < 0.01, "sol yarıda hızlanmamalı"
        w._on_hold(False, 0.2)
        prefs.data.pop("hold_rate")
        prefs.data.pop("hold_area")

    @step(10, "linkten indir: link tanıma, komut, sahte yt-dlp ile indir ve aç")
    def _():
        from kamug import ytdl
        from kamug.ytdl_dialog import DownloadDialog
        assert ytdl.find_url("bak: youtu.be/dQw4w9WgXcQ?t=3") == "https://youtu.be/dQw4w9WgXcQ?t=3"
        assert ytdl.find_url("https://www.youtube.com/shorts/abcdefghijk")
        assert ytdl.find_url("site: https://example.com/v/1.mp4 bak") == "https://example.com/v/1.mp4"
        assert ytdl.find_url("link yok") is None
        # fotoğraf gönderileri (gallery-dl)
        assert ytdl.photo_first("https://www.tiktok.com/@a/photo/123")
        assert ytdl.photo_first("https://www.reddit.com/gallery/abc") and ytdl.photo_first("https://pin.it/x")
        assert not ytdl.photo_first("https://www.instagram.com/p/abc/")
        assert ytdl.photo_candidate("ERROR: [instagram] abc: There is no video in this post")
        assert not ytdl.photo_candidate("ERROR: Sign in to confirm your age")
        gcmd = ytdl.gallery_command("https://x.com/a/status/1", TMP, "firefox")
        assert gcmd[-1] == "https://x.com/a/status/1" and "--cookies-from-browser" in gcmd
        cmd = ytdl.download_command("https://youtu.be/x", TMP, "720", thumbs.FFMPEG)
        assert "res:720,ext:mp4:m4a" in cmd and cmd[-1] == "https://youtu.be/x" and "--no-playlist" in cmd
        assert ytdl.format_args("720", "video")[:2] == ["-f", "bv/bv*"]
        oc = ytdl.download_command("https://a/b", TMP, ext="mp4", name="Ad", fmt="b", referer="https://a/")
        assert oc[oc.index("-o") + 1].endswith("Ad.mp4") and "--referer" in oc and oc[oc.index("-f") + 1] == "b"
        assert "-x" in ytdl.download_command("https://youtu.be/x", TMP, "best", content="audio")
        assert ytdl.parse_line("kamug-progress 50 NA 200 1000") == ("progress", 0.25, 1000.0, None, None)
        pl = "https://www.youtube.com/playlist?list=PLabc"
        assert ytdl.playlist_only(pl) and not ytdl.playlist_only("https://youtube.com/watch?v=abcdefg&list=PLabc")
        ic = ytdl.info_command(pl, flat=True, playlist=True)
        assert "--flat-playlist" in ic and "--yes-playlist" in ic and "--simulate" in ic
        e = ytdl.parse_entry("kamug-entry 3\tabc\t57\t14990413\tListem\t25\thttps://x/v3\tBaşlık")
        assert (e["index"], e["size"], e["playlist"], e["title"]) == (3, 14990413.0, "Listem", "Başlık"), e
        assert ytdl.safe_name('a:b/c?') == "a_b_c_"
        stub = os.path.join(TMP, "fake_ytdlp.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write(
                "import os, shutil, sys, time\n"
                "sys.stdout.reconfigure(encoding='utf-8')\n"
                "a = sys.argv[1:]\n"
                "if '--info' in a:\n"
                "    if '--list' in a:\n"
                "        for i in (1, 2, 3):\n"
                "            size = 'NA' if '--flat' in a else str(i * 10 * 1048576)\n"
                "            print(f'kamug-entry {i}\\tid{i}\\t{60 * i}\\t{size}\\tListem\\t3\\thttps://x/v{i}\\tVideo {i}', flush=True)\n"
                "    else:\n"
                "        print('kamug-entry 0\\tabc\\t57\\t15000000\\tNA\\tNA\\thttps://x/v\\tBenim videom', flush=True)\n"
                "    sys.exit(0)\n"
                "out = a[0]\n"
                "if '--imp' not in a:\n"     # ilk deneme: bot koruması -> tarayıcı gibi tekrar denenmeli
                "    print('ERROR: [generic] Got HTTP Error 403 caused by Cloudflare anti-bot challenge; try again "
                "with  --extractor-args \"generic:impersonate\"', flush=True); sys.exit(1)\n"
                "for i in range(1, 5):\n"
                "    print(f'kamug-progress {i * 25} 100 NA 2048', flush=True); time.sleep(0.05)\n"
                "print('[Merger] Merging', flush=True)\n"
                "os.makedirs(os.path.dirname(out), exist_ok=True)\n"
                f"shutil.copy({M('video.mp4')!r}, out)\n"
                "print('kamug-file ' + out, flush=True)\n")
        imp = ytdl.download_command("https://example.com/v", TMP, "best", impersonate=True)
        assert "--impersonate" in imp and "generic:impersonate" in imp
        assert ytdl.error_hint("ERROR: [generic] Got HTTP Error 403 caused by Cloudflare anti-bot") == "yt_blocked"
        ytdl.installed = lambda: True
        ytdl.needs_update_check = lambda: False
        ytdl.info_command = lambda url, flat=False, playlist=False, **kw: \
            [sys.executable, stub, "--info"] + (["--flat"] if flat else []) + (["--list"] if playlist else [])

        def fake_dl(url, folder, q, ff=None, **kw):
            name = (kw.get("name") or "Benim videom [abc]").replace("%(title).120B [%(id)s]", "Video " + url[-1])
            imp = kw.get("impersonate") or kw.get("name")      # listedeki videolar korumasız
            return [sys.executable, stub, os.path.join(folder, name + ".mp4")] + (["--imp"] if imp else [])
        ytdl.download_command = fake_dl
        prefs.data["yt_enabled"] = True
        prefs.data["yt_folder"] = os.path.join(TMP, "indirilen")
        w.apply_personalization()
        assert w.home.btn_link.isVisibleTo(w.home), "ana sayfada Linkten aç yok"
        d = DownloadDialog(w, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        d.show()
        assert d.btn_go.isEnabled() and not d.list_mode
        d._start()
        state["yt_dlg"] = d

    @step(2500, "linkten indirilen video açıldı (bilgi: ad, süre, boyut)")
    def _():
        assert w.current is not None and w.current.name == "Benim videom [abc].mp4", w.current and w.current.name
        assert not state["yt_dlg"].isVisible()

    @step(10, "oynatma listesi: bilgi alınıyor")
    def _():
        from kamug.ytdl_dialog import DownloadDialog
        d = DownloadDialog(w, "https://www.youtube.com/playlist?list=PLabc")
        d.show()
        state["yt_list"] = d

    @step(2000, "oynatma listesi: adet, boyutlar, seçim; aynı anda indir")
    def _():
        d = state["yt_list"]
        assert d.list_mode and d.tb.rowCount() == 3, (d.list_mode, d.tb.rowCount())
        assert [e["size"] for e in d.entries] == [10485760.0, 20971520.0, 31457280.0], [e["size"] for e in d.entries]
        assert "3 / 3" in d.lbl_sum.text() and "60.0 MB" in d.lbl_sum.text(), d.lbl_sum.text()
        d._cell_clicked(1, d.COL_TITLE)            # 2. videoyu çıkar
        assert "2 / 3" in d.lbl_sum.text() and "40.0 MB" in d.lbl_sum.text(), d.lbl_sum.text()
        d.cmb_par.setCurrentIndex(d.cmb_par.findData(3))   # aynı anda 3
        d._start()
        assert len(d.queue) == 2 and not d.list_mode and d.ed_url.text() == "", (len(d.queue), d.list_mode)

    @step(2500, "oynatma listesi: yalnızca seçilenler indi, ilki açıldı")
    def _():
        folder = os.path.join(TMP, "indirilen", "Listem")
        names = sorted(os.listdir(folder))
        assert names == ["001 - Video 1.mp4", "003 - Video 3.mp4"], names
        assert w.current.name == "001 - Video 1.mp4", w.current.name
        assert not state["yt_list"].isVisible()

    @step(10, "indirme sırası: İndir / Enter açmadan sıraya ekler, kutu boşalır, birden çok link")
    def _():
        from kamug import ytdl
        from kamug.ytdl_dialog import DownloadDialog
        assert ytdl.find_urls("a https://x.com/1 b https://y.com/2, https://x.com/1") == ["https://x.com/1",
                                                                                       "https://y.com/2"]
        assert ytdl.parse_line("kamug-title Başlık") == ("title", "Başlık")
        stub = os.path.join(TMP, "fake_ytdlp.py")
        ytdl.download_command = lambda url, folder, q, ff=None, **kw: [
            sys.executable, stub, os.path.join(folder, "Sira " + url[-1] + ".mp4"), "--imp"]
        state["q_before"] = w.current.name
        d = DownloadDialog(w, "")
        d.show()
        d.ed_url.setText("https://example.com/v1 https://example.com/v2\nhttps://example.com/v1")
        d._enter()
        assert len(d.queue) == 2 and d.ed_url.text() == "" and len(d.rows) == 2, len(d.queue)
        d.ed_url.setText("https://example.com/v3")
        d.btn_dl.click()
        d.ed_url.setText("https://example.com/v3")
        d._enter()                                  # zaten sırada: eklenmez
        assert len(d.queue) == 3, len(d.queue)
        chip = w.titlebar.dl_chip
        assert chip.isVisibleTo(w.titlebar) and chip.state == "run" and "%" in chip.text, (chip.state, chip.text)
        state["yt_q"] = d

    @step(3000, "indirme sırası: hepsi indi, hiçbiri açılmadı, pencere açık")
    def _():
        d = state["yt_q"]
        assert [j.state for j in d.queue] == ["done"] * 3, [(j.state, j.out[-200:]) for j in d.queue]
        names = sorted(n for n in os.listdir(os.path.join(TMP, "indirilen")) if n.startswith("Sira"))
        assert names == ["Sira 1.mp4", "Sira 2.mp4", "Sira 3.mp4"], names
        assert w.current.name == state["q_before"] and d.isVisible() and d.btn_open_folder.isVisibleTo(d)
        assert "3" in d.lbl_status.text(), d.lbl_status.text()
        chip = w.titlebar.dl_chip
        assert chip.isVisibleTo(w.titlebar) and chip.state == "done", (chip.state, chip.text)
        row = d.rows[d.queue[0]]
        assert row.b_open.isVisibleTo(row) and not row.b_retry.isVisibleTo(row) and row.title.text() == "Sira 1.mp4"
        assert d.btn_clear.isVisibleTo(d) and not d.btn_stop_all.isVisibleTo(d)
        d._queue_clear()
        assert not d.queue and not d.rows and d.lbl_empty.isVisibleTo(d)
        assert not chip.isVisibleTo(w.titlebar), "sıra temizlenince başlıktaki gösterge gizlenmeli"
        state["yt_q"] = d

    @step(10, "sayfadaki video: yt-dlp siteyi tanımazsa sayfadan mp4 adresi bulunup indirilir")
    def _():
        from kamug import ytdl
        html = ('<title>Sayfa videosu | Site</title><div data-p="{&quot;s&quot;:[&quot;https:\\/\\/cdn.test\\/v\\/9_720p.mp4'
                '\\/?tok=1&amp;e=2&quot;,&quot;https://cdn.test/v/9_1080p.mp4/?tok=3&quot;,&quot;https://cdn.test/preview/9.mp4&quot;]}">')
        title, cands = ytdl.scan_page(html)
        assert title == "Sayfa videosu" and [c["height"] for c in cands] == [1080, 720], (title, cands)
        assert ytdl.pick_video(cands, "720") == "https://cdn.test/v/9_720p.mp4/?tok=1&e=2"
        assert ytdl.unsupported("ERROR: Unsupported URL: https://x") and not ytdl.unsupported("ERROR: 403")
        assert ytdl.direct_ext("https://a/get_video/1_720p.mp4/?t=1") == "mp4" and ytdl.direct_ext("https://a/x.m3u8") == "mp4"
        page_stub = os.path.join(TMP, "fake_page.py")
        with open(page_stub, "w", encoding="utf-8") as f:
            f.write(f"open('sayfa.dump', 'w', encoding='utf-8').write({html!r})\n")
        ytdl.page_command = lambda url, cookies="": [sys.executable, page_stub]
        stub = os.path.join(TMP, "fake_ytdlp.py")
        seen = state["page_seen"] = []

        def dl(url, folder, q, ff=None, **kw):
            if "sayfa.test" in url:
                return [sys.executable, "-c", "print('ERROR: Unsupported URL: ' + 'x'); raise SystemExit(1)"]
            seen.append((url, kw.get("referer"), kw.get("fmt"), kw.get("name"), kw.get("ext")))
            return [sys.executable, stub, os.path.join(folder, (kw.get("name") or "x") + ".mp4"), "--imp"]
        ytdl.download_command = dl
        d = state["yt_q"]
        d.cmb_q.setCurrentIndex(d.cmb_q.findData("best"))
        d.ed_url.setText("https://sayfa.test/videos/bir-video/")
        d._enter()
        assert len(d.queue) == 1

    @step(3500, "sayfadaki video indi (en yüksek kalite, sayfa referer, ad sayfa başlığından)")
    def _():
        d = state["yt_q"]
        j = d.queue[0]
        assert j.state == "done", (j.state, j.out[-300:])
        assert state["page_seen"] == [("https://cdn.test/v/9_1080p.mp4/?tok=3", "https://sayfa.test/videos/bir-video/",
                                       "b", "Sayfa videosu", "mp4")], state["page_seen"]
        assert os.path.basename(j.path) == "Sayfa videosu.mp4" and d.rows[j].title.text() == "Sayfa videosu"
        d._queue_clear()
        d.close()
        prefs.data["yt_enabled"] = False
        w.apply_personalization()


    @step(10, "transkript paneli: varsayılan kapalı, açılınca düğme ve panel")
    def _():
        from kamug import transcript as tr
        assert not w.info.buttons["transcript"].isVisibleTo(w.info), "transkript düğmesi varsayılanda görünmemeli"
        prefs.data["transcript_enabled"] = True
        w.apply_personalization()
        assert w.info.buttons["transcript"].isVisibleTo(w.info)
        key = tr.file_key(w.current.path)
        tr.save(key, {"speech": {"segments": [{"s": 0, "e": 1500, "t": "Birinci cümle"},
                                              {"s": 2000, "e": 3000, "t": "İkinci cümle burada"},
                                              {"s": 4000, "e": 5000, "t": "Üçüncü"}]}})
        w._on_info_action("transcript")
        assert w.right.isVisible() and w.right.currentWidget() is w._tr_panel
        p = w._tr_panel
        assert p.model.rowCount() == 3, p.model.rowCount()
        p.set_time(2500)
        assert p.model.current == 1
        p._row_clicked(p.model.index(2))
        state["tr_seek"] = 4000

    @step(600, "transkript: satıra tıklayınca o ana gitti; arama süzer")
    def _():
        p = w._tr_panel
        assert abs(w.engine.get_time() - state["tr_seek"]) < 1500, w.engine.get_time()
        p.search.setText("ikinci")
        assert p.model.rowCount() == 1
        p.search.clear()
        assert p.model.rowCount() == 3

    @step(10, "transkript: sahte whisper ile çıkar (canlı satırlar, kayıt)")
    def _():
        from kamug import transcript as tr
        p = w._tr_panel
        tr.remove(p.key)
        p.data = {}
        stub = os.path.join(TMP, "fake_whisper.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write("import json, sys, time\n"
                    "sys.stdout.reconfigure(encoding='utf-8')\n"
                    "a = sys.argv[1:]\n"
                    "out = a[a.index('-of') + 1]\n"
                    "segs = [(0, 1500, 'Merhaba'), (2000, 3500, 'gamma')]\n"
                    "for s, e, t in segs:\n"
                    "    print(f'[00:00:0{s // 1000}.000 --> 00:00:0{e // 1000}.500]  {t}', flush=True)\n"
                    "    time.sleep(0.05)\n"
                    "json.dump({'result': {'language': 'tr'}, 'transcription': [{'offsets': {'from': s, 'to': e},"
                    " 'text': ' ' + t} for s, e, t in segs]}, open(out + '.json', 'w', encoding='utf-8'))\n")
        tr.missing_downloads = lambda key=None: []
        tr.whisper_command = lambda wav, out, **kw: [sys.executable, stub, "-of", out] + (["-tr"] if kw.get("translate") else [])
        p.start_speech()
        assert p._job() is not None

    @step(3000, "transkript çıkarıldı ve kaydedildi; --at ile aynı videoda o ana gider")
    def _():
        from kamug import transcript as tr
        p = w._tr_panel
        assert p._job() is None, "iş bitmedi"
        assert [r["t"] for r in p.model.rows] == ["Merhaba", "gamma"], p.model.rows
        assert tr.load(p.key)["speech"]["lang"] == "tr"
        p.start_speech(translate=True)            # İngilizce çeviri sekmesi
        state["tr_en"] = True

    @step(2500, "transkript: çeviri sekmesi; --at ile aynı videoda o ana gider")
    def _():
        p = w._tr_panel
        assert p._running("speech_en") is None, "çeviri bitmedi"
        assert p.chip_en.isVisibleTo(p) and p.tab == "speech_en" and p.model.rowCount() == 2
        p.set_tab("speech")
        w.open_paths([w.current.path], 2500)       # video bitmiş olsa da o ana gitmeli

    @step(900, "transkript: --at ile gidilen an")
    def _():
        assert abs(w.engine.get_time() - 2500) < 1200, w.engine.get_time()
        w.close_transcript()
        assert w.right.currentWidget() is w.sidebar
        prefs.data["transcript_enabled"] = False
        w.apply_personalization()

    @step(10, "profil ızgarası: sahte yt-dlp ile TikTok profili listeleniyor (yerel küçük resimler)")
    def _():
        from pathlib import Path
        from kamug import social, ytdl
        from kamug import profile_dialog as pd
        img = Path(M("image.png")).as_uri()
        stub = os.path.join(TMP, "fake_profile.py")
        with open(stub, "w", encoding="utf-8") as f:
            f.write("import json, sys\nsys.stdout.reconfigure(encoding='utf-8')\n"
                    "a, b = int(sys.argv[1]), int(sys.argv[2])\n"
                    "for i in range(a, min(b, 37) + 1):\n"
                    f"    print('kamug-item ' + json.dumps({{'id': str(i), 'title': f'Gönderi {{i}}', "
                    f"'url': f'https://www.tiktok.com/@biri/video/{{i}}', 'duration': 15, 'view_count': i * 1000, "
                    f"'thumbnail': {img!r}}}), flush=True)\n"
                    "print('kamug-head ' + json.dumps({'uploader': 'Biri', 'channel_follower_count': 4200}))\n")
        social.profile_command = lambda url, a, b, cookies="": [sys.executable, stub, str(a), str(b)]
        ytdl.installed = lambda tool="yt-dlp": True
        ytdl.gallery_needs_update = lambda: False
        pd.WEB_THUMB_DIR = os.path.join(TMP, "web_thumbs")
        d = pd.ProfileDialog(w, "https://www.tiktok.com/@biri")
        d.move(-3000, -3000)
        d.show()
        state["pf"] = d

    @step(2500, "profil ızgarası: ilk sayfa ve başlık yüklendi")
    def _():
        d = state["pf"]
        # 30 gönderi geldi, 5'i görünüyor; ok hazırdakileri anında açar
        assert (len(d.items), len(d.pending)) == (5, 25) and d.lbl_name.text() == "Biri", (len(d.items), len(d.pending))
        assert d.grid.count() == 5 and d.btn_more.isVisibleTo(d) and d.btn_more.isEnabled() and d.more
        d.btn_more.click()
        assert len(d.items) == 10 and not d.loading, len(d.items)
        for _i in range(4):
            d.btn_more.click()
        assert len(d.items) == 30 and d.loading      # elde kalmadı: ikinci sayfa (son 7) istendi
        d.btn_more.click()
        d.grid.viewport().grab()            # ekran dışındaki pencere çizilmiyor: ızgarayı bir kez çizdir
        assert abs(d.aspect() - 3 / 4) < 1e-6

    @step(2000, "profil ızgarası: ikinci sayfa geldi; seç ve yalnızca ses indir")
    def _():
        d = state["pf"]
        d.btn_more.click()
        state["pf_n"] = len(d.items)
        assert not d.btn_more.isVisibleTo(d), "hepsi gelince ok gizlenmeli"
        d._clicked(d.grid.item(0))
        d._clicked(d.grid.item(2))
        assert [it["id"] for it in d._selected()] == ["1", "3"] and "(2)" in d.btn_go.text()
        d.cmb_mode.setCurrentIndex(d.cmb_mode.findData("audio"))
        seen = {}
        from kamug import ytdl
        old = ytdl.download_command
        ytdl.download_command = lambda *a, **kw: (seen.setdefault("content", kw.get("content")), old(*a, **kw))[1]
        state["pf_restore"] = lambda: setattr(ytdl, "download_command", old)
        state["pf_seen"] = seen
        d._go()
        assert d.downloading and len(d.jobs) == 2

    @step(3000, "profil ızgarası: iki gönderi indi (yalnızca ses), seçim temizlendi")
    def _():
        d = state["pf"]
        state["pf_restore"]()
        assert any(pm is not None and not pm.isNull() for pm in d.thumbs.pix.values()), "küçük resim yok"
        assert os.listdir(os.path.join(TMP, "web_thumbs")), "küçük resim önbelleği yok"
        assert state["pf_n"] == 37 and not d.more, (state["pf_n"], d.more)
        assert state["pf_seen"].get("content") == "audio", state["pf_seen"]
        assert not d.downloading and [d.items[i]["state"] for i in (0, 2)] == ["done", "done"], \
            [it.get("state") for it in d.items[:3]]
        assert not d._selected() and "2" in d.lbl_status.text(), d.lbl_status.text()
        d.close()

    @step(10, "collage önizlemesi: fotoğraflar + müzik, ‹ › gezinme (sahte gallery-dl)")
    def _():
        import json
        from pathlib import Path
        from kamug import social
        from kamug.profile_dialog import PostDialog
        img = Path(M("image.png")).as_uri()
        data = [[3, img, {"id": "7", "extension": "png", "description": "Collage"}] for _i in range(3)]
        data.append([3, Path(M("song.mp3")).as_uri() if os.path.exists(M("song.mp3")) else "https://t/a.mp3",
                     {"id": "7", "extension": "mp3"}])
        js = os.path.join(TMP, "post.json")
        with open(js, "w", encoding="utf-8") as f:
            json.dump(data, f)
        social.post_files_command = lambda url, cookies="": [sys.executable, "-c",
                                                             f"print(open({js!r}, encoding='utf-8').read())"]
        d = PostDialog(w, "https://www.tiktok.com/@biri/photo/7")
        d.move(-3000, -3000)
        d.show()
        state["post"] = d

    @step(1500, "collage önizlemesi: 3 fotoğraf, müzik var, fotoğraf yüklendi")
    def _():
        d = state["post"]
        assert len(d.slides) == 3 and d.music and not any(x["video"] for x in d.slides), (d.slides, d.music)
        assert d.lbl_count.text() == "1 / 3" and d.btn_music.isEnabled() and d.btn_dl["music"].isVisibleTo(d)
        assert d.images.get(0) is not None and not d.images[0].isNull(), d.images
        d.show_index(2)
        assert d.lbl_count.text() == "3 / 3" and not d.btn_next.isEnabled()
        assert d.lbl_title.text() == "Collage", d.lbl_title.text()
        d.close()

    @step(10, "bulut penceresi: sahte site listeleniyor")
    def _():
        import shutil
        from kamug import cloud, cloud_dialog as cd
        out = os.path.join(TMP, "bulut_gui")

        class Fake(cloud.Site):
            def list(self, folder=None):
                if folder:
                    return folder["name"], [cloud._item("s", "alt.txt", size=4)]
                return "Paylaşım", [cloud._item("10", "10.txt", size=4), cloud._item("2", "2.txt", size=4),
                                    cloud._item("k", "Klasör", True), cloud._item("img", "resim.png")]
        state["cl_old"] = (cloud.open_link, cloud.download, cd.prefs.get("pf_folder"))

        def fake_download(s, item, folder, progress=None, cancelled=None):
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, cloud.file_name(item["name"]))
            if item["id"] == "img":
                shutil.copy(M("image.png"), path)
            else:
                with open(path, "w") as f:
                    f.write("abcd")
            return path
        cloud.open_link = lambda url, password="": Fake(url)
        cloud.download = fake_download
        cd.prefs.set("pf_folder", out)
        w.open_link_dialog("https://pixeldrain.com/l/abc")
        d = state["cl"] = w._cloud_windows[-1]
        d.move(-3000, -3000)

    @step(500, "bulut penceresi: klasör üstte, doğal sıra; seç ve indir, çift tıkla aç")
    def _():
        d = state["cl"]
        assert [i["name"] for i in d.items] == ["Klasör", "2.txt", "10.txt", "resim.png"], d.items
        d._clicked(d.items[0]["row"], 0)
        d._clicked(d.items[1]["row"], 0)
        assert len(d.selected()) == 2 and "(2)" in d.btn_go.text()
        d._clicked(d.items[3]["row"], 0)
        d._double(d.items[3]["row"], 0)             # çift tıklama seçimi değiştirmez
        assert len(d.selected()) == 2
        d._go()
        assert d.batch is not None

    @step(900, "bulut penceresi: indi, seçim temizlendi, klasöre girildi")
    def _():
        d = state["cl"]
        base = os.path.join(TMP, "bulut_gui", "Paylaşım")
        assert d.batch is None and sorted(os.listdir(base)) == ["2.txt", "Klasör"], d.lbl_status.text()
        assert os.listdir(os.path.join(base, "Klasör")) == ["alt.txt"] and not d.selected()
        assert w.current.path.endswith("resim.png"), w.current.path
        d._double(d.items[0]["row"], 0)

    @step(400, "bulut penceresi: klasörün içi ve geri")
    def _():
        from kamug import cloud, cloud_dialog as cd
        d = state["cl"]
        assert [i["name"] for i in d.items] == ["alt.txt"] and d.btn_back.isVisibleTo(d)
        assert cd.prefs.get("link_recent")[0][:2] == ["pixeldrain", "Paylaşım"]
        d.close()
        cloud.open_link, cloud.download, old = state["cl_old"]
        cd.prefs.set("pf_folder", old)
        w.open_paths([M("image.png")])

    @step(10, "dizi penceresine dönüş")
    def _():
        w.open_paths([ep(1)])

    @step(1500, "dizi penceresi: toplu yeniden adlandırma (açık bölüm dahil, altyazılar da)")
    def _():
        from kamug.series_dialog import SeriesDialog
        d = SeriesDialog(w, w.current)
        d.show()
        QApplication.processEvents()
        assert d.tabs.count() == 3 and d.tb_rename.rowCount() == 3
        d.ed_title.setText("Test Show")
        d._apply_rename()
        names = sorted(os.listdir(SERIES))
        assert "Test Show - S01E02.mp4" in names and "Test Show - S01E02.tr.srt" in names, names
        assert w.current.name == "Test Show - S01E02.mp4", w.current.name
        assert d.tb_rename.rowCount() == 0
        assert d.tb_subs.rowCount() == 3 and d.tb_intro.rowCount() == 3
        d.reject()
        state["dlg_ok"] = True

    @step(1500, "yeniden adlandırılan bölüm oynuyor, intro hatırlandı")
    def _():
        assert w.engine.is_playing(), "oynatılmıyor"
        assert w._intro and abs(w._intro[1] - 57500) < 1500, w._intro

    @step(10, "geliştirici konsolu: Shift+\" modu açar, \" açar / kapatır, yazı alanında yazılır, komutlar, geçmiş, tamamlama")
    def _():
        from PyQt6.QtCore import Qt as _Qt, QEvent
        from PyQt6.QtGui import QKeyEvent
        from PyQt6.QtWidgets import QLineEdit
        from kamug import cli
        con, keys = w.console, w.console_keys

        def key(shift=False, scan=41, k=_Qt.Key.Key_QuoteDbl, text='"'):
            mods = _Qt.KeyboardModifier.ShiftModifier if shift else _Qt.KeyboardModifier.NoModifier
            return QKeyEvent(QEvent.Type.KeyPress, k, mods, scan, 0, 0, text)

        def settle():
            for _ in range(40):
                QApplication.processEvents()
                if con._anim is None or con._anim.state() != con._anim.State.Running:
                    break
                time.sleep(0.01)
            QApplication.processEvents()

        prefs.data["dev_mode"] = False
        assert not keys.handle(key()) and not con.is_open()         # mod kapalı: " oynatıcıya gider
        assert not keys.handle(key(scan=40))                         # başka fiziksel tuş
        assert keys.handle(key(shift=True, k=_Qt.Key.Key_Eacute, text="é"))   # Shift+": mod açık + konsol
        settle()
        assert prefs.get("dev_mode") and con.is_open() and con.height() > 100, con.height()
        assert con.geometry().top() >= w.titlebar.geometry().bottom()        # başlık çubuğunun altında
        con.edit.setText("open ")
        con.edit.setFocus()
        QApplication.processEvents()
        if QApplication.focusWidget() is con.edit:
            assert not keys.handle(key())                            # komutun içinde " yazılır
            con.edit.clear()
            assert keys.handle(key())                                # boş satırda " kapatır
        else:
            con.close_panel()
        settle()
        assert not con.is_open() and not con.isVisible()
        assert keys.handle(key(scan=0))                              # yapay olay: tuş koduna bakılır
        settle()
        assert con.is_open()
        # komutlar: oynatıcı durumu, duraklat / oynat, sarma, liste, ses, hız, hata kırmızı
        code, out = con.execute("status")
        assert code == 0 and w.current.name in out, out
        assert con.execute("pause")[0] == 0
        assert not w.engine.is_playing()
        code, out = con.execute("seek 0:02")
        assert code == 0 and out.startswith("0:02"), out
        assert abs(w.engine.get_time() - 2000) < 1200, w.engine.get_time()
        assert cli.parse_time("+10", 5000) == 15000 and cli.parse_time("-9", 5000) == 0
        assert cli.parse_time("1:02:03") == 3723000
        code, out = con.execute("list")
        assert code == 0 and "▶" in out, out
        assert con.execute("vol 40") == (0, "40%") and w.engine.volume() == 40
        assert con.execute("speed 1.5") == (0, "1.5x")
        con.execute("speed 1")
        assert con.execute("yokboyle")[0] == 2
        assert con.execute("jump 999")[0] == 1
        assert con.execute("open \"kapanmamış")[0] == 1
        assert con.execute("pref volume") == (0, "40")
        assert con.execute("play")[0] == 0
        assert cli.run(None, ["status"])[0] == 1 and cli.run(None, ["version"])[0] == 0
        reply = cli.handle_request(w, '["status"]')                 # tek örnek sunucusunun cevabı
        assert b'"code": 0' in reply and reply.endswith(b"\n"), reply
        # python -m kamug.cli yolu: gerçek yerel soket, app.serve (ayrı sunucu adı: kurulu kamug'a gitmesin)
        import threading
        from PyQt6.QtNetwork import QLocalServer
        from kamug import app as kapp
        name = f"kamug-smoke-cli-{os.getpid()}"
        QLocalServer.removeServer(name)
        srv = QLocalServer()
        assert srv.listen(name)
        kapp.serve(srv, w)
        box = {}
        th = threading.Thread(target=lambda: box.update(r=cli.send(["vol"], name=name)))
        th.start()
        t0 = time.time()
        while th.is_alive() and time.time() - t0 < 6:
            QApplication.processEvents()
            time.sleep(0.005)
        srv.close()
        assert box.get("r") == (0, "40%"), box
        if "--shots" in sys.argv:
            shots = sys.argv[sys.argv.index("--shots") + 1]
            os.makedirs(shots, exist_ok=True)
            con.execute("help")
            QApplication.processEvents()
            w.grab().save(os.path.join(shots, "console.png"))
        con.execute("clear")
        assert con.output_text() == ""
        # tamamlama + geçmiş
        con.edit.setText("sta")
        con._complete()
        assert con.edit.text() == "status "
        con.edit.setText("theme gra")
        con._complete()
        assert con.edit.text() == "theme graphite "
        con.edit.setText("status")
        con._submit()
        assert prefs.get("console_history")[-1] == "status"
        con.edit.setText("")
        con.eventFilter(con.edit, QKeyEvent(QEvent.Type.KeyPress, _Qt.Key.Key_Up, _Qt.KeyboardModifier.NoModifier))
        assert con.edit.text() == "status"
        con.execute("exit")
        settle()
        assert not con.is_open()
        # yazı alanındayken " normal yazılır (konsol kapalı, mod açık)
        le = QLineEdit(w.main_col)
        le.show()
        le.setFocus()
        QApplication.processEvents()
        if QApplication.focusWidget() is le:
            assert not keys.handle(key())
        le.deleteLater()
        assert keys.handle(key(shift=True))                          # Shift+" modu kapatır
        settle()
        assert not prefs.get("dev_mode") and not con.is_open()

    @step(10, "Windows 11 (Fluent) varsayılanı, akıcı yakınlaştırma ve Mac/YouTube geçişi")
    def _():
        from kamug.theme import theme as th, mac_style, fluent_style, current_variant, media_bg
        tb = w.titlebar
        # Varsayılan: Windows 11 (Fluent) + Mica koyu (#202020), üstte dosya adı, altta durum/yakınlaştırma çubuğu
        assert fluent_style() and current_variant() == "mica" and media_bg() == "#202020"
        assert tb.height() == 48 and tb.lbl_filename.isVisible() and tb.fluent_bar.isVisible()
        assert w.statusbar.isVisible() and w.statusbar.height() == w.statusbar.FLUENT_HEIGHT
        assert not w.info.isVisible()
        # Akıcı yakınlaştırma: hedef ölçeğe yumuşakça yaklaşır
        w.open_paths([M("image.png")])
        app.processEvents()
        s0 = w.viewer.scale()
        w.viewer.zoom_by(1.5, smooth=True)
        assert w.viewer._zoom_timer.isActive() or w.viewer.scale() > s0
        for _ in range(40):
            w.viewer._zoom_step()
        assert abs(w.viewer.scale() - s0 * 1.5) < 0.02
        w.viewer.fit()
        # Mac görünümü
        prefs.set("ui_style", "mac")
        th.apply()
        w._apply_layout()
        app.processEvents()
        assert mac_style() and tb.height() == 46 and not tb.lights.isVisible() and tb.btn_close.isVisible()
        assert w.statusbar.isVisible() and w.statusbar.texts()[1], w.statusbar.texts()
        prefs.set("window_buttons", "mac")
        tb.apply_style()
        assert tb.lights.isVisible() and not tb.btn_close.isVisible()
        d = dialogs.PreferencesDialog(w, "appearance")
        assert d.cmb_wb.isEnabled() and d.cmb_style.currentData() == "mac"
        d.close()
        prefs.set("status_bar", False)
        w._apply_layout()
        assert not w.statusbar.isVisible()
        # YouTube görünümü
        for k, v in (("ui_style", "youtube"), ("window_buttons", "windows"), ("status_bar", True)):
            prefs.set(k, v)
        th.apply()
        w._apply_layout()
        tb.apply_style()
        assert tb.height() == tb.HEIGHT and tb.btn_close.isVisible() and not w.statusbar.isVisible()
        # Varsayılan Fluent'e geri dön
        prefs.set("ui_style", "fluent")
        th.apply()
        w._apply_layout()
        tb.apply_style()
        assert fluent_style() and tb.height() == 48 and w.statusbar.isVisible()

    @step(10, "güncelleme: yeni sürüm bulununca başlık çubuğunda düğme, pencere; kaynaktan çalışırken kapalı")
    def _():
        from kamug import updater
        from kamug.update_dialog import UpdateDialog
        tb = w.titlebar
        assert not updater.enabled() and not tb.btn_update.isVisible()        # kaynaktan: denetim yok
        info = updater.parse_release({"tag_name": "v99.0", "body": "- yeni", "html_url": "https://x/r", "assets": [
            {"name": "kamug-setup-99.0.exe", "size": 5, "browser_download_url": "https://x/s.exe"}]})
        w.updater.info = info
        w.updater.found.emit(info)
        app.processEvents()
        assert tb.btn_update.isVisible() and "99.0" in tb.btn_update.toolTip()
        from kamug.i18n import t
        pd = dialogs.PreferencesDialog(w, "about")     # Künye: sürümün yanında denetle + Güncelle
        assert not pd.btn_upd_go.isHidden() and "99.0" in pd.lbl_update.text()
        pd._check_update()                             # kaynaktan çalışıyor: denetlemez, söyler
        assert pd.lbl_update.text() == t("up_source")
        pd.close()
        d = UpdateDialog(w, info)
        assert d.asset is None                    # kurulum klasöründen çalışmıyor: indirme sayfası önerilir
        d._skip()
        assert prefs.get("update_skip") == "99.0" and not tb.btn_update.isVisible()
        prefs.set("update_skip", "")

    @step(10, "arka planda hazır bekleme: kapatınca gizlenir, uyanınca dosya açılır, tepsi simgesi")
    def _():
        from kamug import background
        from PyQt6.QtWidgets import QSystemTrayIcon
        assert not background.enabled()                               # varsayılan kapalı
        assert background.autostart_command().endswith(background.ARG)
        prefs.data["background_ready"] = True
        try:
            w.tray.update()
            if QSystemTrayIcon.isSystemTrayAvailable():
                assert w.tray.icon is not None
            w.close()                                                 # kapanmaz, gizlenir
            QApplication.processEvents()
            assert w._hibernating and not w.isVisible() and w.current is None
            assert not w.ui_timer.isActive()
            w.wake()
            w.open_paths([M("image.png")])
            QApplication.processEvents()
            assert w.isVisible() and not w._hibernating and w.ui_timer.isActive()
            assert w.current is not None and os.path.normcase(w.current.path) == os.path.normcase(M("image.png"))
        finally:
            prefs.data["background_ready"] = False
            w.tray.update()
        assert w.tray.icon is None

    @step(10, "yazdırma penceresi: görsel, PDF, DOCX önizleme ve PDF'e aktarım")
    def _():
        import zipfile
        import pypdfium2 as pdfium
        from kamug.print_dialog import PrintDialog, can_print, parse_page_range, PDF_VIRTUAL_ID
        assert parse_page_range("1-3, 5", 6) == [0, 1, 2, 4]
        assert parse_page_range("0-2", 5) is None
        assert can_print(M("image.png")) and not can_print(M("video.mp4"))
        # Görsel yazdırma -> PDF
        d1 = PrintDialog(M("image.png"), w)
        assert d1.seg_orient.value() == "landscape"
        out_img = M("print_img.pdf")
        d1.export_to_printer(PDF_VIRTUAL_ID, out_img)
        d1.close()
        assert os.path.getsize(out_img) > 500
        # PDF yazdırma (önceki çıktıyı girdi olarak kullan)
        d2 = PrintDialog(out_img, w)
        assert d2._source.page_count() == 1
        d2.seg_color.set_value("gray", emit=True)
        out_pdf = M("print_pdf.pdf")
        d2.export_to_printer(PDF_VIRTUAL_ID, out_pdf)
        d2.close()
        with pdfium.PdfDocument(out_pdf) as pd:
            assert len(pd) == 1
        # DOCX yazdırma
        docx_p = M("print_sample.docx")
        with zipfile.ZipFile(docx_p, "w") as zf:
            zf.writestr("word/document.xml",
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                        '<w:body><w:p><w:r><w:t>Merhaba kamug yazdırma testi</w:t></w:r></w:p></w:body></w:document>')
        d3 = PrintDialog(docx_p, w)
        out_doc = M("print_doc.pdf")
        d3.export_to_printer(PDF_VIRTUAL_ID, out_doc)
        d3.close()
        with pdfium.PdfDocument(out_doc) as pd:
            assert len(pd) >= 1

    GL_STEPS ={"3D model çiziliyor (OpenGL)", "3D: ölçü kutusu ve saydam PNG", "3D: 1-9 kısayolları ve kesit"}

    def run(i=0):
        if i >= len(steps):
            w.close()
            done()
            return
        d, name, fn = steps[i]
        if hidden and name in GL_STEPS:   # ekran dışındaki pencerede OpenGL hiç çizmiyor
            results.append((True, "arayüz: " + name + " — atlandı (ekran dışı; --show ile denetlenir)", 0, ""))
            QTimer.singleShot(0, lambda: run(i + 1))
            return

        def go():
            t0 = time.perf_counter()
            try:
                fn()
                results.append((True, "arayüz: " + name, int((time.perf_counter() - t0) * 1000), ""))
            except Exception:
                results.append((False, "arayüz: " + name, 0, traceback.format_exc(limit=3)))
            run(i + 1)
        QTimer.singleShot(d, go)
    QTimer.singleShot(500, run)


def finish():
    ok = sum(1 for r in results if r[0])
    for passed, name, ms, err in results:
        print(("  OK  " if passed else " FAIL ") + f"{name}" + (f"  ({ms} ms)" if passed else ""))
        if err:
            print("       " + err.strip().replace("\n", "\n       "))
    print(f"\n{ok}/{len(results)} başarılı")
    shutil.rmtree(TMP, ignore_errors=True)
    sys.stdout.flush()
    os._exit(0 if ok == len(results) else 1)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if "--no-gui" in sys.argv:
        finish()
    QTimer.singleShot(90000, lambda: (results.append((False, "zaman aşımı", 0, "")), finish()))
    gui_tests(finish)
    app.exec()
