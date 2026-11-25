"""Identidade do canal no YouTube: banner, foto de perfil, marca d'água, descrição e palavras-chave.

  python -m canal.identidade imagens   -> gera as imagens em assets/canal/ (precisa do Playwright)
  python -m canal.identidade aplicar   -> aplica descrição, palavras-chave, banner e marca d'água no canal
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

from .util import RAIZ, config, log

PASTA = RAIZ / "assets" / "canal"

DESCRICAO = """Os livros mais lidos do mundo, contados como cinema. 🎬📚

No Livros em Cena, cada vídeo transforma um grande livro em um filme narrado: você entende de verdade as ideias principais, com histórias, personagens e cenas que ficam na memória.

E tem mais: em cada episódio, contamos uma história real e impressionante que mostra essas ideias funcionando na vida real.

📖 Liderança e gestão, mente e hábitos, história e estratégia.
🗓️ Vídeos novos toda segunda, quarta e sexta.
🎧 Assista como um filme. Aprenda como um livro.

Inscreva-se e ative o sininho para não perder nenhuma história.

Os resumos são feitos com palavras próprias, para estimular a leitura das obras originais. Cenas marcadas como "Recriação ilustrativa" são geradas por inteligência artificial; fotos históricas vêm de acervos de domínio público ou licença livre, com créditos na descrição de cada vídeo."""

PALAVRAS = ('"resumo de livros" "livros em cena" audiobook "resumo de livro" liderança "desenvolvimento pessoal" '
            '"livros mais vendidos" "histórias reais" documentário "livros de negócios" hábitos estratégia história')

COMUM = r"""
const W = C.width, H = C.height;
function rnd(seed){ let s = seed; return () => { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; }; }
function ouro(x0,y0,x1,y1){ const g = X.createLinearGradient(x0,y0,x1,y1);
  g.addColorStop(0,'#8a6326'); g.addColorStop(.35,'#f6dc9a'); g.addColorStop(.55,'#d6a64e'); g.addColorStop(1,'#8a6326'); return g; }
function fundo(cx,cy,r){ const g = X.createRadialGradient(cx,cy,0,cx,cy,r);
  g.addColorStop(0,'#3a2c1c'); g.addColorStop(.5,'#120e0a'); g.addColorStop(1,'#000'); X.fillStyle=g; X.fillRect(0,0,W,H); }
function poeira(n, seed, area){ const R=rnd(seed); for(let i=0;i<n;i++){ const x=area[0]+R()*area[2], y=area[1]+R()*area[3], r=R()*2.4+.5;
  X.globalAlpha=R()*.6+.2; const g=X.createRadialGradient(x,y,0,x,y,r*4); g.addColorStop(0,'rgba(255,226,160,1)'); g.addColorStop(1,'rgba(255,200,120,0)');
  X.fillStyle=g; X.beginPath(); X.arc(x,y,r*4,0,6.283); X.fill(); } X.globalAlpha=1; }
function livro(cx,cy,w,h,lw,raios){
  X.save(); X.lineCap='round'; X.lineJoin='round'; X.shadowColor='rgba(255,200,110,.9)'; X.shadowBlur=lw*4;
  X.strokeStyle=ouro(cx-w,cy-h,cx+w,cy+h); X.lineWidth=lw;
  X.beginPath(); X.moveTo(cx,cy+h*.55); X.lineTo(cx,cy-h*.45);
  for (const s of [-1,1]){ X.moveTo(cx,cy-h*.45); X.lineTo(cx+s*w*.45,cy-h*.62); X.lineTo(cx+s*w,cy-h*.5); X.lineTo(cx+s*w,cy+h*.62); X.lineTo(cx+s*w*.45,cy+h*.5); X.lineTo(cx,cy+h*.55); }
  X.stroke(); X.lineWidth=lw*.5; X.globalAlpha=.75;
  for (let i=0;i<5;i++){ const yy=cy-h*.22+i*h*.17; X.beginPath(); X.moveTo(cx-w*.82,yy-lw); X.lineTo(cx-w*.2,yy); X.moveTo(cx+w*.2,yy); X.lineTo(cx+w*.82,yy-lw); X.stroke(); }
  X.restore(); X.globalAlpha=1;
  if (raios){ X.save(); X.translate(cx,cy-h*.3); X.globalCompositeOperation='lighter';
    for (let i=0;i<14;i++){ const a=-Math.PI/2+(i-6.5)*0.16, L=raios; const g=X.createLinearGradient(0,0,Math.cos(a)*L,Math.sin(a)*L);
      g.addColorStop(0,'rgba(255,220,150,.22)'); g.addColorStop(1,'rgba(255,220,150,0)'); X.fillStyle=g; X.beginPath(); X.moveTo(0,0);
      X.lineTo(Math.cos(a-.035)*L,Math.sin(a-.035)*L); X.lineTo(Math.cos(a+.035)*L,Math.sin(a+.035)*L); X.fill(); }
    X.restore();
    const g=X.createRadialGradient(cx,cy,0,cx,cy,w*2.2); g.addColorStop(0,'rgba(255,220,160,.28)'); g.addColorStop(1,'rgba(0,0,0,0)');
    X.globalCompositeOperation='lighter'; X.fillStyle=g; X.fillRect(0,0,W,H); X.globalCompositeOperation='source-over'; }
}
function texto(t, x, y, px, esp, fonte, cor){ X.font=fonte.replace('PX', px+'px'); X.letterSpacing=esp+'px'; X.textAlign='center';
  X.fillStyle = cor || ouro(x-px*4,y-px,x+px*4,y); X.shadowColor='rgba(0,0,0,.7)'; X.shadowBlur=px*.3; X.fillText(t,x,y); X.shadowBlur=0; X.letterSpacing='0px'; }
"""

BANNER = r"""
fundo(W/2,H/2,W*.6); poeira(380, 5, [0,0,W,H]);
livro(650, 708, 105, 70, 6, 480);
const tx = 1430;
texto(NOME.toUpperCase(), tx, 712, 92, 12, "800 PX Cinzel");
X.strokeStyle=ouro(tx-520,0,tx+520,0); X.lineWidth=2; X.beginPath(); X.moveTo(tx-500,742); X.lineTo(tx+500,742); X.stroke();
texto(SLOGAN, tx, 800, 36, 2, "300 PX Montserrat", '#e9dfca');
texto('NOVOS FILMES  ·  SEGUNDA  ·  QUARTA  ·  SEXTA', tx, 858, 24, 6, "600 PX Montserrat", 'rgba(214,166,78,.9)');
"""

AVATAR = r"""
fundo(W/2,H*.5,W*.7); poeira(70, 9, [0,0,W,H]);
livro(W/2, H*.53, 250, 165, 15, 420);
"""

MARCA = r"""
X.clearRect(0,0,W,H); X.beginPath(); X.arc(W/2,H/2,W/2-4,0,6.283); X.fillStyle='#0d0b09'; X.fill();
X.strokeStyle=ouro(0,0,W,H); X.lineWidth=6; X.stroke(); livro(W/2, H/2+4, 46, 30, 5, 0);
"""


def _render(js: str, w: int, h: int, destino: Path, transparente: bool = False) -> Path:
    from playwright.sync_api import sync_playwright
    from .animacao import _fonte_css
    cfg = config()["canal"]
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>{_fonte_css()}
html,body{{margin:0;background:transparent}}</style></head><body>
<canvas id="c" width="{w}" height="{h}"></canvas>
<div style="font-family:Cinzel;font-weight:800;position:absolute;opacity:0">a</div>
<div style="font-family:Montserrat;font-weight:300;position:absolute;opacity:0">a</div>
<div style="font-family:Montserrat;font-weight:600;position:absolute;opacity:0">a</div>
<script>const C=document.getElementById('c'), X=C.getContext('2d');
const NOME={cfg['nome']!r}, SLOGAN={cfg.get('slogan', '')!r};
{COMUM}
document.fonts.ready.then(()=>{{ {js}; window.pronto=true; }});</script></body></html>"""
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.set_content(html)
        pg.wait_for_function("window.pronto === true")
        pg.locator("#c").screenshot(path=str(destino), omit_background=transparente)
        b.close()
    return destino


def imagens() -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    _render(BANNER, 2560, 1440, PASTA / "banner.png")
    _render(AVATAR, 800, 800, PASTA / "foto_perfil.png")
    _render(MARCA, 150, 150, PASTA / "marca_dagua.png", transparente=True)
    log(f"Imagens do canal em {PASTA}")


def aplicar() -> None:
    from . import youtube
    tok = youtube._token()
    h = {"Authorization": f"Bearer {tok}"}
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "brandingSettings,snippet", "mine": "true"},
                     headers=h, timeout=60)
    r.raise_for_status()
    canal = r.json()["items"][0]
    cid = canal["id"]
    log(f"Canal: {canal['snippet']['title']} ({cid})")
    # banner
    up = requests.post("https://www.googleapis.com/upload/youtube/v3/channelBanners/insert",
                       headers={**h, "Content-Type": "image/png"}, data=(PASTA / "banner.png").read_bytes(), timeout=120)
    up.raise_for_status()
    branding = canal.get("brandingSettings", {})
    ch = branding.setdefault("channel", {})
    ch.update({"description": DESCRICAO, "keywords": PALAVRAS, "defaultLanguage": "pt", "country": "BR"})
    branding.setdefault("image", {})["bannerExternalUrl"] = up.json()["url"]
    u = requests.put("https://www.googleapis.com/youtube/v3/channels", params={"part": "brandingSettings"},
                     headers={**h, "Content-Type": "application/json"},
                     data=json.dumps({"id": cid, "brandingSettings": {"channel": ch, "image": branding["image"]}}), timeout=60)
    print("Descrição/banner:", u.status_code, u.text[:300])
    # marca d'água (botão de inscrição no canto dos vídeos): tenta formatos aceitos pela API
    w = None
    for timing in ({"type": "offsetFromStart", "offsetMs": "0"},
                   {"type": "offsetFromEnd", "offsetMs": "15000", "durationMs": "15000"},
                   {"type": "offsetFromStart", "offsetMs": "15000", "durationMs": "86400000"}):
        meta = {"timing": timing, "position": {"type": "corner", "cornerPosition": "bottomRight"},
                "imageUrl": "", "targetChannelId": cid}
        bnd = "marca_bnd"
        corpo = (f"--{bnd}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n--{bnd}\r\n"
                 "Content-Type: image/png\r\n\r\n").encode() + (PASTA / "marca_dagua.png").read_bytes() + f"\r\n--{bnd}--".encode()
        w = requests.post("https://www.googleapis.com/upload/youtube/v3/watermarks/set",
                          params={"channelId": cid, "uploadType": "multipart"},
                          headers={**h, "Content-Type": f"multipart/related; boundary={bnd}"}, data=corpo, timeout=60)
        print("Marca d'água", timing, "->", w.status_code, w.text[:200])
        if w.ok:
            break
    from . import telegram
    ok = u.ok and w.ok
    telegram.enviar(("✅ Canal formatado: descrição, palavras-chave, banner e marca d'água aplicados.\n"
                     "Falta só a foto de perfil (o YouTube não deixa o robô trocar): baixe "
                     "assets/canal/foto_perfil.png no GitHub e coloque pelo app do YouTube.") if ok else
                    f"⚠️ Formatação do canal teve problemas: descrição {u.status_code}, marca d'água {w.status_code}.")


if __name__ == "__main__":
    {"imagens": imagens, "aplicar": aplicar}[sys.argv[1] if len(sys.argv) > 1 else "imagens"]()
