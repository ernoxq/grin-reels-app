#!/bin/bash
# GRIN Reels — © 2026 Ernest Grin. One quiet command for the chat skill.
# usage: bash run.sh FILES... [--all-talking | --talking a.MOV b.MOV] [--lang ro] [--script s.txt] [--title "..."] [--out jobs/x]
# Prints ONE json line at the end. Everything else goes to grin.log (read it only if something failed).
cd -P "$(dirname "$0")"
H="$(dirname "$PWD")"; [ "$(basename "$H")" = ".grin-reels" ] && export GRIN_HOME="$H"   # engine unpacked by grin-setup.sh
export PATH="${GRIN_HOME:-$HOME/.grin-reels}/bin:$PATH"   # python + ffmpeg from setup_env.sh (engine lives in <home>/engine)
LOG="$PWD/grin.log"
ready() { python3 -c "import faster_whisper, av, numpy, PIL, fontTools, cv2" 2>/dev/null && command -v ffprobe >/dev/null; }
if ! ready; then
  R="$(bash setup_env.sh 2>>"$LOG")"
  ready || { echo "$R"; exit 1; }
fi
python3 -m autocut auto "$@" 2>>"$LOG"
