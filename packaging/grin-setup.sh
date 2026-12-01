#!/bin/bash
# GRIN Reels / Губка Спанч — © 2026 Ernest Grin (GRIN studio). All rights reserved.
# One-time setup for the chat skill. Safe to run every time: does nothing if all is ready.
#   bash <skill folder>/grin-setup.sh [--studio]
# - unpacks engine.tar.gz (next to this script) into a PERMANENT folder ~/.grin-reels/engine
#   (not /tmp: on a Mac the chat's scratch folder is cleaned), and links ./grin to it;
# - then setup_env.sh (inside the engine) finds or installs Python, the packages and ffmpeg/ffprobe,
#   all inside ~/.grin-reels, and links them into ~/.grin-reels/bin.
# Prints ONE json line. Details go to ~/.grin-reels/setup.log.
# Works the same when started from bash or zsh (no shell globs anywhere).

SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
G="${GRIN_HOME:-$HOME/.grin-reels}"
# a sandbox that can't write to the home folder: keep everything next to the chat's files instead
{ mkdir -p "$G" && touch "$G/.w"; } 2>/dev/null || G="$PWD/.grin-reels"
export GRIN_HOME="$G"
ENG="$G/engine"
LOG="$G/setup.log"
mkdir -p "$ENG"
: >"$LOG"

say() { printf '%s\n' "$1"; exit "${2:-0}"; }
fail() { say "{\"error\": \"$1\", \"hint\": \"$2\"}" 1; }

# ---------- 1. engine: unpack once, refresh when the skill is updated ----------
TGZ="$SRC/engine.tar.gz"
[ -f "$TGZ" ] || fail "no_engine" "engine.tar.gz не найден рядом с grin-setup.sh: переустановите скилл (Customize → Skills)"
STAMP="$(cksum <"$TGZ" | cut -d' ' -f1)"
if [ "$(cat "$ENG/.stamp" 2>/dev/null)" != "$STAMP" ]; then
  tar xzf "$TGZ" -C "$ENG" >>"$LOG" 2>&1 || fail "unpack" "не получилось распаковать движок, места на диске хватает?"
  echo "$STAMP" >"$ENG/.stamp"
fi
# ./grin in the current folder -> the permanent engine (an old real ./grin folder gets the fresh code too)
if [ -d grin ] && [ ! -L grin ]; then
  [ "$(cat grin/.stamp 2>/dev/null)" = "$STAMP" ] || { tar xzf "$TGZ" -C grin >>"$LOG" 2>&1; echo "$STAMP" >grin/.stamp; }
else
  ln -sfn "$ENG" grin
fi

# ---------- 2. python, packages, ffmpeg ----------
exec bash "$ENG/setup_env.sh" "$@"
