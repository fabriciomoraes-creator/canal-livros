"""Narração: Edge TTS (grátis, sem conta) ou Gemini TTS (voz "Orus", usa a chave do Gemini).

Cada cena vira um arquivo de áudio próprio, com o tempo de cada palavra
(para a legenda ficar sincronizada).
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import wave
from pathlib import Path

import requests

from .util import config, duracao_midia, gravar_json, ler_json, log, rodar, segredo


async def _edge(texto: str, mp3: Path, voz: str, vel: str) -> list[dict]:
    import edge_tts
    proxy = os.environ.get("HTTPS_PROXY") or None
    com = edge_tts.Communicate(texto, voz, rate=vel, boundary="WordBoundary", proxy=proxy)
    palavras = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                palavras.append({"p": ch["text"], "ini": ch["offset"] / 1e7,
                                 "fim": (ch["offset"] + ch["duration"]) / 1e7})
    return palavras


def _gemini(texto: str, destino: Path, voz: str) -> list[dict]:
    chave = segredo("GEMINI_API_KEY", obrigatorio=True)
    from .llm import modelo_gemini
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo_gemini('tts')}:generateContent"
    corpo = {"contents": [{"parts": [{"text": "Narre em português do Brasil, tom de documentário, calmo e envolvente: " + texto}]}],
             "generationConfig": {"responseModalities": ["AUDIO"],
                                  "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz}}}}}
    r = requests.post(url, params={"key": chave}, json=corpo, timeout=300)
    r.raise_for_status()
    pcm = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    wav = destino.with_suffix(".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000), w.writeframes(pcm)
    rodar(["ffmpeg", "-y", "-i", str(wav), "-b:a", "128k", str(destino)])
    wav.unlink()
    return _tempos_estimados(texto, duracao_midia(destino))


def _tempos_estimados(texto: str, dur: float) -> list[dict]:
    """Sem tempo por palavra: distribui pelo tamanho das palavras (pausas em pontuação)."""
    ps = texto.split()
    pesos = [len(p) + (4 if re.search(r"[.!?…]$", p) else 2 if p.endswith(",") else 1) for p in ps]
    tot, t, out = sum(pesos), 0.0, []
    for p, w in zip(ps, pesos):
        d = dur * w / tot
        out.append({"p": p, "ini": t, "fim": t + d * 0.85})
        t += d
    return out


def falas(roteiro: dict) -> list[dict]:
    """Tudo que é narrado: gancho, apresentação do livro e as cenas, em ordem."""
    ab = roteiro.get("abertura") or {}
    itens = [g for g in ab.get("gancho", [])]
    itens += ab.get("apresentacao", [])
    if ab.get("livro"):            # formato antigo (uma fala só)
        itens.append({"id": "livro", **ab["livro"]})
    for parte in roteiro["partes"]:
        itens += parte["cenas"]
    return itens


def narrar(roteiro: dict, pasta: Path) -> None:
    cfg = config()["narracao"]
    pasta.mkdir(parents=True, exist_ok=True)
    for parte in [{"nome": "tudo", "cenas": falas(roteiro)}]:
        for c in parte["cenas"]:
            mp3 = pasta / f"{c['id']}.mp3"
            meta = pasta / f"{c['id']}.json"
            if mp3.exists() and meta.exists():
                continue
            texto = c["narracao"].strip()
            for tentativa in range(4):
                try:
                    if cfg["motor"] == "gemini" and segredo("GEMINI_API_KEY"):
                        try:
                            palavras = _gemini(texto, mp3, cfg["voz_gemini"])
                        except Exception as e:   # cota do TTS acabou: cai para o Edge
                            log(f"Gemini TTS falhou ({e}); usando Edge TTS")
                            palavras = asyncio.run(_edge(texto, mp3, cfg["voz_edge"], cfg["velocidade_edge"]))
                    else:
                        palavras = asyncio.run(_edge(texto, mp3, cfg["voz_edge"], cfg["velocidade_edge"]))
                    break
                except Exception as e:
                    log(f"Narração {c['id']} falhou ({e}), tentando de novo")
                    if tentativa == 3:
                        raise
            if not palavras:
                palavras = _tempos_estimados(texto, duracao_midia(mp3))
            gravar_json(meta, {"palavras": palavras, "duracao": duracao_midia(mp3)})
        log(f"Narração pronta: {parte['nome']}")


def duracoes(roteiro: dict, pasta: Path) -> dict[str, float]:
    return {c["id"]: ler_json(pasta / f"{c['id']}.json")["duracao"]
            for p in roteiro["partes"] for c in p["cenas"]}
