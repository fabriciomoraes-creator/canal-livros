#!/usr/bin/env bash
# Grava no repositório a agenda, a fila, o histórico e as bíblias (não grava vídeos).
set -e
git config user.name "robo-do-canal"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add dados livros 2>/dev/null || true
if git diff --cached --quiet; then echo "nada a salvar"; exit 0; fi
git commit -q -m "$1"
for i in 1 2 3; do
  git pull -q --rebase && git push -q && exit 0
  sleep 5
done
