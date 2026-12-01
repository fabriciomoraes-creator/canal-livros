"""Testa a chave do Pollinations: gera 3 imagens de amostra (2 modelos) e manda no Telegram para comparar.
Não usa a cota do Cloudflare."""
import os
import sys
import urllib.parse
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import telegram  # noqa: E402

chave = os.environ.get("POLLINATIONS_KEY", "")
if not chave:
    telegram.enviar("⚠️ Teste do Pollinations: a chave POLLINATIONS_KEY não foi encontrada nos segredos do GitHub.")
    sys.exit(1)
estilo = ("cinematic documentary still, dramatic chiaroscuro lighting, rich color grading, 35mm film grain, "
          "highly detailed, photorealistic, no text")
cenas = [
    ("1950s Rio de Janeiro trading floor, three young Brazilian bankers in suits studying a chalkboard of numbers, "
     "smoke and warm light through tall windows", "flux"),
    ("a huge brewery hall at night, rows of copper beer tanks glowing, a lone executive walking between them, "
     "low angle", "flux"),
    ("a huge brewery hall at night, rows of copper beer tanks glowing, a lone executive walking between them, "
     "low angle", "zimage"),
]
pasta = Path("amostras"); pasta.mkdir(exist_ok=True)
ok = 0
for i, (cena, modelo) in enumerate(cenas, 1):
    url = "https://gen.pollinations.ai/image/" + urllib.parse.quote(f"{cena}, {estilo}")
    r = requests.get(url, params={"model": modelo, "width": 1344, "height": 768, "seed": 7 + i, "nologo": "true"},
                     headers={"Authorization": f"Bearer {chave}"}, timeout=240)
    tipo = r.headers.get("content-type", "")
    if r.status_code == 200 and tipo.startswith("image"):
        f = pasta / f"amostra{i}_{modelo}.jpg"
        f.write_bytes(r.content)
        telegram.enviar_arquivo(f, f"🧪 Amostra {i} do Pollinations (modelo <b>{modelo}</b>)", "foto")
        ok += 1
    else:
        msg = r.text[:300].replace("<", "‹")
        print(f"amostra {i} ({modelo}): {r.status_code} {msg}")
        telegram.enviar(f"⚠️ Amostra {i} do Pollinations (modelo {modelo}) falhou: código {r.status_code}\n<code>{msg}</code>")
telegram.enviar(f"🧪 Teste do Pollinations: {ok} de {len(cenas)} imagens geradas. Compare com as imagens do vídeo "
                "e me diga se a qualidade serve.")
sys.exit(0 if ok else 1)
