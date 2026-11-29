#!/usr/bin/env bash
# Procura trechos congelados (imagem parada) e silenciosos num vídeo, e buracos no tempo dos quadros.
# uso: bash scripts/diagnosticar_video.sh video.mp4
set -u
V="$1"
echo "== $V"
ffprobe -v error -show_entries format=duration:stream=index,codec_type,duration,nb_frames,r_frame_rate -of compact "$V"
echo "== buracos no tempo do vídeo (> 0,5 s entre quadros)"
ffprobe -v error -select_streams v:0 -show_entries packet=pts_time -of csv=p=0 "$V" | sort -n | awk 'NR>1 && $1-p>0.5 {printf "  buraco de %.1f s em %d:%05.2f\n", $1-p, p/60, p%60} {p=$1}'
echo "== buracos no tempo do áudio (> 0,5 s)"
ffprobe -v error -select_streams a:0 -show_entries packet=pts_time -of csv=p=0 "$V" | sort -n | awk 'NR>1 && $1-p>0.5 {printf "  buraco de %.1f s em %d:%05.2f\n", $1-p, p/60, p%60} {p=$1}'
echo "== imagem congelada (>= 8 s) e silêncio (>= 4 s)"
ffmpeg -hide_banner -nostats -i "$V" -vf "scale=320:-2,freezedetect=n=0.002:d=8" -af "silencedetect=n=-45dB:d=4" -f null - 2>&1 \
  | grep -E "freeze_start|freeze_duration|silence_start|silence_duration" | sed 's/^\[.*\] /  /'
