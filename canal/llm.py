"""Texto por IA: Google Gemini (chave grátis, SEM faturamento) com Groq como reserva automática.

Os dois são chamados por HTTP simples. Nenhum deles cobra nada enquanto você
não ativar faturamento/cartão nas contas.
"""
from __future__ import annotations

import json
import re
import time

import requests

from .util import config, log, segredo


class SemIA(RuntimeError):
    pass


def _gemini(prompt: str, sistema: str, json_saida: bool) -> str:
    chave = segredo("GEMINI_API_KEY")
    if not chave:
        raise SemIA("sem GEMINI_API_KEY")
    modelo = config()["roteiro"]["modelo_gemini"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
    corpo = {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.8, "maxOutputTokens": 32000},
    }
    if json_saida:
        corpo["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(url, params={"key": chave}, json=corpo, timeout=300)
    if r.status_code != 200:
        raise SemIA(f"Gemini {r.status_code}: {r.text[:300]}")
    partes = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in partes)


def _groq(prompt: str, sistema: str, json_saida: bool) -> str:
    chave = segredo("GROQ_API_KEY")
    if not chave:
        raise SemIA("sem GROQ_API_KEY")
    corpo = {
        "model": config()["roteiro"]["modelo_groq"],
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": prompt}],
        "temperature": 0.8,
        "max_tokens": 8000,
    }
    if json_saida:
        corpo["response_format"] = {"type": "json_object"}
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {chave}"}, json=corpo, timeout=300)
    if r.status_code != 200:
        raise SemIA(f"Groq {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def perguntar(prompt: str, sistema: str = "Você é um roteirista brasileiro.", json_saida=False,
              tentativas: int = 3):
    """Tenta o Gemini; se falhar (cota, erro), cai para o Groq. Repete algumas vezes."""
    if not (segredo("GEMINI_API_KEY") or segredo("GROQ_API_KEY")):
        raise SemIA("nenhuma chave de IA configurada (GEMINI_API_KEY / GROQ_API_KEY)")
    erros = []
    for rodada in range(tentativas):
        for nome, fn in (("Gemini", _gemini), ("Groq", _groq)):
            try:
                txt = fn(prompt, sistema, json_saida)
                return extrair_json(txt) if json_saida else txt
            except (SemIA, requests.RequestException, KeyError, ValueError) as e:
                erros.append(f"{nome}: {e}")
                log(f"IA {nome} falhou: {str(e)[:200]}")
        time.sleep(20 * (rodada + 1))
    raise SemIA("Nenhuma IA respondeu:\n" + "\n".join(erros[-6:]))


def extrair_json(txt: str):
    txt = txt.strip()
    txt = re.sub(r"^```(?:json)?|```$", "", txt, flags=re.M).strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        ini = min([i for i in (txt.find("{"), txt.find("[")) if i >= 0], default=0)
        fim = max(txt.rfind("}"), txt.rfind("]")) + 1
        return json.loads(txt[ini:fim])
