"""Trilha sonora.

1) Se houver arquivos .mp3 na pasta "musica/" (ex.: baixados da Biblioteca de Áudio
   do YouTube, que é livre de direitos), sorteia um deles.
2) Senão, COMPÕE uma trilha ambiente original aqui mesmo, por matemática
   (acordes suaves + notas de piano + reverberação). Por ser criada pelo próprio
   sistema, não tem dono e não gera reclamação de direitos autorais.
"""
from __future__ import annotations

import random
import wave
from pathlib import Path

import numpy as np

from .util import RAIZ, config

SR = 44100
PROGRESSOES = [
    [("A", "m"), ("F", ""), ("C", ""), ("G", "")],
    [("D", "m"), ("A#", ""), ("F", ""), ("C", "")],
    [("E", "m"), ("C", ""), ("G", ""), ("D", "")],
    [("A", "m"), ("F", ""), ("D", "m"), ("E", "")],
]
NOTAS = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def _freq(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _acorde(raiz: str, tipo: str, oitava: int = 3) -> list[int]:
    r = 12 * (oitava + 1) + NOTAS[raiz]
    return [r, r + (3 if tipo == "m" else 4), r + 7, r + 12]


def _reverb(x: np.ndarray, segundos: float = 3.2) -> np.ndarray:
    n = int(SR * segundos)
    rng = np.random.default_rng(7)
    ir = rng.standard_normal(n) * np.exp(-np.linspace(0, 7, n))
    ir[0] = 0
    tam = len(x) + n
    f = 1 << (tam - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, f) * np.fft.rfft(ir, f), f)[: len(x)]
    y /= np.max(np.abs(y)) + 1e-9
    return 0.55 * x / (np.max(np.abs(x)) + 1e-9) + 0.45 * y


def compor(segundos: float, destino: Path, semente: int | None = None) -> Path:
    rnd = random.Random(semente)
    prog = rnd.choice(PROGRESSOES)
    dur_acorde = rnd.choice([8.0, 10.0])
    n = int(SR * (segundos + 4))
    t = np.arange(n) / SR
    pad = np.zeros(n)
    plucks = np.zeros(n)
    k = 0
    pos = 0.0
    while pos < segundos + 4:
        raiz, tipo = prog[k % len(prog)]
        notas = _acorde(raiz, tipo)
        i0, i1 = int(pos * SR), min(n, int((pos + dur_acorde + 2) * SR))
        tt = t[i0:i1] - pos
        env = np.minimum(1, tt / 2.5) * np.minimum(1, np.maximum(0, (dur_acorde + 2 - tt) / 2.5))
        for m in notas:
            for det in (-0.07, 0.0, 0.07):     # vozes levemente desafinadas = pad "cheio"
                f = _freq(m + det)
                pad[i0:i1] += env * (np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(4 * np.pi * f * tt)) / 12
        pad[i0:i1] += env * 0.35 * np.sin(2 * np.pi * _freq(notas[0] - 12) * tt)   # grave
        # notas de "piano" esparsas
        for j in range(rnd.choice([2, 3, 4])):
            ini = pos + rnd.uniform(0, dur_acorde - 1)
            m = rnd.choice(notas) + 24
            a, b = int(ini * SR), min(n, int((ini + 4) * SR))
            tp = t[a:b] - ini
            plucks[a:b] += np.exp(-tp * 1.6) * (np.sin(2 * np.pi * _freq(m) * tp)
                                                + 0.3 * np.sin(4 * np.pi * _freq(m) * tp)) * 0.18
        pos += dur_acorde
        k += 1
    mix = _reverb(pad * 0.8 + plucks)
    mix *= np.minimum(1, t / 3) * np.minimum(1, np.maximum(0, (segundos + 4 - t) / 4))
    mix = (mix / (np.max(np.abs(mix)) + 1e-9) * 0.8 * 32767).astype(np.int16)
    estereo = np.stack([mix, np.roll(mix, 300)], axis=1)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(estereo.tobytes())
    return destino


def escolher(segundos: float, destino: Path, semente: int | None = None) -> Path:
    pasta = RAIZ / config()["musica"]["pasta"]
    arquivos = sorted(pasta.glob("*.mp3")) + sorted(pasta.glob("*.wav"))
    if arquivos:
        return random.Random(semente).choice(arquivos)
    return compor(segundos, destino, semente)
