"""Diretor de arte automático: o Gemini olha as imagens de IA junto com a narração, dá nota de 0 a 10
e reescreve o prompt das fracas, que são geradas de novo (uma vez). Grátis na cota do Gemini."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import requests
from PIL import Image

from . import imagens, llm
from .util import config, gravar_json, log, segredo

LOTE = 10


def _miniatura_b64(p: Path) -> str:
    im = Image.open(p).convert("RGB")
    im.thumbnail((512, 512))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return base64.b64encode(b.getvalue()).decode()


def _avaliar(lote: list[dict]) -> list[dict]:
    chave = segredo("GEMINI_API_KEY")
    if not chave:
        return []
    partes = [{"text": (
        "Você é diretor de arte de um canal de documentários. Para cada imagem abaixo, veja a NARRAÇÃO que "
        "toca enquanto ela aparece. Dê nota de 0 a 10 para: (a) mostra concretamente o que a narração diz, "
        "(b) força dramática/cinematográfica, (c) sem defeitos (mãos/rostos deformados, texto escrito, "
        "época errada). Se a nota for menor que 6, escreva um prompt NOVO em inglês, curto e concreto, para "
        "uma imagem muito melhor daquele momento (plano, ação, luz, época). Responda em JSON: "
        '{"avaliacoes":[{"arquivo":"","nota":0,"problema":"","novo_prompt":""}]}')}]
    for item in lote:
        partes.append({"text": f"ARQUIVO: {item['arquivo']}\nNARRAÇÃO: {item['narracao']}"})
        partes.append({"inline_data": {"mime_type": "image/jpeg", "data": _miniatura_b64(item["caminho"])}})
    corpo = {"contents": [{"role": "user", "parts": partes}],
             "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
    # o diretor de arte usa a versão leve do Gemini, para não gastar a cota que o roteiro precisa
    for modelo in (llm.modelos_gemini("lite") or llm.modelos_gemini("texto")[:1]):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
                              params={"key": chave}, json=corpo, timeout=(20, 150))
        except requests.RequestException:
            continue
        if r.status_code == 200:
            txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            return llm.extrair_json(txt).get("avaliacoes", [])
        if r.status_code not in (404, 429, 500, 503):
            break
    return []


def revisar(roteiro: dict, biblia: dict, pasta: Path, manifesto: dict) -> dict:
    if not config()["visual"].get("curadoria", True):
        return manifesto
    itens = []
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            info = manifesto.get(c["id"], {})
            if info.get("tipo") != "ia" or info.get("revisado"):
                continue
            for nome in [f"{c['id']}.jpg"] + info.get("extras", []):
                if (pasta / nome).exists():
                    itens.append({"arquivo": nome, "caminho": pasta / nome, "narracao": c["narracao"], "cena": c})
    if not itens:
        return manifesto
    log(f"Diretor de arte: avaliando {len(itens)} imagens...")
    refeitas, notas = 0, []
    for i in range(0, len(itens), LOTE):
        lote = itens[i:i + LOTE]
        try:
            avals = {a.get("arquivo"): a for a in _avaliar(lote)}
        except Exception as e:
            log(f"Diretor de arte indisponível agora ({e}); seguindo sem revisar.")
            break
        for item in lote:
            a = avals.get(item["arquivo"])
            if not a:
                continue
            nota = float(a.get("nota") or 0)
            notas.append(nota)
            if nota < 6 and a.get("novo_prompt"):
                c = item["cena"]
                prompt, seed = imagens.montar_prompt({**c, "visual": a["novo_prompt"]}, biblia)
                if imagens._gerar_ia(prompt, seed + 97, item["caminho"]):
                    refeitas += 1
    for parte in roteiro["partes"]:
        for c in parte["cenas"]:
            if manifesto.get(c["id"], {}).get("tipo") == "ia":
                manifesto[c["id"]]["revisado"] = True
    gravar_json(pasta / "imagens.json", manifesto)
    media = sum(notas) / len(notas) if notas else 0
    log(f"Diretor de arte: nota média {media:.1f}; {refeitas} imagens refeitas.")
    return manifesto
