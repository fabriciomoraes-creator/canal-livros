"""Efeitos sonoros compostos por matemática (sem direitos de terceiros).

whoosh, riser, impacto grave, brilho (acorde cintilante), clique e sino.
Tudo em 44.1 kHz, estéreo, como arrays numpy em float (-1..1).
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
_rng = np.random.default_rng(11)


def _t(seg: float) -> np.ndarray:
    return np.arange(int(SR * seg)) / SR


def _filtro_fft(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X = np.fft.rfft(x)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, len(x))


def reverb(x: np.ndarray, seg: float = 2.5, mix: float = 0.35) -> np.ndarray:
    n = int(SR * seg)
    ir = _rng.standard_normal(n) * np.exp(-np.linspace(0, 6, n))
    tam = 1 << (len(x) + n - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, tam) * np.fft.rfft(ir, tam), tam)[: len(x) + n]
    y /= np.max(np.abs(y)) + 1e-9
    seco = np.concatenate([x, np.zeros(n)])
    return (1 - mix) * seco / (np.max(np.abs(seco)) + 1e-9) + mix * y


def whoosh(seg: float = 1.2, subir: bool = True) -> np.ndarray:
    t = _t(seg)
    ruido = _rng.standard_normal(len(t))
    # varredura de banda: vários trechos filtrados em sequência
    out = np.zeros(len(t))
    passos = 24
    for k in range(passos):
        a, b = k * len(t) // passos, (k + 1) * len(t) // passos
        frac = k / passos if subir else 1 - k / passos
        centro = 300 + 3500 * frac
        bloco = _filtro_fft(ruido[a:b], centro * 0.6, centro * 1.6)
        out[a:b] = bloco
    env = np.sin(np.pi * np.clip(t / seg, 0, 1)) ** 2
    return out * env / (np.max(np.abs(out)) + 1e-9)


def riser(seg: float = 1.8) -> np.ndarray:
    t = _t(seg)
    ruido = _filtro_fft(_rng.standard_normal(len(t)), 800, 9000)
    tom = np.sin(2 * np.pi * (200 * t + 400 * t ** 2 / seg))
    env = (t / seg) ** 2.5
    x = (0.7 * ruido / (np.max(np.abs(ruido)) + 1e-9) + 0.3 * tom) * env
    return x


def impacto(seg: float = 2.6) -> np.ndarray:
    t = _t(seg)
    sub = np.sin(2 * np.pi * (60 * np.exp(-t * 3) + 38) * t) * np.exp(-t * 2.2)
    corpo = _filtro_fft(_rng.standard_normal(len(t)), 40, 900) * np.exp(-t * 9)
    corpo /= np.max(np.abs(corpo)) + 1e-9
    x = sub + 0.5 * corpo
    return x / (np.max(np.abs(x)) + 1e-9)


def brilho(seg: float = 3.5, base: float = 880.0) -> np.ndarray:
    """Acorde cintilante (Lá maior com nona), ataque suave."""
    t = _t(seg)
    x = np.zeros(len(t))
    for r, amp in ((1, 1), (1.26, .8), (1.5, .7), (2, .5), (2.25, .35), (3, .2)):
        f = base * r
        x += amp * np.sin(2 * np.pi * f * t + np.sin(2 * np.pi * 5 * t) * 0.3)
    env = np.minimum(1, t / 0.25) * np.exp(-t * 1.1)
    return x * env / 4


def sininho_brilho(n: int = 6, seg: float = 1.6) -> np.ndarray:
    """Notinhas agudas rápidas (para letras aparecendo)."""
    t_total = int(SR * seg)
    x = np.zeros(t_total)
    notas = [1760, 2217, 2637, 3520, 2637, 2217]
    for i in range(n):
        ini = int(i * t_total / (n + 2))
        tt = _t(0.6)
        s = np.sin(2 * np.pi * notas[i % len(notas)] * tt) * np.exp(-tt * 9)
        x[ini:ini + len(s)] += s[: t_total - ini] * 0.5
    return x


def clique() -> np.ndarray:
    t = _t(0.09)
    tick = np.sin(2 * np.pi * 2400 * t) * np.exp(-t * 120)
    corpo = _filtro_fft(_rng.standard_normal(len(t)), 1500, 7000) * np.exp(-t * 200)
    x = tick + 0.6 * corpo / (np.max(np.abs(corpo)) + 1e-9)
    return x / np.max(np.abs(x))


def sino(seg: float = 1.8, f0: float = 1318.0) -> np.ndarray:
    """Sininho de notificação: parciais inarmônicas com decaimento."""
    t = _t(seg)
    x = np.zeros(len(t))
    for r, amp, dec in ((1, 1, 2.5), (2.32, .5, 4), (4.25, .25, 6), (5.4, .15, 8), (6.8, .1, 10)):
        x += amp * np.sin(2 * np.pi * f0 * r * t) * np.exp(-t * dec)
    x *= np.minimum(1, t / 0.003)
    return x / np.max(np.abs(x))


class Mixer:
    def __init__(self, seg: float):
        self.buf = np.zeros((int(SR * seg) + SR * 4, 2))

    def add(self, som: np.ndarray, quando: float, vol: float = 1.0, pan: float = 0.0) -> None:
        i = int(quando * SR)
        n = min(len(som), len(self.buf) - i)
        if n <= 0:
            return
        l, r = vol * (1 - max(0, pan)), vol * (1 + min(0, pan))
        self.buf[i:i + n, 0] += som[:n] * l
        self.buf[i:i + n, 1] += som[:n] * r

    def add_estereo(self, est: np.ndarray, quando: float, vol: float = 1.0) -> None:
        i = int(quando * SR)
        n = min(len(est), len(self.buf) - i)
        self.buf[i:i + n] += est[:n] * vol

    def salvar(self, destino: Path, seg: float, pico: float = 0.89) -> Path:
        x = self.buf[: int(SR * seg)]
        x = x / (np.max(np.abs(x)) + 1e-9) * pico
        fade = int(SR * 0.05)
        x[-fade:] *= np.linspace(1, 0, fade)[:, None]
        s = (x * 32767).astype(np.int16)
        with wave.open(str(destino), "wb") as w:
            w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
            w.writeframes(s.tobytes())
        return destino
