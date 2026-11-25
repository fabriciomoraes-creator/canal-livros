"""Gera de novo a vinheta e a tela de inscrição (use se mudar o nome ou o slogan do canal).

Precisa do navegador do Playwright. No GitHub: Actions > Gerar vinhetas > Run workflow.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import animacao, narracao  # noqa: E402
from canal.util import RAIZ, config  # noqa: E402

A = RAIZ / "assets"
nome = config()["canal"]["nome"]
fala = (f"Se essa história te marcou, inscreva-se no {nome}... e ative o sininho. "
        "Toda semana, uma nova história dos livros mais lidos do mundo, contada como cinema.")
palavras = asyncio.run(narracao._edge(fala, A / "cta_voz.mp3", config()["narracao"]["voz_edge"], "+0%"))


def quando(prefixo: str, padrao: float) -> float:
    p = next((w for w in palavras if w["p"].lower().startswith(prefixo)), None)
    return round(p["ini"] + 0.4, 2) if p else padrao


t_ins, t_sino = quando("inscreva", 2.3), quando("sininho", 4.65)
dur = palavras[-1]["fim"] + 1.8 if palavras else 12.0
animacao.vinheta(A / "vinheta.mp4")
animacao.inscreva(A / "inscreva.mp4", A / "cta_voz.mp3", t_ins, t_sino, t_sino + 1.5, round(dur, 1))
print("Vinheta e tela de inscrição geradas em assets/")
