"""Animações fixas do canal, desenhadas em canvas e renderizadas quadro a quadro.

- vinheta(): logo animado do "Livros em Cena" com som próprio (≈7 s)
- inscreva(): tela final com mãozinha clicando em Inscrever-se e no sininho (≈10 s)

São geradas UMA vez (scripts/gerar_vinhetas.py) e guardadas em assets/,
então o GitHub Actions não precisa de navegador para fazer os vídeos.
"""
from __future__ import annotations

import base64
import subprocess
from pathlib import Path

from . import sons
from .util import RAIZ, config, rodar

FONTES = RAIZ / "assets" / "fontes"
W, H, FPS = 1920, 1080, 30


def _fonte_css() -> str:
    css = []
    for nome, arq, peso in (("Cinzel", "Cinzel-SemiBold.ttf", 600), ("Cinzel", "Cinzel-ExtraBold.ttf", 800),
                            ("Montserrat", "Montserrat-Light.ttf", 300), ("Montserrat", "Montserrat-SemiBold.ttf", 600),
                            ("Montserrat", "Montserrat-ExtraBold.ttf", 800)):
        b64 = base64.b64encode((FONTES / arq).read_bytes()).decode()
        css.append(f"@font-face{{font-family:'{nome}';font-weight:{peso};src:url(data:font/ttf;base64,{b64})}}")
    return "\n".join(css)


COMUM_JS = r"""
const C = document.getElementById('c'), X = C.getContext('2d');
const W = 1920, H = 1080;
function rnd(seed){ let s = seed; return () => { s = (s * 16807) % 2147483647; return (s - 1) / 2147483646; }; }
const clamp = (v,a,b) => Math.max(a, Math.min(b, v));
const ease = x => x<0?0:x>1?1:1-Math.pow(1-x,3);
const easeIO = x => x<0?0:x>1?1:(x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2);
const seg = (t,a,b) => clamp((t-a)/(b-a),0,1);
const R = rnd(7); const P = [];
for (let i=0;i<260;i++) P.push({x:R()*W, y:R()*H, r:R()*2.2+.4, v:R()*18+6, f:R()*6.28, a:R()*.6+.2});
function particulas(t, alpha, burst){
  for (const p of P){
    let y = (p.y - t*p.v) % H; if (y<0) y+=H;
    let x = p.x + Math.sin(t*.6+p.f)*14;
    if (burst>0){ const dx=x-W/2, dy=y-H*.46, d=Math.hypot(dx,dy)+1; x+=dx/d*burst*260*p.a; y+=dy/d*burst*260*p.a; }
    const tw = .55+.45*Math.sin(t*3+p.f*3);
    X.globalAlpha = alpha*p.a*tw;
    const g = X.createRadialGradient(x,y,0,x,y,p.r*4);
    g.addColorStop(0,'rgba(255,226,160,1)'); g.addColorStop(1,'rgba(255,200,120,0)');
    X.fillStyle=g; X.beginPath(); X.arc(x,y,p.r*4,0,6.283); X.fill();
  }
  X.globalAlpha=1;
}
function fundo(t, luz){
  const g = X.createRadialGradient(W/2,H*.45,0,W/2,H*.45,W*.75);
  g.addColorStop(0, `rgba(${28+40*luz},${22+28*luz},${16+14*luz},1)`);
  g.addColorStop(.55,'#0a0807'); g.addColorStop(1,'#000');
  X.fillStyle=g; X.fillRect(0,0,W,H);
}
function ouro(x0,y0,x1,y1){
  const g = X.createLinearGradient(x0,y0,x1,y1);
  g.addColorStop(0,'#8a6326'); g.addColorStop(.35,'#f6dc9a'); g.addColorStop(.55,'#d6a64e'); g.addColorStop(1,'#8a6326');
  return g;
}
"""

VINHETA_JS = r"""
function livro(t, prog, brilhoPag){
  // livro aberto desenhado em linhas douradas
  const cx=W/2, cy=H*.40, w=230, h=150;
  X.save(); X.lineCap='round'; X.lineJoin='round';
  const caminhos = [
    [[cx,cy+h*.55],[cx,cy-h*.45]],
    [[cx,cy-h*.45],[cx-w*.45,cy-h*.62],[cx-w,cy-h*.5],[cx-w,cy+h*.62],[cx-w*.45,cy+h*.5],[cx,cy+h*.55]],
    [[cx,cy-h*.45],[cx+w*.45,cy-h*.62],[cx+w,cy-h*.5],[cx+w,cy+h*.62],[cx+w*.45,cy+h*.5],[cx,cy+h*.55]],
  ];
  // linhas de texto das páginas
  for (let i=0;i<5;i++){
    const yy = cy-h*.22+i*h*.17;
    caminhos.push([[cx-w*.82,yy-8],[cx-w*.2,yy]]);
    caminhos.push([[cx+w*.2,yy],[cx+w*.82,yy-8]]);
  }
  X.shadowColor='rgba(255,200,110,.9)'; X.shadowBlur=22;
  X.strokeStyle=ouro(cx-w,cy-h,cx+w,cy+h);
  caminhos.forEach((c,k)=>{
    const p = clamp(prog*1.6 - k*0.06, 0, 1); if (p<=0) return;
    X.lineWidth = k<3?6:3; X.globalAlpha = k<3?1:.75;
    let tot=0; const segs=[];
    for (let i=1;i<c.length;i++){ const d=Math.hypot(c[i][0]-c[i-1][0],c[i][1]-c[i-1][1]); segs.push(d); tot+=d; }
    let resta = tot*p; X.beginPath(); X.moveTo(c[0][0],c[0][1]);
    for (let i=1;i<c.length && resta>0;i++){
      const f = Math.min(1, resta/segs[i-1]);
      X.lineTo(c[i-1][0]+(c[i][0]-c[i-1][0])*f, c[i-1][1]+(c[i][1]-c[i-1][1])*f); resta-=segs[i-1];
    }
    X.stroke();
  });
  X.restore(); X.globalAlpha=1;
  if (brilhoPag>0){
    const g = X.createRadialGradient(cx,cy,0,cx,cy,520);
    g.addColorStop(0,`rgba(255,236,190,${.85*brilhoPag})`); g.addColorStop(.25,`rgba(255,200,120,${.35*brilhoPag})`); g.addColorStop(1,'rgba(0,0,0,0)');
    X.globalCompositeOperation='lighter'; X.fillStyle=g; X.fillRect(0,0,W,H); X.globalCompositeOperation='source-over';
    // raios de luz saindo do livro
    X.save(); X.translate(cx,cy-h*.3); X.globalCompositeOperation='lighter';
    for (let i=0;i<14;i++){
      const ang = -Math.PI/2 + (i-6.5)*0.16 + Math.sin(t*.7+i)*0.02;
      X.rotate(0); const len = 900*brilhoPag;
      const gr = X.createLinearGradient(0,0,Math.cos(ang)*len,Math.sin(ang)*len);
      gr.addColorStop(0,`rgba(255,220,150,${.22*brilhoPag})`); gr.addColorStop(1,'rgba(255,220,150,0)');
      X.fillStyle=gr; X.beginPath(); X.moveTo(0,0);
      X.lineTo(Math.cos(ang-.035)*len,Math.sin(ang-.035)*len); X.lineTo(Math.cos(ang+.035)*len,Math.sin(ang+.035)*len); X.fill();
    }
    X.restore(); X.globalCompositeOperation='source-over';
  }
}
function titulo(t){
  const txt = TITULO, base = H*.70;
  if (!window.OC){ window.OC = document.createElement('canvas'); OC.width=W; OC.height=H; }
  const O = OC.getContext('2d'); O.clearRect(0,0,W,H);
  O.font = "800 112px Cinzel"; O.textBaseline='alphabetic';
  const esp0 = 60, esp1 = 18;
  const pr = easeIO(seg(t,3.15,4.6));
  const esp = esp0 + (esp1-esp0)*pr;
  let larg = 0; const ls=[];
  for (const ch of txt){ const w = O.measureText(ch).width; ls.push(w); larg += w + esp; }
  larg -= esp; let x = W/2 - larg/2;
  O.globalCompositeOperation='source-over';
  [...txt].forEach((ch,i)=>{
    const a = ease(seg(t, 3.15 + i*0.045, 3.75 + i*0.045));
    O.globalAlpha = a; const dy = (1-a)*40;
    const g = O.createLinearGradient(x, base-100, x+ls[i], base+10);
    g.addColorStop(0,'#8a6326'); g.addColorStop(.35,'#f6dc9a'); g.addColorStop(.55,'#d6a64e'); g.addColorStop(1,'#8a6326');
    O.fillStyle = g; O.fillText(ch, x, base+dy); x += ls[i]+esp;
  });
  O.globalAlpha=1;
  // reflexo de brilho correndo só por dentro das letras
  const s = seg(t,4.7,5.7);
  if (s>0 && s<1){
    const sx = W/2 - larg/2 - 200 + (larg+400)*s;
    O.globalCompositeOperation='source-atop';
    const g = O.createLinearGradient(sx-90,0,sx+90,0);
    g.addColorStop(0,'rgba(255,255,255,0)'); g.addColorStop(.5,'rgba(255,252,240,.95)'); g.addColorStop(1,'rgba(255,255,255,0)');
    O.save(); O.translate(sx, base-50); O.transform(1,0,-0.35,1,0,0); O.translate(-sx, -(base-50));
    O.fillStyle=g; O.fillRect(sx-90, base-130, 180, 170); O.restore();
    O.globalCompositeOperation='source-over';
  }
  X.save(); X.shadowColor='rgba(0,0,0,.65)'; X.shadowBlur=20; X.drawImage(OC,0,0); X.restore();
  // filete dourado
  const fl = ease(seg(t,4.2,5.2));
  X.strokeStyle = ouro(W/2-300,0,W/2+300,0); X.lineWidth=2; X.globalAlpha=.9;
  X.beginPath(); X.moveTo(W/2-300*fl, base+42); X.lineTo(W/2+300*fl, base+42); X.stroke(); X.globalAlpha=1;
  // slogan
  const sa = ease(seg(t,4.9,5.9));
  X.font = "300 40px Montserrat"; X.fillStyle=`rgba(236,226,206,${sa})`; X.textAlign='center';
  X.letterSpacing = '3px';
  X.fillText(SLOGAN, W/2, base+110 + (1-sa)*12); X.textAlign='left';
}
window.render = function(t){
  const luz = ease(seg(t,0.3,2.0))*.6 + Math.max(0, 1-Math.abs(t-3.15)/0.9)*.6;
  fundo(t, luz);
  const burst = Math.max(0, 1-Math.abs(t-3.3)/0.9) * (t>3.0?1:0);
  particulas(t, ease(seg(t,0,1.2)) * (1 - seg(t,6.4,7.0)), burst);
  livro(t, easeIO(seg(t,0.9,3.0)), Math.max(0, 1-Math.abs(t-3.2)/1.1) * (t>2.6?1:0) + .18*seg(t,3.2,4.5)*(1-seg(t,6.3,7)));
  titulo(t);
  const f = seg(t,6.3,7.0); if (f>0){ X.fillStyle=`rgba(0,0,0,${f})`; X.fillRect(0,0,W,H); }
};
"""


def _pagina(js: str, extra: str = "") -> str:
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{_fonte_css()}
html,body{{margin:0;background:#000}} canvas{{display:block}}</style></head>
<body><canvas id="c" width="{W}" height="{H}"></canvas>
<div style="font-family:Cinzel;font-weight:800;position:absolute;opacity:0">a</div>
<div style="font-family:Montserrat;font-weight:300;position:absolute;opacity:0">a</div>
<div style="font-family:Montserrat;font-weight:800;position:absolute;opacity:0">a</div>
<script>{extra}{COMUM_JS}{js}</script></body></html>"""


def renderizar(html: str, seg: float, destino: Path, audio: Path | None = None) -> Path:
    from playwright.sync_api import sync_playwright
    mudo = destino.with_name(destino.stem + "_mudo.mp4")
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
                             "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", str(mudo)],
                            stdin=subprocess.PIPE)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.set_content(html)
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(300)
        for i in range(int(seg * FPS)):
            pg.evaluate(f"render({i / FPS})")
            proc.stdin.write(pg.screenshot(type="jpeg", quality=95))
        b.close()
    proc.stdin.close()
    proc.wait()
    if audio:
        rodar(["ffmpeg", "-y", "-v", "error", "-i", str(mudo), "-i", str(audio), "-c:v", "copy", "-c:a", "aac",
               "-b:a", "192k", "-shortest", str(destino)])
        mudo.unlink()
    else:
        mudo.replace(destino)
    return destino


def vinheta(destino: Path) -> Path:
    nome = config()["canal"]["nome"].upper()
    slogan = config()["canal"].get("slogan", "Os livros mais lidos do mundo, contados como cinema")
    extra = f"const TITULO={nome!r}; const SLOGAN={slogan!r};"
    seg = 7.0
    m = sons.Mixer(seg)
    m.add(sons.whoosh(1.4, True), 0.55, 0.55, -0.3)
    m.add(sons.riser(2.2), 1.0, 0.45)
    m.add(sons.whoosh(1.0, True), 2.3, 0.5, 0.3)
    imp = sons.reverb(sons.impacto(), 2.5, 0.3)
    m.add(imp, 3.12, 1.0)
    m.add(sons.reverb(sons.brilho(3.6), 3.0, 0.45), 3.18, 0.55)
    m.add(sons.reverb(sons.sininho_brilho(), 2.0, 0.5), 3.2, 0.22, 0.2)
    m.add(sons.reverb(sons.brilho(2.5, 1318), 2.5, 0.5), 4.75, 0.18, -0.2)
    audio = m.salvar(destino.with_suffix(".wav"), seg)
    renderizar(_pagina(VINHETA_JS, extra), seg, destino, audio)
    audio.unlink()
    return destino


INSCREVA_JS = r"""
const HAND = new Path2D("M30 0 C36 0 40 4 40 10 L40 44 L44 40 C48 36 56 38 58 44 L60 48 C64 44 72 46 74 52 L76 56 C80 52 88 54 90 60 L92 96 C92 116 80 132 60 132 L44 132 C30 132 20 124 14 112 L2 86 C-2 78 2 70 10 70 C14 70 18 72 20 76 L20 10 C20 4 24 0 30 0 Z");
const CL = [T_INSCREVER, T_SINO, T_GOSTEI];
function pill(x,y,w,h,cor){ X.beginPath(); X.roundRect(x,y,w,h,h/2); X.fillStyle=cor; X.fill(); }
function ripple(cx,cy,t,t0){ const s=seg(t,t0,t0+0.6); if(s<=0||s>=1) return;
  X.beginPath(); X.arc(cx,cy,20+120*ease(s),0,6.283); X.strokeStyle=`rgba(255,255,255,${.6*(1-s)})`; X.lineWidth=6; X.stroke(); }
function sino(cx,cy,t,ativo,tr){
  X.save(); X.translate(cx,cy);
  const w = tr>0 && tr<1 ? Math.sin(tr*30)*0.45*(1-tr) : 0; X.rotate(w);
  X.fillStyle = ativo ? '#f1d27a' : '#e9e9e9';
  X.beginPath(); X.moveTo(-26,14); X.quadraticCurveTo(-26,-30,0,-32); X.quadraticCurveTo(26,-30,26,14); X.lineTo(32,22); X.lineTo(-32,22); X.closePath(); X.fill();
  X.beginPath(); X.arc(0,28,7,0,6.283); X.fill(); X.beginPath(); X.arc(0,-34,5,0,6.283); X.fill();
  if (ativo){ X.strokeStyle='#f1d27a'; X.lineWidth=4; X.lineCap='round';
    for (const s of [-1,1]){ X.beginPath(); X.arc(0,-4,46,s<0?Math.PI*0.95:-Math.PI*0.25,s<0?Math.PI*1.25:-Math.PI*0.05); X.stroke(); } }
  X.restore();
}
function polegar(cx,cy,ativo,pop){
  X.save(); X.translate(cx,cy); const sc=1+0.35*Math.sin(Math.PI*pop); X.scale(sc,sc);
  X.fillStyle = ativo ? '#3ea6ff' : '#e9e9e9';
  X.beginPath(); X.roundRect(-30,-4,14,34,3); X.fill();
  X.beginPath(); X.moveTo(-12,-4); X.lineTo(0,-30); X.quadraticCurveTo(8,-38,12,-28); X.lineTo(8,-8); X.lineTo(28,-8);
  X.quadraticCurveTo(38,-6,34,6); X.lineTo(28,26); X.quadraticCurveTo(26,30,20,30); X.lineTo(-12,30); X.closePath(); X.fill();
  X.restore();
}
window.render = function(t){
  fundo(t, .35); particulas(t, .55, 0);
  const ap = ease(seg(t,0,0.8)), sai = seg(t, DUR-0.7, DUR);
  X.save(); X.globalAlpha = ap*(1-sai);
  const cx=W/2, cy=H*.42, sc = .92+.08*ap;
  X.translate(cx,cy); X.scale(sc,sc); X.translate(-cx,-cy);
  // cartão
  X.fillStyle='rgba(20,18,16,.78)'; X.beginPath(); X.roundRect(cx-560,cy-210,1120,420,36); X.fill();
  X.strokeStyle='rgba(214,166,78,.45)'; X.lineWidth=2; X.stroke();
  // avatar
  X.beginPath(); X.arc(cx-390,cy-60,92,0,6.283); X.fillStyle='#0d0b09'; X.fill(); X.strokeStyle=ouro(cx-480,cy-150,cx-300,cy+30); X.lineWidth=5; X.stroke();
  X.save(); X.translate(cx-390,cy-56); X.strokeStyle=ouro(-60,-40,60,40); X.lineWidth=5; X.lineJoin='round';
  X.beginPath(); X.moveTo(0,32); X.lineTo(0,-28); X.lineTo(-26,-36); X.lineTo(-58,-30); X.lineTo(-58,38); X.lineTo(-26,30); X.lineTo(0,32);
  X.lineTo(26,30); X.lineTo(58,38); X.lineTo(58,-30); X.lineTo(26,-36); X.lineTo(0,-28); X.stroke(); X.restore();
  // nome
  X.font="800 74px Cinzel"; X.fillStyle=ouro(cx-260,cy-130,cx+400,cy-40); X.fillText(NOME, cx-250, cy-58);
  X.font="300 34px Montserrat"; X.fillStyle='#d9cfbd'; X.fillText(USUARIO+'  ·  novos filmes toda semana', cx-248, cy+2);
  // botões
  const bx=cx-250, by=cy+70;
  const ins = t>=CL[0];
  ripple(bx+190,by+46,t,CL[0]);
  const pr0 = Math.max(0,1-Math.abs(t-CL[0])/0.12);
  X.save(); X.translate(bx+190,by+46); X.scale(1-0.06*pr0,1-0.06*pr0); X.translate(-(bx+190),-(by+46));
  pill(bx,by,380,92, ins ? '#3a3a3a' : '#cc1a1a');
  X.font="800 36px Montserrat"; X.fillStyle= ins ? '#cfcfcf' : '#fff'; X.textAlign='center';
  X.fillText(ins ? 'INSCRITO ✓' : 'INSCREVER-SE', bx+190, by+59); X.textAlign='left'; X.restore();
  // sino
  pill(bx+405,by,92,92,'#2a2a2a'); ripple(bx+451,by+46,t,CL[1]);
  sino(bx+451,by+44,t, t>=CL[1], seg(t,CL[1],CL[1]+1.2));
  // gostei
  pill(bx+522,by,92,92,'#2a2a2a'); ripple(bx+568,by+46,t,CL[2]);
  polegar(bx+568,by+48, t>=CL[2], seg(t,CL[2],CL[2]+0.35));
  X.restore();
  // frase
  const fa = ease(seg(t,CL[2]+0.4,CL[2]+1.3))*(1-sai);
  X.globalAlpha=fa; X.font="300 38px Montserrat"; X.fillStyle='#ece2ce'; X.textAlign='center';
  X.fillText(FRASE, W/2, H*.42+300); X.textAlign='left'; X.globalAlpha=1;
  // mão
  const alvo = [[W/2-250+200, H*.42+70+50],[W/2-250+455,H*.42+70+50],[W/2-250+572,H*.42+70+52]];
  let hx, hy;
  const entra=[W*0.78,H*1.15];
  const k0 = easeIO(seg(t,Math.max(0.6,CL[0]-1.6),CL[0]-0.05)), k1=easeIO(seg(t,CL[0]+0.35,CL[1]-0.05)), k2=easeIO(seg(t,CL[1]+0.4,CL[2]-0.05)), k3=easeIO(seg(t,CL[2]+0.5,CL[2]+1.3));
  hx = entra[0]+(alvo[0][0]-entra[0])*k0; hy = entra[1]+(alvo[0][1]-entra[1])*k0;
  hx += (alvo[1][0]-alvo[0][0])*k1; hy += (alvo[1][1]-alvo[0][1])*k1;
  hx += (alvo[2][0]-alvo[1][0])*k2; hy += (alvo[2][1]-alvo[1][1])*k2;
  hx += (entra[0]-alvo[2][0])*k3; hy += (entra[1]-alvo[2][1])*k3;
  const press = Math.max(...CL.map(c=>Math.max(0,1-Math.abs(t-c)/0.1)));
  X.save(); X.translate(hx,hy); X.scale(1.05-0.12*press,1.05-0.12*press); X.translate(-30,-4);
  X.shadowColor='rgba(0,0,0,.55)'; X.shadowBlur=24; X.shadowOffsetY=10;
  X.fillStyle='#ffffff'; X.fill(HAND); X.shadowBlur=0; X.shadowOffsetY=0;
  X.lineWidth=5; X.strokeStyle='#111'; X.stroke(HAND); X.restore();
  if (sai>0){ X.fillStyle=`rgba(0,0,0,${sai})`; X.fillRect(0,0,W,H); }
};
"""


def inscreva(destino: Path, voz: Path, t_inscrever: float, t_sino: float, t_gostei: float, dur: float,
             frase: str = "Toda semana, uma nova história dos livros mais lidos do mundo") -> Path:
    cfg = config()["canal"]
    extra = (f"const NOME={cfg['nome']!r}; const USUARIO={cfg.get('usuario', '')!r}; const FRASE={frase!r};"
             f"const T_INSCREVER={t_inscrever}; const T_SINO={t_sino}; const T_GOSTEI={t_gostei}; const DUR={dur};")
    m = sons.Mixer(dur)
    m.add(sons.whoosh(0.9, True), 0.05, 0.35)
    m.add(sons.reverb(sons.brilho(dur, 440), 3.0, 0.5), 0.0, 0.12)
    m.add(sons.clique(), t_inscrever, 0.9)
    m.add(sons.reverb(sons.brilho(1.2, 1760), 1.0, 0.4), t_inscrever + 0.05, 0.12)
    m.add(sons.clique(), t_sino, 0.9)
    m.add(sons.reverb(sons.sino(), 1.5, 0.3), t_sino + 0.04, 0.55, 0.15)
    m.add(sons.reverb(sons.sino(1.4, 1568), 1.5, 0.3), t_sino + 0.34, 0.35, -0.15)
    m.add(sons.clique(), t_gostei, 0.9)
    m.add(sons.reverb(sons.sininho_brilho(3, 0.6), 1.0, 0.4), t_gostei + 0.05, 0.18)
    from .montagem import _ler_audio
    v = _ler_audio(voz)
    m.add(v, 0.4, 1.6)
    audio = m.salvar(destino.with_suffix(".wav"), dur)
    renderizar(_pagina(INSCREVA_JS, extra), dur, destino, audio)
    audio.unlink()
    return destino
