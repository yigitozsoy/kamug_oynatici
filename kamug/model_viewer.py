"""3D model görüntüleyici (OpenGL).

Sol sürükle: döndür · Sağ / orta sürükle veya Shift+sol: kaydır · Tekerlek: yakınlaştır.
Ana pencerede ImageViewer ile aynı sinyalleri verir; böylece alttaki kontrol çubuğu ortak kullanılır.
"""
import math
import time

import numpy as np
from PyQt6.QtCore import Qt, QEvent, QPoint, QPointF, QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import QMatrix4x4, QSurfaceFormat, QVector3D, QPainter, QFont, QColor, QPen, QImage, QGuiApplication
from PyQt6.QtOpenGL import (QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram, QOpenGLTexture,
                            QOpenGLVersionFunctionsFactory, QOpenGLVersionProfile,
                            QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat)
from PyQt6.QtOpenGL import QOpenGLWindow
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout

from .theme import qcolor

GL_FLOAT = 0x1406
GL_TRIANGLES, GL_LINES = 0x0004, 0x0001
GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT = 0x4000, 0x0100
GL_DEPTH_TEST, GL_BLEND, GL_MULTISAMPLE, GL_POLYGON_OFFSET_FILL = 0x0B71, 0x0BE2, 0x809D, 0x8037
GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA = 0x0302, 0x0303
GL_FRONT_AND_BACK, GL_LINE, GL_FILL = 0x0408, 0x1B01, 0x1B02
GL_LEQUAL = 0x0203

VERT = """
#version 120
attribute vec3 a_pos;
attribute vec3 a_nrm;
attribute vec3 a_col;
attribute vec2 a_uv;
uniform mat4 u_mvp;
uniform mat4 u_mv;
uniform mat4 u_m;
varying vec3 v_n;
varying vec3 v_c;
varying vec2 v_uv;
varying vec3 v_p;
varying vec3 v_w;
void main() {
    v_w = (u_m * vec4(a_pos, 1.0)).xyz;
    v_n = (u_mv * vec4(a_nrm, 0.0)).xyz;
    v_p = (u_mv * vec4(a_pos, 1.0)).xyz;
    v_c = a_col;
    v_uv = a_uv;
    gl_Position = u_mvp * vec4(a_pos, 1.0);
}
"""

FRAG = """
#version 120
uniform vec4 u_color;
uniform int u_usecol;
uniform int u_usetex;
uniform int u_usenrm;
uniform int u_usemr;
uniform int u_useem;
uniform int u_useao;
uniform float u_metal;
uniform float u_rough;
uniform float u_nrmscale;
uniform vec3 u_emissive;
uniform int u_flat;
uniform sampler2D u_tex;
uniform sampler2D u_nrmtex;
uniform sampler2D u_mrtex;
uniform sampler2D u_emtex;
uniform sampler2D u_aotex;
uniform int u_clipon;
uniform vec4 u_clip;                       // kesit düzlemi: normal (xyz) ve konum (w), model dönüşünden sonra
varying vec3 v_n;
varying vec3 v_c;
varying vec2 v_uv;
varying vec3 v_p;
varying vec3 v_w;
vec3 perturbNormal(vec3 N, vec3 p, vec2 uv) {
    vec3 dp1 = dFdx(p);
    vec3 dp2 = dFdy(p);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N);
    vec3 dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float invmax = inversesqrt(max(dot(T, T), dot(B, B)) + 1e-8);
    vec3 mapN = texture2D(u_nrmtex, uv).xyz * 2.0 - 1.0;
    mapN.xy *= u_nrmscale;
    return normalize(T * (mapN.x * invmax) + B * (mapN.y * invmax) + N * mapN.z);
}
void main() {
    if (u_clipon == 1 && dot(v_w, u_clip.xyz) > u_clip.w) discard;
    if (u_flat == 1) { gl_FragColor = u_color; return; }
    vec4 base = u_color;
    if (u_usecol == 1) base.rgb *= v_c;
    if (u_usetex == 1) base *= texture2D(u_tex, v_uv);
    // kesitte kesikten görünen iç yüzler (arka yüzler) düz koyu renkle: dolu kesit yüzeyi gibi görünür
    if (u_clipon == 1 && !gl_FrontFacing) { gl_FragColor = vec4(base.rgb * 0.5, 1.0); return; }
    vec3 n = normalize(v_n);
    vec3 V = normalize(-v_p);
    if (dot(n, V) < 0.0) n = -n;          // iki yüzlü: ters normalli ağlar da aydınlık görünür
    if (u_usenrm == 1) n = perturbNormal(n, v_p, v_uv);
    float metal = clamp(u_metal, 0.0, 1.0);
    float rough = clamp(u_rough, 0.06, 1.0);
    if (u_usemr == 1) {
        vec4 mr = texture2D(u_mrtex, v_uv);
        rough = clamp(rough * mr.g, 0.06, 1.0);
        metal = clamp(metal * mr.b, 0.0, 1.0);
    }
    float ao = (u_useao == 1) ? texture2D(u_aotex, v_uv).r : 1.0;
    vec3 L1 = normalize(vec3(0.45, 0.65, 0.75));
    vec3 L2 = normalize(vec3(-0.7, 0.15, 0.35));
    float hemi = mix(0.26, 0.42, n.y * 0.5 + 0.5);
    float d1 = max(dot(n, L1), 0.0);
    float d2 = max(dot(n, L2), 0.0);
    float dv = max(dot(n, V), 0.0);
    float diff = (0.45 * d1 + 0.16 * d2 + 0.30 * dv) * (1.0 - metal * 0.75);
    float shininess = mix(160.0, 6.0, rough * rough);
    float s1 = pow(max(dot(n, normalize(L1 + V)), 0.0), shininess);
    float s2 = pow(max(dot(n, normalize(L2 + V)), 0.0), shininess * 0.6);
    vec3 F0 = mix(vec3(0.04), base.rgb, metal);
    float fres = pow(1.0 - dv, 4.0);
    vec3 F = F0 + (1.0 - F0) * fres;
    float specScale = mix(0.65, 0.12, rough);
    vec3 spec = F * (s1 * 0.9 + s2 * 0.35) * specScale;
    vec3 R = reflect(-V, n);
    vec3 env = mix(vec3(0.22), vec3(0.55), R.y * 0.5 + 0.5) * F * (1.0 - rough * 0.75) * (0.25 + 0.75 * metal);
    vec3 em = u_emissive;
    if (u_useem == 1) em *= texture2D(u_emtex, v_uv).rgb;
    vec3 lit = base.rgb * (hemi * ao + diff) + spec + env * ao + em;
    gl_FragColor = vec4(lit, base.a);
}
"""


class ModelViewer(QWidget):
    """3D görüntüleyicinin pencere içindeki yeri.

    Çizim QOpenGLWidget ile değil, kendi küçük yerel (native) penceresinde (QOpenGLWindow) yapılır. QOpenGLWidget
    ana pencereye ilk kez eklenince Qt bütün pencereyi OpenGL'li olarak YENİDEN OLUŞTURUYOR: pencere kapanıp
    açılıyor, VLC'nin çizdiği yer kayboluyor (videoya dönünce yalnızca ses), Snap stilleri gidiyordu. Ana pencereyi
    baştan OpenGL'li yapmak da açılışa ~0,7 sn ekliyordu. Video da aynı şekilde kendi yerel penceresinde çiziliyor.
    Dışarıya `_GLView`'in tüm yöntem ve sinyalleri aynen açılır.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.gl = _GLView()
        c = QWidget.createWindowContainer(self.gl, self)
        c.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)   # başlık çubuğu sürüklenebilir kalsın
        c.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        c.setMinimumSize(80, 60)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(c)
        self.container = c
        QApplication.instance().aboutToQuit.connect(self.gl.release_gl)

    def changeEvent(self, e):
        # tema değişince (uygulama stil sayfası) arka plan rengi yeniden çizilsin
        if e.type() in (QEvent.Type.StyleChange, QEvent.Type.PaletteChange):
            self.gl.update()
        super().changeEvent(e)

    def __getattr__(self, name):
        gl = self.__dict__.get("gl")
        if gl is None:
            raise AttributeError(name)
        return getattr(gl, name)


class _GLView(QOpenGLWindow):
    zoom_changed = pyqtSignal(float)
    mouse_moved = pyqtSignal()
    double_clicked = pyqtSignal()
    context_requested = pyqtSignal(QPoint)
    autorotate_changed = pyqtSignal(bool)
    section_changed = pyqtSignal()

    FOV = 38.0
    DEF_YAW, DEF_PITCH = -35.0, 22.0
    # zemine yatırılacak yüzler: (eksen, derece) — sırasıyla alt, ön, üst, arka, sağ, sol yüz aşağı
    FACES = ((None, 0), ("x", 90), ("x", 180), ("x", -90), ("z", 90), ("z", -90))
    SECTION_AXES = ("y", "x", "z")      # kesit sırası: yükseklik (katman), genişlik, derinlik
    VIEWS = {"front": (0.0, 0.0), "side": (-90.0, 0.0), "top": (0.0, 90.0)}

    def __init__(self):
        super().__init__()
        fmt = QSurfaceFormat()
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        # tıklayınca odağı ana pencereden almasın (kısayollar çalışmaya devam etsin)
        self.setFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        self.model = None
        self._pending = None          # GL hazır olmadan gelen model
        self._gpu = []                # [(part, {attr: QOpenGLBuffer}, {slot: QOpenGLTexture}, count)]
        self._tex_pool = []           # benzersiz QOpenGLTexture nesneleri (paylaşılan dokular tek kez yüklenir)
        self._grid = None             # (buffer, count)
        self._grid_dirty = False
        self._gl = None
        self._prog = None
        self._gl_error = ""
        self.wireframe = False
        self.show_grid = True
        self.show_dims = False
        self.show_textures = True
        self._transparent = False     # saydam PNG için ekran dışı çizim
        self._offscreen = False       # image(): FBO'ya çiziliyor
        self.autorotate = False
        self._rot = QMatrix4x4()      # kullanıcının "çevir" dönüşleri
        self._face = 0                # FACES içinde zemine yatırılan yüz
        self.section = None           # kesit ekseni ("x" / "y" / "z") ya da None
        self.section_pos = 0.5        # kesitin model boyunca yeri (0..1)
        self.reset_view(emit=False)
        self._drag = None
        self._press = None
        self._moved = False
        self._spin = QTimer(self)
        self._spin.setInterval(16)
        self._spin.timeout.connect(self._spin_tick)
        self._last_spin = 0.0
        self._anim_idx = 0
        self._anim_playing = False
        self._anim_t = 0.0
        self._anim_last = 0.0
        self._anim_mats = {}
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._anim_tick)

    # ------------------------------------------------------------------ dış arayüz
    def set_model(self, model):
        self.model = model
        self._rot = QMatrix4x4()
        self._face = 0
        self.section = None
        self.section_pos = 0.5
        self._pending = model
        self._anim_idx = 0
        self._anim_t = 0.0
        self._anim_mats = {}
        self.set_anim_playing(bool(getattr(model, "animations", None)))
        self.reset_view(emit=True)
        self.update()

    def clear(self):
        self.set_anim_playing(False)
        self.model = None
        self._pending = None
        self._anim_mats = {}
        if self._gl is not None:
            self.makeCurrent()
            self._free()
            self.doneCurrent()
        self.update()

    def has_animations(self):
        return bool(self.model and getattr(self.model, "animations", None))

    def set_anim_index(self, idx):
        if not self.has_animations():
            return
        if idx is None or idx < 0 or idx >= len(self.model.animations):
            self.set_anim_playing(False)
            self._anim_mats = {}
            self.update()
            return
        self._anim_idx = int(idx)
        self._anim_t = 0.0
        self.set_anim_playing(True)

    def set_anim_playing(self, on):
        on = bool(on) and self.has_animations()
        self._anim_playing = on
        if on:
            self._anim_last = time.perf_counter()
            self._eval_anim(self._anim_t)
            self._anim_timer.start()
        else:
            self._anim_timer.stop()
        self.update()

    def _anim_tick(self):
        if not self._anim_playing or not self.has_animations():
            self._anim_timer.stop()
            return
        now = time.perf_counter()
        dt = min(0.1, now - self._anim_last)
        self._anim_last = now
        an = self.model.animations[self._anim_idx]
        dur = max(1e-4, float(an["duration"]))
        self._anim_t = (self._anim_t + dt) % dur
        self._eval_anim(self._anim_t)
        self.update()

    def _eval_anim(self, t_sec):
        m = self.model
        if not m or not m._anim_nodes or not m.animations:
            self._anim_mats = {}
            return
        from .model_io import _quat_mat
        an = m.animations[self._anim_idx]
        nodes = m._anim_nodes
        trs = [{"t": nd["t"].copy(), "r": nd["r"].copy(), "s": nd["s"].copy(), "m": nd["m"]} for nd in nodes]
        for ch in an["channels"]:
            ni = ch["node"]
            if ni >= len(trs):
                continue
            times = ch["times"]
            vals = ch["values"]
            interp = ch["interp"]
            if t_sec <= times[0]:
                i0, i1, alpha = 0, 0, 0.0
            elif t_sec >= times[-1]:
                i0, i1, alpha = len(times) - 1, len(times) - 1, 0.0
            else:
                i1 = int(np.searchsorted(times, t_sec, side="right"))
                i0 = max(0, i1 - 1)
                i1 = min(len(times) - 1, i1)
                span = times[i1] - times[i0]
                alpha = (t_sec - times[i0]) / span if span > 1e-9 else 0.0
            stride = 3 if interp == "CUBICSPLINE" else 1
            v0 = vals[i0 * stride + (1 if stride == 3 else 0)]
            v1 = vals[i1 * stride + (1 if stride == 3 else 0)]
            if interp == "STEP" or i0 == i1:
                v = v0
            elif ch["path"] == "rotation":
                q0 = v0 / (np.linalg.norm(v0) or 1.0)
                q1 = v1 / (np.linalg.norm(v1) or 1.0)
                dot = float(np.dot(q0, q1))
                if dot < 0.0:
                    q1, dot = -q1, -dot
                if dot > 0.9995:
                    v = q0 + alpha * (q1 - q0)
                else:
                    th = math.acos(min(1.0, dot))
                    s = math.sin(th)
                    v = (math.sin((1.0 - alpha) * th) * q0 + math.sin(alpha * th) * q1) / s
                v = v / (np.linalg.norm(v) or 1.0)
            else:
                v = v0 + alpha * (v1 - v0)
            k = {"translation": "t", "rotation": "r", "scale": "s"}[ch["path"]]
            trs[ni][k] = v[:len(trs[ni][k])]
            trs[ni]["m"] = None

        local = []
        for x in trs:
            if x["m"] is not None:
                local.append(x["m"])
            else:
                T = np.eye(4)
                T[:3, 3] = x["t"]
                Rm = _quat_mat(x["r"])
                S = np.diag([x["s"][0], x["s"][1], x["s"][2], 1.0])
                local.append(T @ Rm @ S)
        world = [None] * len(nodes)

        def get_world(i, depth=0):
            if world[i] is not None:
                return world[i]
            p = nodes[i]["parent"]
            if p < 0 or p >= len(nodes) or depth > 64:
                world[i] = local[i]
            else:
                world[i] = get_world(p, depth + 1) @ local[i]
            return world[i]

        c = m.center.astype(np.float64)
        Tc = np.eye(4); Tc[:3, 3] = c
        Tci = np.eye(4); Tci[:3, 3] = -c
        mats = {}
        for ni, rinv in (m._anim_rest_inv or {}).items():
            if ni < len(nodes):
                D = Tci @ get_world(ni) @ rinv @ Tc
                mats[ni] = QMatrix4x4(*D.reshape(-1).astype(float).tolist())
        self._anim_mats = mats

    def reset_view(self, emit=True):
        self.yaw, self.pitch = self.DEF_YAW, self.DEF_PITCH
        self.pan = QVector3D(0, 0, 0)
        self.dist = self._fit_dist()
        if emit:
            self.zoom_changed.emit(self.zoom_pct())
        self.update()

    def zoom_pct(self):
        return 100.0 * self._fit_dist() / max(1e-9, self.dist)

    def zoom_by(self, factor):
        self.dist = max(self._fit_dist() * 0.02, min(self._fit_dist() * 20, self.dist / factor))
        self.zoom_changed.emit(self.zoom_pct())
        self.update()

    def rotate_model(self, axis="x", deg=90):
        r = QMatrix4x4()
        r.rotate(deg, *( (1, 0, 0) if axis == "x" else (0, 0, 1) if axis == "z" else (0, 1, 0)))
        self._rot = r * self._rot
        self._grid_dirty = True
        self.update()

    def lay_next_face(self, step=1):
        """Modeli sıradaki yüzü zemine gelecek şekilde yatırır (6 yüz). Yüz numarasını (1-6) döndürür."""
        self._face = (self._face + step) % len(self.FACES)
        axis, deg = self.FACES[self._face]
        r = QMatrix4x4()
        if axis is not None:
            r.rotate(deg, *((1, 0, 0) if axis == "x" else (0, 0, 1)))
        self._rot = r
        self._grid_dirty = True
        self.update()
        return self._face + 1

    def cycle_section(self):
        """Kesiti sırayla açar: yükseklik → genişlik → derinlik → kapalı. Yeni ekseni döndürür."""
        order = (None,) + self.SECTION_AXES
        self.section = order[(order.index(self.section) + 1) % len(order)]
        self.section_pos = 0.5
        self.update()
        return self.section

    def move_section(self, delta):
        """Kesit düzlemini kaydırır (delta: modelin boyunun oranı). Yeni konumu (0..1) döndürür."""
        if self.section is None:
            return None
        self.section_pos = max(0.0, min(1.0, self.section_pos + delta))
        self.update()
        self.section_changed.emit()
        return self.section_pos

    def _section_plane(self):
        """(normal, d): dot(p, normal) > d olan kısım kesilip atılır."""
        i = "xyz".index(self.section)
        lo, hi = self._rotated_bounds()
        n = [0.0, 0.0, 0.0]
        n[i] = 1.0
        span = hi[i] - lo[i]
        # uçlarda yüzeyle çakışıp titremesin diye düzlem çok az içeride
        return n, float(lo[i] + span * (1e-4 + self.section_pos * (1 - 2e-4)))

    def set_view(self, name):
        """Hazır bakış açısı: front / side / top."""
        self.yaw, self.pitch = self.VIEWS[name]
        self.pan = QVector3D(0, 0, 0)
        self.set_autorotate(False)
        self.update()

    def set_wireframe(self, on):
        self.wireframe = bool(on)
        self.update()

    def set_grid(self, on):
        self.show_grid = bool(on)
        self.update()

    def set_dims(self, on):
        self.show_dims = bool(on)
        self.update()

    def set_textures(self, on):
        self.show_textures = bool(on)
        self.update()

    def set_autorotate(self, on):
        on = bool(on)
        if on == self.autorotate:
            return
        self.autorotate = on
        if on:
            self._last_spin = time.perf_counter()
            self._spin.start()
        else:
            self._spin.stop()
        self.autorotate_changed.emit(on)

    def image(self, transparent=False, scale=2):
        """Görünen karenin resmi (kopyala / kaydet). Her zaman ekran dışında yeniden çizilir (ekrandaki son kare
        henüz güncellenmemiş olabilir).

        transparent=True: arka plan ve ızgara olmadan, `scale` kat çözünürlükte çizilir ve model çevresindeki
        boşluk kırpılır (saydam PNG).
        """
        if self._gl is None or not self.isExposed():
            return self.grabFramebuffer()
        dpr = self.devicePixelRatio()
        k = dpr * (scale if transparent else 1)
        w = max(1, int(self.width() * k))
        h = max(1, int(self.height() * k))
        self.makeCurrent()
        try:
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
            fmt.setSamples(4)
            fbo = QOpenGLFramebufferObject(w, h, fmt)
            if not fbo.isValid():
                return self.grabFramebuffer()
            fbo.bind()
            self._gl.glViewport(0, 0, w, h)
            self._offscreen = True
            self._transparent = transparent
            try:
                self.paintGL()
            finally:
                self._offscreen = False
                self._transparent = False
                fbo.release()
            img = fbo.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
            fbo = None
        finally:
            self.doneCurrent()
        if self.show_dims and self.model is not None:
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.scale(w / max(1, self.width()), h / max(1, self.height()))
            # saydam PNG'de zemin bilinmiyor: her zeminde görünen gri
            self._paint_dims(p, self.width(), self.height(),
                             dark=None if transparent else qcolor("bg").lightness() < 128)
            p.end()
        if not transparent:
            return img.convertToFormat(QImage.Format.Format_RGB32)
        return _crop_alpha(img) if self.model is not None else img

    # ------------------------------------------------------------------ yardımcılar
    def _fit_dist(self):
        r = self.model.radius if self.model is not None else 1.0
        return r / math.sin(math.radians(self.FOV / 2)) * 1.08

    def _rotated_bounds(self):
        m = self.model
        c = m.center
        pts = []
        for x in (m.bmin[0], m.bmax[0]):
            for y in (m.bmin[1], m.bmax[1]):
                for z in (m.bmin[2], m.bmax[2]):
                    v = self._rot.map(QVector3D(float(x - c[0]), float(y - c[1]), float(z - c[2])))
                    pts.append((v.x(), v.y(), v.z()))
        a = np.array(pts)
        return a.min(axis=0), a.max(axis=0)

    def _spin_tick(self):
        now = time.perf_counter()
        dt = min(0.1, now - self._last_spin)
        self._last_spin = now
        self.yaw = (self.yaw + 30.0 * dt) % 360.0
        self.update()

    # ------------------------------------------------------------------ OpenGL
    def initializeGL(self):
        try:
            prof = QOpenGLVersionProfile()
            prof.setVersion(2, 1)
            self._gl = QOpenGLVersionFunctionsFactory.get(prof, self.context())
            if self._gl is None:
                raise RuntimeError("OpenGL 2.1")
            self._gl.initializeOpenGLFunctions()
            p = QOpenGLShaderProgram(self)
            ok = p.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, VERT)
            ok = ok and p.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAG)
            p.bindAttributeLocation("a_pos", 0)
            p.bindAttributeLocation("a_nrm", 1)
            p.bindAttributeLocation("a_col", 2)
            p.bindAttributeLocation("a_uv", 3)
            if not ok or not p.link():
                raise RuntimeError(p.log() or "shader")
            self._prog = p
        except Exception as e:  # sürücü / donanım sorunu
            self._gl = None
            self._gl_error = str(e)
        self.context().aboutToBeDestroyed.connect(self._on_ctx_destroy)
        if self.model is not None:
            self._pending = self.model

    def _on_ctx_destroy(self):
        self.makeCurrent()
        self._free()
        self.doneCurrent()
        self._pending = self.model

    def release_gl(self):
        """Uygulama kapanırken GL kaynaklarını bağlam hâlâ yaşarken bırak; yoksa Python nesneleri sonradan
        yok edilirken sürücü içinde çökme olabiliyor (0xC0000409)."""
        if self._gl is None or self.context() is None:
            return
        try:
            self.context().aboutToBeDestroyed.disconnect(self._on_ctx_destroy)
        except (TypeError, RuntimeError):
            pass
        self.makeCurrent()
        try:
            self._free()
            if self._prog is not None:
                self._prog.removeAllShaders()
                self._prog.deleteLater()
                self._prog = None
        finally:
            self.doneCurrent()
        self._gl = None
        self._pending = self.model

    def _free(self):
        for part, bufs, texs, n in self._gpu:
            for b in bufs.values():
                b.destroy()
        for tx in self._tex_pool:
            tx.destroy()
        self._gpu = []
        self._tex_pool = []
        if self._grid is not None:
            self._grid[0].destroy()
            self._grid = None

    @staticmethod
    def _vbo(arr):
        b = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        b.create()
        b.bind()
        data = np.ascontiguousarray(arr, dtype=np.float32).tobytes()
        b.allocate(data, len(data))
        b.release()
        return b

    @staticmethod
    def _make_tex(qimg):
        tex = QOpenGLTexture(qimg.flipped(Qt.Orientation.Vertical))
        tex.setMinificationFilter(QOpenGLTexture.Filter.LinearMipMapLinear)
        tex.setMagnificationFilter(QOpenGLTexture.Filter.Linear)
        tex.setWrapMode(QOpenGLTexture.WrapMode.Repeat)
        return tex

    def _upload(self, model):
        self._free()
        # Aynı QImage'i paylaşan parçalar (ör. 50 parçalık tek dokulu GLB) GPU'ya tek kez yüklenir
        cache = {}
        for part in model.parts:
            bufs = {0: self._vbo(part.pos - model.center), 1: self._vbo(part.nrm)}
            if part.col is not None:
                bufs[2] = self._vbo(part.col)
            texs = {}
            if part.uv is not None:
                for slot, img in ((0, part.texture), (1, part.normal_tex), (2, part.mr_tex),
                                  (3, part.emissive_tex), (4, part.ao_tex)):
                    if img is not None:
                        key = id(img)
                        tx = cache.get(key)
                        if tx is None:
                            tx = self._make_tex(img)
                            cache[key] = tx
                            self._tex_pool.append(tx)
                        texs[slot] = tx
                if texs:
                    bufs[3] = self._vbo(part.uv)
            self._gpu.append((part, bufs, texs, len(part.pos)))
        self._grid = self._make_grid()

    def _make_grid(self):
        if self.model is None:
            return None
        lo, hi = self._rotated_bounds()
        span = max(hi[0] - lo[0], hi[2] - lo[2], 1e-6) * 1.6
        step = 10 ** math.floor(math.log10(span / 10.0))
        for m in (1, 2, 5, 10):
            if span / (step * m) <= 24:
                step *= m
                break
        n = int(math.ceil(span / step / 2))
        cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
        cx, cz = round(cx / step) * step, round(cz / step) * step
        y = lo[1] - 1e-4 * span
        e = n * step
        lines = []
        for i in range(-n, n + 1):
            lines += [(cx + i * step, y, cz - e), (cx + i * step, y, cz + e),
                      (cx - e, y, cz + i * step), (cx + e, y, cz + i * step)]
        if self._grid is not None:
            self._grid[0].destroy()
        return (self._vbo(np.array(lines)), len(lines))

    def resizeGL(self, w, h):
        pass

    def _matrices(self):
        w, h = max(1, self.width()), max(1, self.height())
        proj = QMatrix4x4()
        near = max(self.dist * 0.01, 1e-5)
        proj.perspective(self.FOV, w / h, near, self.dist * 10 + (self.model.radius * 4 if self.model else 10))
        view = QMatrix4x4()
        view.translate(self.pan)
        view.translate(0, 0, -self.dist)
        view.rotate(self.pitch, 1, 0, 0)
        view.rotate(self.yaw, 0, 1, 0)
        return proj, view

    def paintGL(self):
        from .theme import media_bg
        gl = self._gl
        bg = qcolor(media_bg())
        if gl is None:
            p = QPainter(self)
            p.fillRect(QRectF(0, 0, self.width(), self.height()), bg)
            p.setPen(qcolor("text2"))
            f = QFont(QGuiApplication.font())
            f.setPixelSize(14)
            p.setFont(f)
            from .i18n import t
            p.drawText(QRectF(0, 0, self.width(), self.height()), Qt.AlignmentFlag.AlignCenter, t("m_no_gl"))
            p.end()
            return
        if not self._offscreen:   # ekran dışı çizimde görüntü alanını image() ayarlar
            dpr = self.devicePixelRatio()
            gl.glViewport(0, 0, max(1, int(self.width() * dpr)), max(1, int(self.height() * dpr)))
        if self._transparent:
            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
        else:
            gl.glClearColor(bg.redF(), bg.greenF(), bg.blueF(), 1.0)
        gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self._pending is not None:
            m, self._pending = self._pending, None
            try:
                self._upload(m)
            except Exception as e:
                self._gl_error = str(e)
                self._free()
        if not self._gpu:
            return
        if self._grid_dirty:
            self._grid_dirty = False
            self._grid = self._make_grid()
        gl.glEnable(GL_DEPTH_TEST)
        gl.glDepthFunc(GL_LEQUAL)
        gl.glEnable(GL_MULTISAMPLE)
        gl.glEnable(GL_BLEND)
        gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        proj, view = self._matrices()
        mv = view * self._rot
        mvp = proj * mv
        p = self._prog
        p.bind()
        p.setUniformValue("u_mvp", mvp)
        p.setUniformValue("u_mv", mv)
        p.setUniformValue("u_tex", 0)
        p.setUniformValue("u_nrmtex", 1)
        p.setUniformValue("u_mrtex", 2)
        p.setUniformValue("u_emtex", 3)
        p.setUniformValue("u_aotex", 4)
        p.setUniformValue("u_m", self._rot)
        p.setUniformValue("u_clipon", 0)
        dark = bg.lightness() < 128   # çizgi rengi arka plana göre

        # ızgara (modelin altında)
        if self.show_grid and self._grid is not None and not self._transparent:
            gbuf, gn = self._grid
            p.setUniformValue("u_mvp", proj * view)   # ızgara dünyaya sabit, model dönüşünden etkilenmez
            p.setUniformValue("u_flat", 1)
            gc = (1.0, 1.0, 1.0, 0.10) if dark else (0.0, 0.0, 0.0, 0.13)
            p.setUniformValue("u_color", *gc)
            gbuf.bind()
            p.enableAttributeArray(0)
            p.setAttributeBuffer(0, GL_FLOAT, 0, 3, 0)
            gbuf.release()
            for a in (1, 2, 3):
                p.disableAttributeArray(a)
            gl.glDrawArrays(GL_LINES, 0, gn)
            p.setUniformValue("u_mvp", mvp)

        if self.section is not None and self.model is not None:
            n, d = self._section_plane()
            p.setUniformValue("u_clip", n[0], n[1], n[2], d)
            p.setUniformValue("u_clipon", 1)
        gl.glEnable(GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(1.0, 1.0)
        p.setUniformValue("u_flat", 0)
        # önce opak parçalar, sonra yarı saydamlar
        items = sorted(self._gpu, key=lambda g: g[0].color[3] < 0.99)
        for part, bufs, texs, n in items:
            self._bind_part(p, bufs)
            am = self._anim_mats.get(part.node_id) if part.node_id is not None else None
            if am is not None:
                pm = self._rot * am
                pmv = view * pm
                p.setUniformValue("u_m", pm)
                p.setUniformValue("u_mv", pmv)
                p.setUniformValue("u_mvp", proj * pmv)
            else:
                p.setUniformValue("u_m", self._rot)
                p.setUniformValue("u_mv", mv)
                p.setUniformValue("u_mvp", mvp)
            if self.show_textures:
                p.setUniformValue("u_color", *[float(c) for c in part.color])
                p.setUniformValue("u_usecol", 1 if 2 in bufs else 0)
                p.setUniformValue("u_usetex", 1 if 0 in texs else 0)
                p.setUniformValue("u_usenrm", 1 if 1 in texs else 0)
                p.setUniformValue("u_usemr", 1 if 2 in texs else 0)
                p.setUniformValue("u_useem", 1 if 3 in texs else 0)
                p.setUniformValue("u_useao", 1 if 4 in texs else 0)
                p.setUniformValue("u_metal", float(part.metallic))
                p.setUniformValue("u_rough", float(part.roughness))
                p.setUniformValue("u_nrmscale", float(part.normal_scale))
                p.setUniformValue("u_emissive", *[float(e) for e in part.emissive])
                for slot, tx in texs.items():
                    tx.bind(slot)
            else:
                p.setUniformValue("u_color", 0.78, 0.78, 0.80, float(part.color[3]))
                p.setUniformValue("u_usecol", 0)
                p.setUniformValue("u_usetex", 0)
                p.setUniformValue("u_usenrm", 0)
                p.setUniformValue("u_usemr", 0)
                p.setUniformValue("u_useem", 0)
                p.setUniformValue("u_useao", 0)
                p.setUniformValue("u_metal", 0.0)
                p.setUniformValue("u_rough", 0.55)
                p.setUniformValue("u_nrmscale", 1.0)
                p.setUniformValue("u_emissive", 0.0, 0.0, 0.0)
            gl.glDrawArrays(GL_TRIANGLES, 0, n)
            if self.show_textures:
                for slot, tx in texs.items():
                    tx.release(slot)
        gl.glDisable(GL_POLYGON_OFFSET_FILL)

        if self.wireframe:
            gl.glPolygonMode(GL_FRONT_AND_BACK, GL_LINE)
            p.setUniformValue("u_flat", 1)
            wc = (1.0, 1.0, 1.0, 0.22) if dark else (0.0, 0.0, 0.0, 0.25)
            p.setUniformValue("u_color", *wc)
            for part, bufs, tex, n in self._gpu:
                self._bind_part(p, bufs, only_pos=True)
                gl.glDrawArrays(GL_TRIANGLES, 0, n)
            gl.glPolygonMode(GL_FRONT_AND_BACK, GL_FILL)
        for a in range(4):
            p.disableAttributeArray(a)
        p.release()

        if self.show_dims and not self._offscreen:
            gl.glDisable(GL_DEPTH_TEST)
            qp = QPainter(self)
            qp.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint_dims(qp, self.width(), self.height(), dark)
            qp.end()

    # ------------------------------------------------------------------ ölçü kutusu
    def _paint_dims(self, qp, W, H, dark=True):
        """Modelin sınır kutusu ve genişlik / derinlik / yükseklik etiketleri (QPainter ile)."""
        from .model_io import dims_unit, fmt_num
        from .i18n import t
        m = self.model
        if m is None:
            return
        lo, hi = self._rotated_bounds()
        proj, view = self._matrices()
        pv = proj * view

        def scr(x, y, z):
            v = pv.map(QVector3D(float(x), float(y), float(z)))
            return QPointF((v.x() + 1) / 2 * W, (1 - v.y()) / 2 * H)

        xs, ys, zs = (lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2])
        # Kameraya en yakın alt köşe: ölçüler oradan çıkan üç kenara yazılır
        best = None
        for xi in (0, 1):
            for zi in (0, 1):
                vz = view.map(QVector3D(float(xs[xi]), float(ys[0]), float(zs[zi]))).z()
                if best is None or vz > best[0]:
                    best = (vz, xi, zi)
        _, xi, zi = best
        if dark is None:   # saydam PNG: zemin bilinmiyor, orta gri
            line, strong = QColor(128, 128, 128, 170), QColor(110, 110, 110, 240)
        else:
            line = QColor(255, 255, 255, 120) if dark else QColor(0, 0, 0, 120)
            strong = QColor(255, 255, 255, 230) if dark else QColor(0, 0, 0, 220)
        pen = QPen(line, 1.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        qp.setPen(pen)
        corners = {(a, b, c): scr(xs[a], ys[b], zs[c]) for a in (0, 1) for b in (0, 1) for c in (0, 1)}
        for (a, b, c), pt in corners.items():
            for d in range(3):
                n = [a, b, c]
                if n[d] == 0:
                    n[d] = 1
                    qp.drawLine(pt, corners[tuple(n)])
        k, unit = dims_unit(m, max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]))
        lang = t("lang_code")
        c0 = corners[(xi, 0, zi)]
        center = scr((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
        edges = (((1 - xi, 0, zi), hi[0] - lo[0]), ((xi, 0, 1 - zi), hi[2] - lo[2]),
                 ((xi, 1, zi), hi[1] - lo[1]))
        f = QFont(QGuiApplication.font())
        f.setPixelSize(12)
        f.setBold(True)
        qp.setFont(f)
        fm = qp.fontMetrics()
        for key, length in edges:
            c1 = corners[key]
            qp.setPen(QPen(strong, 1.6))
            qp.drawLine(c0, c1)
            mid = (c0 + c1) / 2
            out = mid - center
            ln = max(1e-6, (out.x() ** 2 + out.y() ** 2) ** 0.5)
            mid = mid + out / ln * 16
            text = f"{fmt_num(length * k, lang)} {unit}"
            tw, th = fm.horizontalAdvance(text) + 14, fm.height() + 6
            r = QRectF(mid.x() - tw / 2, mid.y() - th / 2, tw, th)
            qp.setPen(Qt.PenStyle.NoPen)
            qp.setBrush(QColor(20, 20, 22, 210))
            qp.drawRoundedRect(r, th / 2, th / 2)
            qp.setPen(QColor(240, 240, 240))
            qp.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _bind_part(p, bufs, only_pos=False):
        sizes = {0: 3, 1: 3, 2: 3, 3: 2}
        for a in range(4):
            b = bufs.get(a) if (not only_pos or a == 0) else None
            if b is None:
                p.disableAttributeArray(a)
                if a == 2:
                    p.setAttributeValue(2, 1.0, 1.0, 1.0)
                continue
            b.bind()
            p.enableAttributeArray(a)
            p.setAttributeBuffer(a, GL_FLOAT, 0, sizes[a], 0)
            b.release()

    # ------------------------------------------------------------------ fare
    def mousePressEvent(self, e):
        self._press = e.position()
        self._last = e.position()
        self._moved = False
        b = e.button()
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if b == Qt.MouseButton.LeftButton:
            self._drag = "pan" if shift else "orbit"
        elif b in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._drag = "pan"
        e.accept()

    def mouseMoveEvent(self, e):
        self.mouse_moved.emit()
        if self._drag is None:
            return
        pos = e.position()
        dx, dy = pos.x() - self._last.x(), pos.y() - self._last.y()
        self._last = pos
        if (pos - self._press).manhattanLength() > 3:
            self._moved = True
        if self._drag == "orbit":
            if self.autorotate:
                self.set_autorotate(False)
            self.yaw = (self.yaw + dx * 0.45) % 360.0
            self.pitch = max(-89.0, min(89.0, self.pitch + dy * 0.45))
        else:
            h = max(1, self.height())
            k = 2 * self.dist * math.tan(math.radians(self.FOV / 2)) / h
            self.pan += QVector3D(dx * k, -dy * k, 0)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton and not self._moved:
            self.context_requested.emit(e.globalPosition().toPoint())
        self._drag = None
        e.accept()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()   # Shift basılıyken Windows yatay kaydırma gönderir
        if d and self.section is not None and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.move_section(0.02 * d / 120.0)          # Shift + tekerlek: kesiti kaydır
        elif d:
            self.zoom_by(1.0 + 0.12 * (d / 120.0) if d > 0 else 1.0 / (1.0 + 0.12 * (-d / 120.0)))
        self.mouse_moved.emit()
        e.accept()


def _crop_alpha(img, pad=0.04):
    """Saydam kenarları kırp (modelin etrafında küçük bir pay bırakarak)."""
    w, h = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    a = np.frombuffer(ptr, dtype=np.uint8).reshape(h, img.bytesPerLine())[:, 3:w * 4:4]
    ys, xs = np.nonzero(a > 4)
    if not len(xs):
        return img
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    p = int(max(x1 - x0, y1 - y0) * pad)
    x0, y0 = max(0, x0 - p), max(0, y0 - p)
    x1, y1 = min(w - 1, x1 + p), min(h - 1, y1 + p)
    return img.copy(int(x0), int(y0), int(x1 - x0 + 1), int(y1 - y0 + 1))
