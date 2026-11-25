"""Gera a vinheta e as duas telas de inscrição (meio e final) do canal.

Use se mudar o nome, o slogan ou os textos. Precisa do navegador do Playwright.
No GitHub: Actions > Gerar vinhetas > Run workflow.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canal import animacao, narracao  # noqa: E402
from canal.util import RAIZ, config  # noqa: E402

A = RAIZ / "assets"
NOME = config()["canal"]["nome"]
VOZ = config()["narracao"]["voz_edge"]

TELAS = {
    # depois da parte do livro, antes da história real
    "inscreva_meio": (
        f"Se você chegou até aqui, já entendeu por que esse livro mudou a cabeça de tanta gente. Mas espera: "
        f"na segunda parte, vem uma história real que prova que essas ideias funcionam de verdade, fora das páginas. "
        f"Antes disso, se inscreva no {NOME}... e ative o sininho. É isso que faz histórias como essa chegarem a mais pessoas.",
        "Logo depois: a história real que prova tudo isso"),
    # no fim do vídeo
    "inscreva": (
        f"E aí, gostou dessa história, e de ver como ela se conecta com o livro? Então se inscreva no {NOME}... "
        f"e ative o sininho, para não perder os próximos filmes. Toda semana, uma nova história dos livros mais lidos do mundo.",
        "Toda semana, uma nova história dos livros mais lidos do mundo"),
}


def gerar_tela(nome: str, fala: str, frase: str) -> None:
    voz = A / f"{nome}_voz.mp3"
    palavras = asyncio.run(narracao._edge(fala, voz, VOZ, "+0%"))

    def quando(prefixo: str, padrao: float) -> float:
        p = next((w for w in palavras if w["p"].lower().startswith(prefixo)), None)
        return round(p["ini"] + 0.4, 2) if p else padrao

    t_ins, t_sino = quando("inscreva", 2.3), quando("sininho", 4.65)
    dur = round((palavras[-1]["fim"] if palavras else 10) + 2.0, 1)
    animacao.inscreva(A / f"{nome}.mp4", voz, t_ins, t_sino, t_sino + 1.4, dur, frase)
    print(nome, dur, "s")


if __name__ == "__main__":
    if "--so-telas" not in sys.argv:
        animacao.vinheta(A / "vinheta.mp4")
    for nome, (fala, frase) in TELAS.items():
        gerar_tela(nome, fala, frase)
