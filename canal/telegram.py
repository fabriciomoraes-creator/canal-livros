"""Bot do Telegram: mensagens, botões e leitura de comandos.

Não precisa de servidor: o GitHub Actions lê as mensagens novas (getUpdates)
algumas vezes por dia. O Telegram guarda as mensagens por 24 horas.
"""
from __future__ import annotations

from pathlib import Path

import time

import requests

from .util import DADOS, gravar_json, ler_json, log, segredo

ESTADO = DADOS / "telegram.json"


def _api(metodo: str, **kw):
    token = segredo("TELEGRAM_TOKEN")
    if not token:
        log(f"(sem TELEGRAM_TOKEN) Telegram.{metodo}: {str(kw.get('data', kw.get('json', '')))[:300]}")
        return None
    for tentativa in range(4):     # a conexão às vezes cai; um erro aqui não pode derrubar a produção
        try:
            for v in (kw.get("files") or {}).values():
                v.seek(0)
            r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", timeout=300, **kw)
            break
        except requests.RequestException as e:
            log(f"Telegram {metodo}: conexão falhou ({e.__class__.__name__}), tentativa {tentativa + 1}")
            time.sleep(10 * (tentativa + 1))
    else:
        return None
    if not r.ok:
        log(f"Telegram {metodo} falhou: {r.status_code} {r.text[:300]}")
        return None
    return r.json().get("result")


def chat_id() -> str | None:
    return segredo("TELEGRAM_CHAT_ID") or (ler_json(ESTADO, {}) or {}).get("chat_id")


def enviar(texto: str, botoes: list[list[tuple[str, str]]] | None = None):
    dados = {"chat_id": chat_id(), "text": texto[:4000], "parse_mode": "HTML",
             "disable_web_page_preview": True}
    if botoes:
        import json
        dados["reply_markup"] = json.dumps(
            {"inline_keyboard": [[{"text": t, "callback_data": c} for t, c in linha] for linha in botoes]})
    return _api("sendMessage", data=dados)


def enviar_arquivo(caminho: Path, legenda: str = "", tipo: str = "video"):
    caminho = Path(caminho)
    if caminho.stat().st_size > 49 * 1024 * 1024:
        enviar(f"(arquivo {caminho.name} grande demais para o Telegram; baixe pelo GitHub Actions)")
        return None
    metodo = {"video": "sendVideo", "foto": "sendPhoto", "doc": "sendDocument"}[tipo]
    campo = {"video": "video", "foto": "photo", "doc": "document"}[tipo]
    with open(caminho, "rb") as f:
        extra = {"supports_streaming": "true"} if tipo == "video" else {}
        return _api(metodo, data={"chat_id": chat_id(), "caption": legenda[:1000],
                                  "parse_mode": "HTML", **extra}, files={campo: f})


def _do_porteiro() -> tuple[list[dict] | None, callable]:
    """Se o porteiro (Cloudflare) estiver instalado, as mensagens ficam guardadas lá."""
    cfg = ler_json(DADOS / "porteiro.json", {}) or {}
    token = segredo("TELEGRAM_TOKEN")
    if not (cfg.get("url") and token):
        return None, lambda ate: None
    import hashlib
    chave = hashlib.sha256(("porteiro:" + token).encode()).hexdigest()[:40]
    try:
        r = requests.get(cfg["url"] + "/novidades", headers={"X-Chave": chave}, timeout=60)
        r.raise_for_status()
        ups = r.json()
    except Exception as e:
        log(f"Porteiro indisponível ({e}); tentando direto no Telegram.")
        return None, lambda ate: None

    def confirmar(ate):
        requests.post(cfg["url"] + "/confirmar", headers={"X-Chave": chave}, json={"ate": ate}, timeout=60)
    return ups, confirmar


def ler_novidades() -> list[dict]:
    """Devolve as mensagens/cliques novos do dono do bot, desde a última leitura."""
    estado = ler_json(ESTADO, {}) or {}
    res, confirmar = _do_porteiro()
    if res is None:
        res = _api("getUpdates", data={"offset": estado.get("offset", 0), "timeout": 0})
        confirmar = lambda ate: None
    if not res:
        return []
    meu_chat = chat_id()
    eventos = []
    for u in res:
        estado["offset"] = u["update_id"] + 1
        if "callback_query" in u:
            cq = u["callback_query"]
            cid = str(cq["message"]["chat"]["id"])
            _api("answerCallbackQuery", data={"callback_query_id": cq["id"], "text": "Recebido!"})
            eventos.append({"tipo": "botao", "dado": cq.get("data", ""), "chat": cid})
        elif "message" in u and "text" in u["message"]:
            m = u["message"]
            eventos.append({"tipo": "texto", "dado": m["text"].strip(), "chat": str(m["chat"]["id"])})
    if not meu_chat and eventos:   # primeira conversa: o bot aprende quem é o dono
        estado["chat_id"] = eventos[0]["chat"]
        meu_chat = estado["chat_id"]
    gravar_json(ESTADO, estado)
    confirmar(max(u["update_id"] for u in res))
    return [e for e in eventos if e["chat"] == str(meu_chat)]
