"""Confere se todas as chaves (Secrets) estão funcionando e avisa no Telegram."""
from __future__ import annotations

import requests

from . import imagens, llm, telegram
from .util import segredo


def checar() -> list[str]:
    linhas = []
    linhas.append("✅ Telegram" if segredo("TELEGRAM_TOKEN") and segredo("TELEGRAM_CHAT_ID") else "❌ Telegram: falta chave")
    try:
        img = imagens.cloudflare("a red apple on a wooden table, cinematic", 1)
        linhas.append("✅ Cloudflare (imagens)" if img else "❌ Cloudflare: não gerou a imagem (veja o token)")
    except requests.RequestException as e:
        linhas.append(f"❌ Cloudflare: {e}")
    yt = all(segredo(n) for n in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"))
    if not yt:
        linhas.append("⏳ YouTube: ainda não configurado (último passo)")
    else:
        try:
            from . import youtube
            tok = youtube._token()
            r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                             headers={"Authorization": f"Bearer {tok}"}, timeout=60)
            itens = r.json().get("items", [])
            nome = itens[0]["snippet"]["title"] if itens else "(conta sem canal!)"
            linhas.append(f"✅ YouTube: canal <b>{nome}</b>" if itens else "❌ YouTube: essa conta não tem canal")
        except Exception as e:
            linhas.append(f"❌ YouTube: {str(e)[:200]}")
    from . import shopee
    if not shopee.ativo():
        linhas.append("⏳ Shopee: sem chaves (SHOPEE_APP_ID e SHOPEE_SECRET)")
    else:
        try:
            shopee._gql('{productOfferV2(keyword:"livro pai rico pai pobre",limit:1,page:1){nodes{productName}}}')
            achado = shopee.livro("Pai Rico, Pai Pobre", "Robert Kiyosaki")
            linhas.append("✅ Shopee: " + (f"achei <i>{achado['nome'][:70]}</i>" if achado
                                          else "chaves ok, mas não achei o livro de teste"))
        except Exception as e:
            linhas.append(f"❌ Shopee: {str(e)[:200]}")
    for nome, fn in (("Gemini", llm._gemini), ("Groq", llm._groq)):
        try:
            fn("Responda só: ok", "Responda em uma palavra.", False)  # teste curto
            modelo = llm._MODELOS.get('gemini-usado') or llm.modelo_gemini() if nome == "Gemini" else llm.modelo_groq()
            linhas.append(f"✅ {nome} ({modelo})")
        except Exception as e:
            linhas.append(f"❌ {nome}: {str(e)[:150]}")
    return linhas


if __name__ == "__main__":
    res = checar()
    print("\n".join(res))
    telegram.enviar("🤖 <b>Robô do canal conectado!</b>\n\n" + "\n".join(res))
