"""Motor de movimento das cenas: dá vida às imagens.

- Efeito 3D (paralaxe): recorta a pessoa/objeto principal e move as camadas
  em velocidades diferentes, como se a câmera entrasse na cena.
- Várias imagens por cena, com fusão suave entre elas.
- Partículas de ambiente: neve, poeira na luz, brasas, chuva, fumaça.
- Granulação de filme, vinheta e leve variação de luz.

Tudo é desenhado quadro a quadro com OpenCV (rápido) e enviado ao FFmpeg.
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import cv2
import numpy as np

from .util import config, log

_SESSAO = None
# mesma codificação em todos os clipes: o vídeo final é só a junção deles (sem recodificar de novo)
# teto de 3 Mbit/s: 45 min de vídeo ficam com ~1 GB direto, sem precisar recomprimir no fim (economiza ~1 h)
CODIFICACAO = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-maxrate", "3M", "-bufsize", "6M",
               "-pix_fmt", "yuv420p", "-r", "30", "-g", "60"]


def _rng(chave: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.md5(chave.encode()).hexdigest()[:8], 16))


# ------------------------------------------------------------------ recorte do assunto principal
def mascara(img: Path) -> np.ndarray | None:
    """Máscara (0..1) do assunto principal, ou None se não valer a pena fazer paralaxe."""
    cache = img.with_name(img.stem + "_mask.png")
    if cache.exists():
        m = cv2.imread(str(cache), cv2.IMREAD_GRAYSCALE)
    else:
        global _SESSAO
        try:
            from rembg import new_session, remove
            from PIL import Image
        except ImportError:
            return None
        if _SESSAO is None:
            _SESSAO = new_session("isnet-general-use")
        m = np.array(remove(Image.open(img).convert("RGB"), session=_SESSAO, only_mask=True))
        cv2.imwrite(str(cache), m)
    m = m.astype(np.float32) / 255.0
    area = (m > 0.5).mean()
    if area < 0.03 or area > 0.6:
        return None
    return m


def _camadas(img: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fundo sem o assunto (preenchido) + assunto com borda suave."""
    h, w = m.shape
    dura = (m > 0.35).astype(np.uint8) * 255
    dilat = cv2.dilate(dura, np.ones((25, 25), np.uint8), iterations=2)
    peq = cv2.resize(img, (w // 4, h // 4))
    mpeq = cv2.resize(dilat, (w // 4, h // 4), interpolation=cv2.INTER_NEAREST)
    fundo_peq = cv2.inpaint(peq, mpeq, 7, cv2.INPAINT_TELEA)
    fundo_preench = cv2.resize(fundo_peq, (w, h), interpolation=cv2.INTER_CUBIC)
    fundo_preench = cv2.GaussianBlur(fundo_preench, (0, 0), 6)
    md = cv2.GaussianBlur(dilat.astype(np.float32) / 255, (0, 0), 8)[..., None]
    fundo = (img * (1 - md) + fundo_preench * md).astype(np.uint8)
    alfa = cv2.GaussianBlur(m, (0, 0), 1.6)[..., None]
    return fundo, img, alfa


# ------------------------------------------------------------------ partículas
class Particulas:
    def __init__(self, tipo: str, chave: str, W: int, H: int):
        self.tipo, self.W, self.H = tipo, W, H
        r = _rng(chave + tipo)
        n = {"neve": 220, "poeira": 140, "brasas": 90, "chuva": 260, "fumaca": 14}.get(tipo, 0)
        self.x = r.uniform(0, W, n)
        self.y = r.uniform(0, H, n)
        self.z = r.uniform(0.3, 1.0, n)          # profundidade: perto = maior e mais rápido
        self.f = r.uniform(0, 6.28, n)

    def desenhar(self, quadro: np.ndarray, t: float) -> None:
        if not len(self.x):
            return
        cam = self._camada(t)
        cam = cv2.resize(cam, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        cv2.add(quadro, cam, dst=quadro)

    def _camada(self, t: float) -> np.ndarray:
        W, H = self.W // 2, self.H // 2
        sx = 0.5
        cam = np.zeros((H, W, 3), dtype=np.float32)
        if self.tipo == "neve":
            ys = (self.y * sx + t * 45 * self.z) % H
            xs = (self.x * sx + np.sin(t * 0.8 + self.f) * 12 * self.z + t * 8) % W
            for x, y, z in zip(xs, ys, self.z):
                cv2.circle(cam, (int(x), int(y)), max(1, int(2.2 * z)), (235, 240, 245), -1, cv2.LINE_AA)
            cam = cv2.GaussianBlur(cam, (0, 0), 0.7) * 0.9
        elif self.tipo == "poeira":
            ys = (self.y * sx - t * 4 * self.z) % H
            xs = (self.x * sx + np.sin(t * 0.4 + self.f) * 15) % W
            brilho = 0.5 + 0.5 * np.sin(t * 1.7 + self.f * 3)
            for x, y, z, b in zip(xs, ys, self.z, brilho):
                cv2.circle(cam, (int(x), int(y)), max(1, int(1.6 * z)), (150 * b, 200 * b, 255 * b), -1, cv2.LINE_AA)
            cam = cv2.GaussianBlur(cam, (0, 0), 0.8) * 0.8
        elif self.tipo == "brasas":
            ys = (self.y * sx - t * 35 * self.z) % H
            xs = (self.x * sx + np.sin(t * 1.3 + self.f) * 20 * self.z) % W
            pisca = 0.55 + 0.45 * np.sin(t * 9 + self.f * 5)
            for x, y, z, p in zip(xs, ys, self.z, pisca):
                cv2.circle(cam, (int(x), int(y)), max(1, int(1.7 * z)), (40 * p, 140 * p, 255 * p), -1, cv2.LINE_AA)
            cam = cv2.GaussianBlur(cam, (0, 0), 1.0) * 1.2
        elif self.tipo == "chuva":
            ys = (self.y * sx + t * 450 * self.z) % H
            xs = (self.x * sx + t * 60) % W
            for x, y, z in zip(xs, ys, self.z):
                cv2.line(cam, (int(x), int(y)), (int(x - 3 * z), int(y - 20 * z)), (200, 205, 215), 1, cv2.LINE_AA)
            cam *= 0.5
        elif self.tipo == "fumaca":
            for x, y, z, f in zip(self.x, self.y, self.z, self.f):
                cx = int((x * sx + t * 10 * z) % W)
                cy = int(H * 0.55 + np.sin(t * 0.3 + f) * 30 + (y * sx - H / 2) * 0.3)
                cv2.circle(cam, (cx, cy), int(80 * z), (60, 60, 60), -1, cv2.LINE_AA)
            cam = cv2.GaussianBlur(cam, (0, 0), 30) * 0.5
        return cam


# ------------------------------------------------------------------ uma tomada (uma imagem)
def _caber(img: np.ndarray, W: int, H: int, folga: float) -> np.ndarray:
    """Redimensiona/corta a imagem para cobrir W*folga x H*folga."""
    h, w = img.shape[:2]
    alvo_w, alvo_h = int(W * folga), int(H * folga)
    s = max(alvo_w / w, alvo_h / h)
    nova = cv2.resize(img, (int(w * s + 0.5), int(h * s + 0.5)), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    y0 = (nova.shape[0] - alvo_h) // 2
    x0 = (nova.shape[1] - alvo_w) // 2
    return nova[y0:y0 + alvo_h, x0:x0 + alvo_w]


class Tomada:
    """Uma imagem na tela. Modos (config visual.movimento):
    "estatico" = imagem parada (padrão), "camera" = zoom/pan lento, "3d" = paralaxe."""

    def __init__(self, caminho: Path, W: int, H: int, i: int, paralaxe: bool = True):
        self.W, self.H = W, H
        self.modo = config()["visual"].get("movimento", "estatico")
        folga = 1.0 if self.modo == "estatico" else 1.16
        bgr = cv2.imread(str(caminho))
        m = mascara(caminho) if (paralaxe and self.modo == "3d") else None
        self.base = _caber(bgr, W, H, folga).astype(np.float32)
        self.camadas = None
        if m is not None:
            m = cv2.resize(m, (bgr.shape[1], bgr.shape[0]))
            fundo, frente, alfa = _camadas(bgr, m)
            self.camadas = (_caber(fundo, W, H, folga).astype(np.float32),
                            _caber(frente, W, H, folga).astype(np.float32),
                            _caber(np.repeat(alfa, 3, axis=2), W, H, folga).astype(np.float32))
        r = _rng(str(caminho) + str(i))
        self.dir = r.choice([-1, 1])
        self.tipo = ["entrar", "lateral", "sair", "lateral", "subir"][i % 5]

    def _M(self, p: float, prof: float) -> np.ndarray:
        """Matriz afim: p de 0 a 1 ao longo da tomada; prof = quanto essa camada se mexe."""
        W, H = self.W, self.H
        bh, bw = self.base.shape[:2]
        if self.tipo == "entrar":
            s = 1.0 + 0.07 * p * prof
            dx, dy = 0.0, 0.0
        elif self.tipo == "sair":
            s = 1.07 * prof + (1 - prof) - 0.07 * p * prof
            dx, dy = 0.0, 0.0
        elif self.tipo == "subir":
            s = 1.02
            dx, dy = 0.0, (0.5 - p) * 0.09 * H * prof
        else:
            s = 1.03
            dx, dy = (p - 0.5) * 0.10 * W * prof * self.dir, 0.0
        cx, cy = bw / 2, bh / 2
        # mapeia o centro da imagem grande para o centro da tela, com zoom s e deslocamento
        M = np.array([[s, 0, W / 2 - s * cx + dx], [0, s, H / 2 - s * cy + dy]], dtype=np.float32)
        return M

    def quadro(self, p: float) -> np.ndarray:
        W, H = self.W, self.H
        if self.modo == "estatico":
            return self.base.copy()
        if self.camadas is None:
            return cv2.warpAffine(self.base, self._M(p, 1.0), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        fundo, frente, alfa = self.camadas
        f = cv2.warpAffine(fundo, self._M(p, 0.55), (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        Mf = self._M(p, 1.6)
        fr = cv2.warpAffine(frente, Mf, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        a = cv2.warpAffine(alfa, Mf, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        return f + (fr - f) * a


# ------------------------------------------------------------------ cena completa
class LuzCinema:
    """Clarão quente e suave que atravessa a tela nas trocas de imagem (light leak)."""

    def __init__(self, W: int, H: int, chave: str):
        self.W, self.H = W, H
        r = _rng(chave + "luz")
        self.y = r.uniform(0.2, 0.8)
        self.cor = np.array(r.choice([[60, 150, 255], [90, 170, 255], [120, 120, 255]]), dtype=np.float32)
        w2, h2 = W // 4, H // 4
        yy, xx = np.mgrid[0:h2, 0:w2].astype(np.float32)
        self.grade = (xx / w2, yy / h2)

    def desenhar(self, q: np.ndarray, forca: float, prog: float) -> None:
        if forca <= 0.01:
            return
        xx, yy = self.grade
        cx = -0.3 + 1.6 * prog
        g = np.exp(-(((xx - cx) / 0.35) ** 2 + ((yy - self.y) / 0.6) ** 2)) * forca
        cam = cv2.resize(g, (self.W, self.H))[..., None] * self.cor * 0.55
        cv2.add(q, cam.astype(np.float32), dst=q)


class Acabamento:
    """Granulação, vinheta e variação de luz (iguais em todo o vídeo)."""

    def __init__(self, W: int, H: int):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        v = np.clip(1.0 - 0.38 * np.clip(d - 0.55, 0, None) ** 1.5, 0, 1).astype(np.float32)
        self.vinheta = cv2.merge([v, v, v])
        r = np.random.default_rng(3)
        self.graos = []
        for _ in range(6):
            g = cv2.resize(r.normal(0, 1, (H // 2, W // 2)).astype(np.float32), (W, H)) * 4
            self.graos.append(cv2.merge([g, g, g]))

    def aplicar(self, q: np.ndarray, i: int, t: float) -> np.ndarray:
        luz = 1.0 + 0.015 * np.sin(t * 2.1) + 0.01 * np.sin(t * 7.3)
        q = cv2.multiply(q.astype(np.float32, copy=False), self.vinheta, scale=luz)
        q = cv2.add(q, self.graos[i % len(self.graos)])
        return cv2.convertScaleAbs(q)


def renderizar_cena(imagens: list[Path], dur: float, destino: Path, chave: str, ambiente: str = "",
                    fade_in: bool = False, fade_out: bool = False, texto: np.ndarray | None = None,
                    texto_ini: float = 0.0, paralaxe: bool = True, acab: Acabamento | None = None,
                    indice: int = 0, ass: Path | None = None) -> Path:
    """Renderiza uma cena (1 a 3 imagens, com fusão) com partículas e acabamento."""
    cfg = config()["video"]
    W, H, fps = cfg["largura"], cfg["altura"], cfg["fps"]
    tomadas = [Tomada(p, W, H, indice + k, paralaxe) for k, p in enumerate(imagens)]
    n_q = max(1, int(round(dur * fps)))
    funde = int(0.6 * fps)
    por = n_q / len(tomadas)
    part = Particulas(ambiente, chave, W, H) if ambiente else None
    luz = LuzCinema(W, H, chave)
    acab = acab or Acabamento(W, H)
    filtro = ["-vf", f"ass={ass}"] if ass else []
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                             "-r", str(fps), "-i", "-", *filtro, *CODIFICACAO, str(destino)], stdin=subprocess.PIPE)
    for i in range(n_q):
        t = i / fps
        k = min(len(tomadas) - 1, int(i / por))
        p = (i - k * por) / por
        q = tomadas[k].quadro(0.08 + 0.84 * p)
        # fusão com a próxima tomada
        fim_k = (k + 1) * por
        if k + 1 < len(tomadas) and i > fim_k - funde:
            a = (i - (fim_k - funde)) / funde
            q2 = tomadas[k + 1].quadro(0.08)
            q = q * (1 - a) + q2 * a
        if k + 1 < len(tomadas) and i > fim_k - funde * 2:
            a2 = (i - (fim_k - funde * 2)) / (funde * 3)
            luz.desenhar(q, float(np.sin(np.pi * min(1.0, a2))) * 0.8, a2)
        if part:
            part.desenhar(q, t + indice * 3.7)
        if texto is not None:
            a = np.clip((t - texto_ini) / 1.0, 0, 1)
            if a > 0:
                rgb, alf = texto[..., :3], texto[..., 3:] / 255.0 * a
                q = q * (1 - alf) + rgb * alf
        q = acab.aplicar(q, i, t)
        if fade_in and t < 0.6:
            q = (q * (t / 0.6)).astype(np.uint8)
        if fade_out and t > dur - 0.6:
            q = (q * max(0.0, (dur - t) / 0.6)).astype(np.uint8)
        proc.stdin.write(q.tobytes())
    proc.stdin.close()
    proc.wait()
    return destino
