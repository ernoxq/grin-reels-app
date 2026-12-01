#!/bin/bash
# GRIN Reels — © 2026 Ernest Grin (GRIN studio). All rights reserved.
# Python + engine packages + ffmpeg/ffprobe, kept in ~/.grin-reels (permanent, never /tmp).
# Called by the skill's grin-setup.sh and by run.sh when something is missing. Safe to re-run.
#   bash setup_env.sh [--studio]      prints ONE json line
G="${GRIN_HOME:-$HOME/.grin-reels}"
# a sandbox that can't write to the home folder: keep everything next to the chat's files instead
{ mkdir -p "$G" && touch "$G/.w"; } 2>/dev/null || G="$PWD/.grin-reels"
export GRIN_HOME="$G"
BIN="$G/bin"
LOG="$G/setup.log"
mkdir -p "$BIN"
export PATH="$BIN:$PATH"
STUDIO=0; [ "${1:-}" = "--studio" ] && STUDIO=1
OS="$(uname -s)"; ARCH="$(uname -m)"
say() { printf '%s\n' "$1"; exit "${2:-0}"; }
fail() { say "{\"error\": \"$1\", \"hint\": \"$2\"}" 1; }

# ---------- 2. python ----------
pyok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; }
PY=""
if [ "$OS" = "Darwin" ]; then
  # never touch /usr/bin/python3 without the Command Line Tools: it opens an install dialog
  for c in "$G/venv/bin/python" /opt/homebrew/bin/python3 /usr/local/bin/python3 "$G/python/bin/python3"; do
    pyok "$c" && { PY="$c"; break; }
  done
  [ -z "$PY" ] && xcode-select -p >/dev/null 2>&1 && pyok /usr/bin/python3 && PY=/usr/bin/python3
  if [ -z "$PY" ]; then  # portable Python from GitHub (python-build-standalone), into ~/.grin-reels/python
    A=aarch64; [ "$ARCH" = "x86_64" ] && A=x86_64
    URL="$(curl -fsSL https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest 2>>"$LOG" \
      | grep -o "https://[^\"]*cpython-3\.12\.[0-9]*+[0-9]*-$A-apple-darwin-install_only\.tar\.gz" | head -1)"
    [ -n "$URL" ] || fail "no_python" "нет Python и не получилось его скачать: проверьте интернет и повторите"
    rm -rf "$G/python"
    curl -fsSL "$URL" 2>>"$LOG" | tar xz -C "$G" >>"$LOG" 2>&1
    pyok "$G/python/bin/python3" || fail "no_python" "Python не скачался до конца: повторите"
    PY="$G/python/bin/python3"
  fi
  # own venv: no "externally managed" errors, nothing touches the system Python
  if [ "$PY" != "$G/venv/bin/python" ]; then
    "$PY" -m venv --clear "$G/venv" >>"$LOG" 2>&1 || fail "venv" "не получилось создать окружение Python"
    PY="$G/venv/bin/python"
  fi
  PIP=("$PY" -m pip install -q)
else  # Claude's cloud workspace (Linux)
  SYS_PATH="$(printf '%s' "$PATH" | tr ':' '\n' | grep -vxF "$BIN" | paste -sd: -)"  # skip our own links
  for c in python3 python; do c="$(PATH="$SYS_PATH" command -v "$c")"; [ -n "$c" ] && pyok "$c" && { PY="$c"; break; }; done
  [ -n "$PY" ] || fail "no_python" "нет Python 3.9+"
  PIP=("$PY" -m pip install -q --break-system-packages)
fi
ln -sfn "$PY" "$BIN/python"; ln -sfn "$PY" "$BIN/python3"
printf '#!/bin/bash\nexec "%s" -m pip "$@"\n' "$PY" >"$BIN/pip"; chmod +x "$BIN/pip"; cp "$BIN/pip" "$BIN/pip3"

# ---------- 3. packages (once per engine version) ----------
NEED='numpy Pillow fonttools faster-whisper av<16 opencv-python-headless'
CHECK='import faster_whisper, av, numpy, PIL, fontTools, cv2'
if [ "$STUDIO" = 1 ]; then NEED="$NEED resvg-py onnxruntime pycapcut"; CHECK="$CHECK, resvg_py, onnxruntime"; fi
if ! "$PY" -c "$CHECK" >/dev/null 2>&1; then
  # shellcheck disable=SC2086
  "${PIP[@]}" $NEED >>"$LOG" 2>&1 || "${PIP[@]}" $NEED >>"$LOG" 2>&1
  "$PY" -c "$CHECK" >>"$LOG" 2>&1 || fail "packages" "библиотеки Python не встали, повторите через минуту (нужен интернет)"
fi

# ---------- 4. ffmpeg + ffprobe ----------
have_ff() { "$BIN/ffmpeg" -version >/dev/null 2>&1 && "$BIN/ffprobe" -version >/dev/null 2>&1; }
if ! have_ff; then
  for d in /opt/homebrew/bin /usr/local/bin /usr/bin; do
    if [ -x "$d/ffmpeg" ] && [ -x "$d/ffprobe" ]; then ln -sfn "$d/ffmpeg" "$BIN/ffmpeg"; ln -sfn "$d/ffprobe" "$BIN/ffprobe"; break; fi
  done
fi
if ! have_ff && [ "$OS" != "Darwin" ] && command -v apt-get >/dev/null 2>&1; then
  apt-get install -y -qq ffmpeg >>"$LOG" 2>&1 && { ln -sfn /usr/bin/ffmpeg "$BIN/ffmpeg"; ln -sfn /usr/bin/ffprobe "$BIN/ffprobe"; }
fi
if ! have_ff; then  # static ffmpeg + ffprobe from GitHub, kept inside ~/.grin-reels
  "${PIP[@]}" static-ffmpeg >>"$LOG" 2>&1
  FF="$("$PY" -c 'from static_ffmpeg import run; print("\n".join(run.get_or_fetch_platform_executables_else_raise()))' 2>>"$LOG" | tail -2)"  # it also prints "Extracting …"
  F1="$(printf '%s\n' "$FF" | sed -n 1p)"; F2="$(printf '%s\n' "$FF" | sed -n 2p)"
  [ -n "$F1" ] && ln -sfn "$F1" "$BIN/ffmpeg"; [ -n "$F2" ] && ln -sfn "$F2" "$BIN/ffprobe"
  have_ff || fail "no_ffmpeg" "ffmpeg не скачался, повторите через минуту (нужен интернет)"
fi

say "{\"ok\": true, \"path\": \"export PATH=\\\"$BIN:\$PATH\\\";\"}"
