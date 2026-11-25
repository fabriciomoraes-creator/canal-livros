#!/usr/bin/env bash
# Grava no repositório a agenda, a fila, o histórico e os roteiros (não grava vídeos).
# Se outra parte do robô gravou ao mesmo tempo, junta as duas versões sem perder nada.
set -u
git config user.name "robo-do-canal"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add dados livros 2>/dev/null || true
if git diff --cached --quiet; then echo "nada a salvar"; exit 0; fi
git commit -q -m "$1"
for i in 1 2 3 4 5; do
  git fetch -q origin main
  if git rebase -q origin/main; then
    git push -q origin HEAD:main && echo "salvo" && exit 0
  else
    for f in $(git diff --name-only --diff-filter=U); do
      if [[ "$f" == dados/* ]]; then
        git show ":2:$f" > /tmp/remoto.json 2>/dev/null || echo "null" > /tmp/remoto.json
        git show ":3:$f" > /tmp/nosso.json 2>/dev/null || echo "null" > /tmp/nosso.json
        python scripts/mesclar_dados.py "$f" /tmp/remoto.json /tmp/nosso.json
      else
        git checkout --theirs -- "$f"
      fi
      git add "$f"
    done
    GIT_EDITOR=true git rebase --continue && git push -q origin HEAD:main && echo "salvo (mesclado)" && exit 0
  fi
  sleep $((i * 5))
done
echo "não consegui salvar o estado"; exit 1
