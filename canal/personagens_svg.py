"""Opção (a) do visual: personagens desenhados em SVG, paramétricos e animados.

Cada personagem é definido por parâmetros (idade, pele, cabelo, roupa, acessório)
e pode aparecer com 7 expressões e 6 poses. Os mesmos parâmetros geram sempre
o MESMO desenho, então a consistência é de 100%.
Animações: piscar, falar (boca), respirar e gesticular (CSS, renderizado quadro a quadro).
"""
from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

PELES = {  # tom base, sombra
    "muito_clara": ("#f6d7c3", "#e2b59c"), "clara": ("#eec1a0", "#d39d7b"),
    "media": ("#d9a06f", "#b97f52"), "morena": ("#b87a4b", "#985f36"),
    "escura": ("#8a5634", "#6c3f23"), "muito_escura": ("#5c3a24", "#442817"),
}
EXPRESSOES = ["neutra", "feliz", "triste", "preocupada", "determinada", "surpresa", "pensativa"]
POSES = ["parada", "explicando", "bracos_cruzados", "apontando", "maos_na_cintura", "acenando"]


def _h(texto: str) -> int:
    return int(hashlib.md5(texto.encode()).hexdigest()[:8], 16)


def _escurecer(cor: str, f: float) -> str:
    c = cor.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


CORES = {"navy": "#1f2d4d", "blue": "#2f5d9c", "grey": "#5c6370", "charcoal": "#3a3d44", "black": "#1d1e22",
         "white": "#f2f2f2", "red": "#a8262e", "mustard": "#d7a531", "yellow": "#e3b93b", "green": "#3f6b4a",
         "olive": "#5d6b3a", "brown": "#6b4a2f", "beige": "#c9b08a", "burgundy": "#6e1f2e", "teal": "#2a7178"}


def de_ficha(ficha: str, nome: str = "") -> dict:
    """Cria os parâmetros de um personagem a partir da ficha em texto (sob demanda)."""
    f = ficha.lower()
    idade = int(m.group(1)) if (m := re.search(r"(\d{2})[- ]year", f)) else 35
    pele = ("muito_escura" if re.search(r"very dark|black (man|woman)|dark-skinned", f) else
            "escura" if "dark brown skin" in f or "african" in f else
            "morena" if re.search(r"warm brown|brown skin|brazilian|latin|indian", f) else
            "media" if re.search(r"olive skin|tan", f) else
            "muito_clara" if "pale" in f else "clara")
    mulher = bool(re.search(r"\b(woman|girl|she|lady|female)\b", f))
    cabelo = ("careca" if "bald" in f else "cacheado" if "curly" in f else
              "coque" if "bun" in f else "longo" if ("long" in f and "hair" in f) or (mulher and "short" not in f)
              else "curto")
    cor_cab = ("#e8e4dc" if re.search(r"white hair|grey hair|gray hair|silver", f) or idade >= 60 else
               "#c9a15b" if "blond" in f else "#7a3b1f" if re.search(r"red hair|ginger", f) else
               "#3b2a1e" if "brown hair" in f else "#1c1714")
    roupa = next((c for c in CORES if re.search(rf"\b{c}\b[^,.]*\b(suit|blazer|jacket|coat|dress|uniform|flight suit)", f)),
                 "navy" if "suit" in f else "olive" if "uniform" in f or "flight" in f else "teal")
    return {"nome": nome, "idade": idade, "pele": pele, "mulher": mulher, "cabelo": cabelo, "cor_cabelo": cor_cab,
            "roupa": CORES[roupa], "camisa": "#f2f2f2",
            "gravata": CORES["red"] if "red tie" in f else (CORES["burgundy"] if "tie" in f else None),
            "oculos": "glasses" in f, "barba": bool(re.search(r"beard|stubble", f)),
            "brincos": "earring" in f, "capacete": "helmet" in f}


# ---------------------------------------------------------------- desenho
def _olho(x, y, iris, exp, lado):
    sobr = {"preocupada": (-6 if lado < 0 else 6), "triste": (-8 if lado < 0 else 8),
            "determinada": (7 if lado < 0 else -7), "surpresa": 0}.get(exp, 0)
    sob_y = -16 if exp == "surpresa" else -12
    abert = 1.25 if exp == "surpresa" else 0.75 if exp in ("feliz",) else 1.0
    return f"""
  <g>
    <ellipse cx="{x}" cy="{y}" rx="10" ry="{7 * abert}" fill="#fbfbf8"/>
    <circle cx="{x + (2 if exp == 'pensativa' else 0)}" cy="{y - (3 if exp == 'pensativa' else 0)}" r="5.6" fill="{iris}"/>
    <circle cx="{x + (2 if exp == 'pensativa' else 0)}" cy="{y - (3 if exp == 'pensativa' else 0)}" r="2.8" fill="#111"/>
    <circle cx="{x + 2}" cy="{y - 2.5}" r="1.6" fill="#fff"/>
    <rect class="palpebra" x="{x - 12}" y="{y - 10}" width="24" height="20" fill="var(--pele)" style="transform-origin:{x}px {y - 9}px"/>
    <path d="M{x - 11},{y} Q{x},{y - 9 * abert} {x + 11},{y}" fill="none" stroke="#2b1d16" stroke-width="2.2" stroke-linecap="round"/>
    <path d="M{x - 12},{y + sob_y - sobr * lado * 0.0} L{x + 12},{y + sob_y + sobr * 0.5}" transform="rotate({sobr * lado} {x} {y + sob_y})"
      stroke="var(--cabelo-sobr)" stroke-width="4.5" stroke-linecap="round"/>
  </g>"""


def _boca(exp):
    formas = {
        "neutra": "M-13,0 Q0,4 13,0", "feliz": "M-16,-3 Q0,16 16,-3", "triste": "M-13,6 Q0,-5 13,6",
        "preocupada": "M-12,3 Q-6,-1 0,3 Q6,7 12,2", "determinada": "M-14,1 L14,-1",
        "surpresa": None, "pensativa": "M-10,2 Q4,5 14,-2",
    }
    if exp == "surpresa":
        return '<ellipse cx="0" cy="3" rx="7" ry="10" fill="#5a2320"/>'
    d = formas[exp]
    fill = 'fill="#fff" stroke="#6b2b26"' if exp == "feliz" else 'fill="none" stroke="#6b2b26"'
    return f'<path d="{d}" {fill} stroke-width="3.2" stroke-linecap="round"/>'


def _bracos(pose, roupa, pele, lado_esq=True):
    """Braço direito e esquerdo conforme a pose. O braço 'gesto' anima."""
    sombra = _escurecer(roupa, 0.75)
    mao = f'fill="{pele}" stroke="{_escurecer(pele, 0.8)}" stroke-width="1.5"'
    if pose == "bracos_cruzados":
        return f"""<path d="M-72,30 L-84,112 L40,96" stroke="{sombra}" stroke-width="30" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="46" cy="95" r="13" {mao}/>
<path d="M72,30 L84,118 L-40,106" stroke="{roupa}" stroke-width="30" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="-46" cy="105" r="13" {mao}/>"""
    if pose == "maos_na_cintura":
        return f"""<path d="M-72,30 L-105,95 L-62,135" stroke="{roupa}" stroke-width="30" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
<path d="M72,30 L105,95 L62,135" stroke="{roupa}" stroke-width="30" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
<circle cx="-60" cy="135" r="13" {mao}/><circle cx="60" cy="135" r="13" {mao}/>"""
    esq = f"""<path d="M-72,30 Q-92,110 -80,175" stroke="{sombra}" stroke-width="30" fill="none" stroke-linecap="round"/>
<circle cx="-80" cy="182" r="14" {mao}/>"""
    if pose == "parada":
        dir_ = f"""<path d="M72,30 Q92,110 80,175" stroke="{roupa}" stroke-width="30" fill="none" stroke-linecap="round"/>
<circle cx="80" cy="182" r="14" {mao}/>"""
    elif pose == "apontando":
        dir_ = f"""<g class="gesto" style="transform-origin:72px 30px"><path d="M72,30 L150,-10 L215,-40" stroke="{roupa}" stroke-width="30" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="222" cy="-44" r="14" {mao}/><path d="M228,-50 L252,-62" stroke="{pele}" stroke-width="8" stroke-linecap="round"/></g>"""
    elif pose == "acenando":
        dir_ = f"""<g class="aceno" style="transform-origin:72px 30px"><path d="M72,30 L135,-20 L150,-110" stroke="{roupa}" stroke-width="30" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="150" cy="-122" r="16" {mao}/></g>"""
    else:  # explicando
        dir_ = f"""<g class="gesto" style="transform-origin:72px 30px"><path d="M72,30 Q110,110 150,70" stroke="{roupa}" stroke-width="30" fill="none" stroke-linecap="round"/>
<ellipse cx="160" cy="60" rx="16" ry="13" {mao}/></g>"""
    return esq + dir_


def _cabelo(p, fundo: bool):
    c, estilo = p["cor_cabelo"], p["cabelo"]
    esc = _escurecer(c, 0.7)
    if estilo == "careca":
        return "" if fundo else f'<path d="M-62,-30 Q-66,-62 -55,-70 M62,-30 Q66,-62 55,-70" stroke="{c}" stroke-width="7" fill="none" opacity=".7"/>'
    if fundo:
        if estilo == "longo":
            return f'<path d="M-72,-40 Q-85,60 -60,130 L60,130 Q85,60 72,-40 Z" fill="{esc}"/>'
        if estilo == "cacheado":
            return "".join(f'<circle cx="{x}" cy="{y}" r="22" fill="{esc}"/>' for x, y in
                           [(-70, -10), (-78, 25), (-72, 60), (70, -10), (78, 25), (72, 60), (-55, 85), (55, 85)])
        return ""
    if estilo == "cacheado":
        bolas = [(-55, -70), (-30, -88), (0, -94), (30, -88), (55, -70), (-70, -45), (70, -45), (-42, -80), (42, -80)]
        return "".join(f'<circle cx="{x}" cy="{y}" r="24" fill="{c}"/><circle cx="{x - 6}" cy="{y - 7}" r="7" fill="{_escurecer(c, 1.35) if c != "#1c1714" else "#3a2c24"}" opacity=".5"/>'
                       for x, y in bolas)
    if estilo == "coque":
        return (f'<circle cx="0" cy="-108" r="28" fill="{c}"/>'
                f'<path d="M-66,-25 Q-70,-95 0,-98 Q70,-95 66,-25 Q50,-70 0,-72 Q-50,-70 -66,-25Z" fill="{c}"/>')
    if estilo == "longo":
        return f'<path d="M-68,-10 Q-75,-100 0,-100 Q75,-100 68,-10 Q60,-60 10,-70 Q-30,-55 -68,-10Z" fill="{c}"/>'
    return (f'<path d="M-66,-28 Q-72,-100 0,-102 Q72,-100 66,-28 Q60,-62 30,-70 Q-10,-58 -40,-70 Q-60,-60 -66,-28Z" fill="{c}"/>'
            f'<path d="M-40,-85 Q0,-98 40,-85" stroke="{_escurecer(c, 1.4) if c != "#1c1714" else "#40322a"}" stroke-width="4" fill="none" opacity=".5"/>')


def personagem(p: dict, exp: str = "neutra", pose: str = "parada", falando: bool = False,
               x: float = 0, y: float = 0, escala: float = 1.0, uid: str = "a") -> str:
    pele, pele_s = PELES[p["pele"]]
    roupa = p["roupa"]
    iris = "#4a2f1d"
    rugas = p["idade"] >= 50
    tronco_w = 72 if p.get("mulher") else 80
    gola = (f'<path d="M-30,-8 L0,40 L30,-8 Z" fill="{p["camisa"]}"/>'
            + (f'<path d="M-7,0 L7,0 L10,55 L0,68 L-10,55 Z" fill="{p["gravata"]}"/>' if p.get("gravata") else ""))
    lapela = (f'<path d="M-30,-8 L-12,45 L-40,10 Z" fill="{_escurecer(roupa, 0.8)}"/>'
              f'<path d="M30,-8 L12,45 L40,10 Z" fill="{_escurecer(roupa, 0.8)}"/>')
    oculos = ('<g fill="none" stroke="#222" stroke-width="2.6"><rect x="-38" y="-14" width="28" height="20" rx="7"/>'
              '<rect x="10" y="-14" width="28" height="20" rx="7"/><path d="M-10,-6 L10,-6"/></g>') if p.get("oculos") else ""
    barba = (f'<path d="M-52,10 Q-50,70 0,78 Q50,70 52,10 Q40,40 0,44 Q-40,40 -52,10Z" fill="{p["cor_cabelo"]}" opacity=".9"/>'
             if p.get("barba") else "")
    brincos = ('<circle cx="-62" cy="18" r="5" fill="none" stroke="#d4af37" stroke-width="2.5"/>'
               '<circle cx="62" cy="18" r="5" fill="none" stroke="#d4af37" stroke-width="2.5"/>') if p.get("brincos") else ""
    capacete = (f'<path d="M-72,-10 Q-80,-110 0,-112 Q80,-110 72,-10 L60,5 L-60,5 Z" fill="#4a4f55"/>'
                f'<path d="M-58,-20 Q0,-40 58,-20 L52,18 Q0,30 -52,18 Z" fill="#14161a" opacity=".92"/>'
                f'<path d="M-40,-14 Q0,-28 30,-16" stroke="#7c8a99" stroke-width="3" fill="none" opacity=".6"/>') if p.get("capacete") else ""
    rosto_rugas = (f'<path d="M-30,32 Q-36,40 -32,48 M30,32 Q36,40 32,48" stroke="{pele_s}" stroke-width="2" fill="none"/>'
                   f'<path d="M-22,-30 L22,-30" stroke="{pele_s}" stroke-width="1.6" opacity=".6"/>') if rugas else ""
    boca_cls = "boca falando" if falando else "boca"
    return f"""
<g transform="translate({x},{y}) scale({escala})" style="--pele:{pele};--cabelo-sobr:{_escurecer(p['cor_cabelo'], 0.85) if p['cabelo'] != 'careca' else _escurecer(pele, 0.6)}">
 <ellipse cx="0" cy="335" rx="120" ry="18" fill="#000" opacity=".35"/>
 <g class="respira">
  <!-- pernas -->
  <path d="M-40,200 L-44,325 M40,200 L44,325" stroke="{p.get('calca', '#2b2e36')}" stroke-width="40" stroke-linecap="round"/>
  <ellipse cx="-48" cy="330" rx="26" ry="10" fill="#151515"/><ellipse cx="48" cy="330" rx="26" ry="10" fill="#151515"/>
  <!-- tronco -->
  <path d="M-{tronco_w},40 Q-{tronco_w + 6},-10 -40,-12 L40,-12 Q{tronco_w + 6},-10 {tronco_w},40 L{tronco_w - 8},215 L-{tronco_w - 8},215 Z" fill="{roupa}"/>
  <path d="M{tronco_w - 20},0 Q{tronco_w + 4},60 {tronco_w - 10},215 L{tronco_w - 30},215 Z" fill="#000" opacity=".18"/>
  {gola}{lapela}
  {_bracos(pose, roupa, pele)}
  <!-- pescoço e cabeça -->
  <g transform="translate(0,-92) scale(0.8)"><g class="cabeca" style="transform-origin:0px 60px">
   <rect x="-17" y="50" width="34" height="50" fill="{pele_s}"/>
   {_cabelo(p, True)}
   <ellipse cx="-66" cy="0" rx="10" ry="15" fill="{pele_s}"/><ellipse cx="66" cy="0" rx="10" ry="15" fill="{pele_s}"/>
   <path d="M-64,-30 Q-66,50 -30,70 Q0,84 30,70 Q66,50 64,-30 Q60,-88 0,-90 Q-60,-88 -64,-30Z" fill="{pele}"/>
   <path d="M40,-70 Q66,-40 62,10 Q58,52 28,72 Q50,30 40,-70Z" fill="{pele_s}" opacity=".55"/>
   <ellipse cx="-38" cy="24" rx="12" ry="7" fill="#e07a6a" opacity="{0.28 if exp == 'feliz' else 0.12}"/>
   <ellipse cx="38" cy="24" rx="12" ry="7" fill="#e07a6a" opacity="{0.28 if exp == 'feliz' else 0.12}"/>
   {_olho(-24, -4, iris, exp, -1)}{_olho(24, -4, iris, exp, 1)}
   <path d="M2,0 Q-8,26 -6,30 Q2,34 10,29" fill="none" stroke="{pele_s}" stroke-width="3" stroke-linecap="round"/>
   {rosto_rugas}{barba}
   <g transform="translate(0,48)"><g class="{boca_cls}" style="transform-origin:0px 2px">{_boca(exp)}</g></g>
   {brincos}{_cabelo(p, False)}{oculos}{capacete}
  </g></g>
 </g>
</g>"""


# ---------------------------------------------------------------- cenários
def cenario(tipo: str) -> str:
    if tipo == "escritorio":
        janelas = "".join(f'<rect x="{x}" y="120" width="250" height="520" fill="url(#ceu)"/>' for x in range(80, 1900, 300))
        luzes = "".join(f'<rect x="{(i * 97) % 1880 + 40}" y="{380 + (i * 53) % 230}" width="10" height="16" fill="#f7d48a" opacity="{0.4 + (i % 5) / 10}"/>' for i in range(90))
        return f"""<defs><linearGradient id="ceu" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d1b33"/><stop offset="1" stop-color="#2c3e63"/></linearGradient>
<radialGradient id="luz" cx=".5" cy=".3" r=".8"><stop offset="0" stop-color="#3b3f4a"/><stop offset="1" stop-color="#16181d"/></radialGradient></defs>
<rect width="1920" height="1080" fill="url(#luz)"/>{janelas}{luzes}
<path d="M0,640 L1920,640 L1920,1080 L0,1080Z" fill="#3a2f28"/><path d="M0,640 L1920,640" stroke="#5a4a3e" stroke-width="6"/>
<rect x="1250" y="700" width="560" height="26" fill="#6b4f3a"/><rect x="1270" y="726" width="18" height="200" fill="#4a3628"/><rect x="1772" y="726" width="18" height="200" fill="#4a3628"/>
<rect x="1420" y="610" width="200" height="120" rx="6" fill="#1b1e24"/><rect x="1430" y="620" width="180" height="96" fill="#4f7cc4" opacity=".6"/>"""
    if tipo == "fabrica":
        return """<defs><linearGradient id="fb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b4048"/><stop offset="1" stop-color="#1c1f24"/></linearGradient></defs>
<rect width="1920" height="1080" fill="url(#fb)"/>""" + "".join(
            f'<rect x="{x}" y="60" width="160" height="260" fill="#a9b7c6" opacity=".35"/><path d="M{x},60 L{x + 160},320" stroke="#000" opacity=".1"/>' for x in range(60, 1900, 240)) + \
            "".join(f'<polygon points="{x},60 {x + 160},60 {x + 420},1080 {x - 120},1080" fill="#cfd8e0" opacity=".04"/>' for x in range(60, 1900, 480)) + \
            """<rect x="0" y="700" width="1920" height="380" fill="#2a2c30"/>
<rect x="120" y="460" width="420" height="250" rx="12" fill="#4a5361"/><rect x="160" y="500" width="120" height="80" fill="#2d6d8a"/><circle cx="430" cy="560" r="55" fill="#2f353d" stroke="#6a7482" stroke-width="10"/>
<rect x="1380" y="420" width="440" height="290" rx="12" fill="#4f5866"/><rect x="1420" y="460" width="360" height="40" fill="#c7a33a"/>"""
    if tipo == "savana":
        return """<defs><linearGradient id="sv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a1430"/><stop offset=".55" stop-color="#c2562b"/><stop offset=".7" stop-color="#e59a45"/></linearGradient></defs>
<rect width="1920" height="1080" fill="url(#sv)"/><circle cx="1400" cy="700" r="90" fill="#ffd27a" opacity=".85"/>
<path d="M0,760 Q480,700 960,750 T1920,740 L1920,1080 L0,1080Z" fill="#20160f"/>
<path d="M300,760 L310,600 M220,610 Q310,560 400,610 Q310,590 220,610" stroke="#140d08" stroke-width="14" fill="#140d08"/>
<path d="M1650,750 L1660,560 M1540,575 Q1660,510 1780,575 Q1660,550 1540,575" stroke="#140d08" stroke-width="16" fill="#140d08"/>"""
    return """<defs><radialGradient id="nt" cx=".5" cy=".2" r=".9"><stop offset="0" stop-color="#2a3550"/><stop offset="1" stop-color="#07090f"/></radialGradient></defs>
<rect width="1920" height="1080" fill="url(#nt)"/><path d="M0,800 L300,520 L520,700 L800,450 L1100,720 L1400,500 L1700,690 L1920,560 L1920,1080 L0,1080Z" fill="#0c0f16"/>"""


CENARIO_POR_PALAVRA = [("office", "escritorio"), ("factory", "fabrica"), ("savanna", "savana"), ("prehistoric", "savana"),
                       ("night", "noite"), ("mountain", "noite")]

CSS = """
@keyframes piscar { 0%,93%,100% { transform: scaleY(0) } 96% { transform: scaleY(1) } }
@keyframes falar { 0%,100% { transform: scaleY(1) } 25% { transform: scaleY(.45) } 50% { transform: scaleY(1.25) } 75% { transform: scaleY(.7) } }
@keyframes respirar { 0%,100% { transform: translateY(0) } 50% { transform: translateY(-3px) } }
@keyframes gesto { 0%,100% { transform: rotate(0deg) } 50% { transform: rotate(-9deg) } }
@keyframes aceno { 0%,100% { transform: rotate(0deg) } 50% { transform: rotate(-14deg) } }
@keyframes cabeca { 0%,100% { transform: rotate(0deg) } 30% { transform: rotate(2deg) } 70% { transform: rotate(-1.5deg) } }
.palpebra { transform: scaleY(0); animation: piscar 4.2s infinite; }
.falando { animation: falar .32s infinite; }
.respira { animation: respirar 3.6s ease-in-out infinite; }
.gesto { animation: gesto 2.4s ease-in-out infinite; }
.aceno { animation: aceno .9s ease-in-out infinite; }
.cabeca { animation: cabeca 5s ease-in-out infinite; }
"""


def cena_svg(personagens: list[tuple[dict, str, str, bool]], tipo_cenario: str, legenda: str = "") -> str:
    n = len(personagens)
    corpo = []
    for i, (p, exp, pose, fala) in enumerate(personagens):
        x = 960 if n == 1 else 560 + i * (800 / max(1, n - 1))
        corpo.append(personagem(p, exp, pose, fala, x=x, y=470, escala=1.25, uid=str(i)))
    leg = (f'<text x="960" y="1030" text-anchor="middle" font-family="DejaVu Sans" font-size="34" fill="#fff" '
           f'opacity=".85">{legenda}</text>') if legenda else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080">
<style>{CSS}</style>
{cenario(tipo_cenario)}
<rect width="1920" height="1080" fill="url(#vinheta)"/>
<defs><radialGradient id="vinheta" cx=".5" cy=".5" r=".75"><stop offset=".6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".55"/></radialGradient></defs>
{''.join(corpo)}{leg}
</svg>"""


# ---------------------------------------------------------------- renderização
def _html(svg: str) -> str:
    return f"<!doctype html><html><body style='margin:0;background:#000'>{svg}</body></html>"


def png(svg: str, destino: Path) -> Path:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.set_content(_html(svg))
        pg.evaluate("document.getAnimations().forEach(a => { a.pause(); a.currentTime = 300; })")
        pg.screenshot(path=str(destino), type="jpeg", quality=93)
        b.close()
    return destino


def video(svg: str, segundos: float, destino: Path, fps: int = 24) -> Path:
    """Renderiza a animação quadro a quadro (determinístico) e junta com FFmpeg."""
    from playwright.sync_api import sync_playwright
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
                             "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(destino)],
                            stdin=subprocess.PIPE)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.set_content(_html(svg))
        pg.evaluate("document.getAnimations().forEach(a => a.pause())")
        for i in range(int(segundos * fps)):
            pg.evaluate(f"document.getAnimations().forEach(a => a.currentTime = {i * 1000 / fps})")
            proc.stdin.write(pg.screenshot(type="jpeg", quality=90))
        b.close()
    proc.stdin.close()
    proc.wait()
    return destino


def renderizar_cena(cena: dict, biblia: dict, destino: Path) -> bool:
    """Usado pelo pipeline quando o estilo escolhido é 'svg'."""
    try:
        pers = {p["id"]: p for p in biblia.get("personagens", [])}
        cens = {s["id"]: s for s in biblia.get("cenarios", [])}
        texto = (cena.get("visual", "") + " " + cens.get(cena.get("cenario"), {}).get("ficha", "")).lower()
        tipo = next((t for k, t in CENARIO_POR_PALAVRA if k in texto), "escritorio")
        lista = []
        for i, pid in enumerate(cena.get("personagens", [])[:3]):
            if pid not in pers:
                continue
            p = pers[pid].get("svg") or de_ficha(pers[pid]["ficha"], pers[pid].get("nome", ""))
            exp = cena.get("expressao") or EXPRESSOES[_h(cena["id"] + pid) % len(EXPRESSOES)]
            pose = cena.get("pose") or POSES[_h(pid + cena["id"]) % len(POSES)]
            lista.append((p, exp, pose, i == 0))
        png(cena_svg(lista, tipo), destino)
        return True
    except Exception as e:  # sem navegador etc.: o pipeline cai para a IA/cartão
        print("SVG falhou:", e)
        return False
