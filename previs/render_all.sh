#!/usr/bin/env bash
# 4컷 .blend 저장 + PNG 시퀀스 렌더 + MP4 인코딩.
# 사용: PY=<bpy가 설치된 python> ./render_all.sh   (기본: python3)
#   Blender 앱으로 돌릴 땐: blender -b -P build_previs.py -- <cut> <outdir>
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-python3}"
OUT="$(pwd)"
for c in 1 2 3 4; do
  ( "$PY" build_previs.py "$c" "$OUT" > "render_cut$c.log" 2>&1 \
    && ffmpeg -loglevel error -y -framerate 24 -i "frames_cut$c/f_%04d.png" \
         -c:v libx264 -pix_fmt yuv420p -crf 18 -movflags +faststart "ybm_previs_cut$c.mp4" \
    && echo "cut$c done" ) || echo "cut$c FAILED (see render_cut$c.log)" &
done
wait
