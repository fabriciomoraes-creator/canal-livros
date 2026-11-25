"""Teste: a chave grátis do Gemini tem acesso a modelos de vídeo (Veo)? Não gasta nada sem faturamento."""
import time

import requests

from .util import segredo

chave = segredo("GEMINI_API_KEY", True)
r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": chave, "pageSize": 300}, timeout=60)
veos = [m for m in r.json().get("models", []) if "veo" in m["name"]]
print("Modelos de vídeo:", [(m["name"], m.get("supportedGenerationMethods")) for m in veos])
for m in sorted(veos, key=lambda m: ("fast" not in m["name"], m["name"]))[:3]:
    nome = m["name"]
    url = f"https://generativelanguage.googleapis.com/v1beta/{nome}:predictLongRunning"
    corpo = {"instances": [{"prompt": "cinematic shot of an old factory worker smiling and wiping sweat, machines running in background"}],
             "parameters": {"aspectRatio": "16:9"}}
    t = requests.post(url, params={"key": chave}, json=corpo, timeout=120)
    print(nome, "->", t.status_code, t.text[:400])
    if t.status_code == 200:
        op = t.json()["name"]
        for _ in range(40):
            time.sleep(15)
            s = requests.get(f"https://generativelanguage.googleapis.com/v1beta/{op}", params={"key": chave}, timeout=60).json()
            if s.get("done"):
                print("PRONTO:", str(s)[:600])
                break
        break
