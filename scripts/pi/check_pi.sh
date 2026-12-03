#!/usr/bin/env bash
# Luna - Raspberry Pi health check. Changes nothing.
# Usage:  bash scripts/pi/check_pi.sh
# Writes the report to data/pi-report.txt as well as the screen.

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$PROJECT_DIR" || exit 1
mkdir -p data
REPORT="data/pi-report.txt"

PY="python3"
[ -x venv/bin/python ] && PY="venv/bin/python"

section() { echo; echo "===== $1 ====="; }

{
section "System"
echo "Date:      $(date)"
echo "Host:      $(hostname)  IP: $(hostname -I 2>/dev/null)"
echo "Arch:      $(uname -m)"
grep PRETTY_NAME /etc/os-release
command -v vcgencmd >/dev/null && echo "Temp:      $(vcgencmd measure_temp)"
df -h / | tail -1

section "Project"
echo "Folder:    $PROJECT_DIR"
ls -la

section "Git"
if [ -d .git ]; then
    git remote -v
    git branch --show-current
    git status --short
    git log --oneline -5
else
    echo "Not a git repository."
fi

section "Python"
echo "System python: $(python3 --version 2>&1)"
if [ -x venv/bin/python ]; then
    echo "venv python:   $(venv/bin/python --version 2>&1)"
    venv/bin/pip list 2>/dev/null | grep -iE "vosk|sounddevice|spotipy|pygame|dotenv|requests"
else
    echo "No venv found at $PROJECT_DIR/venv"
fi

section "Luna paths (from config.py)"
$PY - <<'EOF' 2>&1
import sys; sys.path.insert(0, "src")
try:
    import config
except Exception as e:
    print("config.py failed to load:", e); raise SystemExit
for name in ("VOSK_MODEL_PATH", "PIPER_BIN", "PIPER_MODEL", "ALARM_SOUND", "SPOTIFY_CACHE"):
    path = getattr(config, name)
    print(f"{name:16} {'OK     ' if path.exists() else 'MISSING'} {path}")
print("SPOTIFY_DEVICE  ", config.SPOTIFY_DEVICE)
EOF

section ".env variable names (values hidden)"
[ -f .env ] && sed -E 's/=.*/=<set>/; /^\s*#/d; /^\s*$/d' .env || echo "No .env file"

section "Audio devices"
echo "-- Recording (arecord -l)"; arecord -l 2>&1
echo "-- Playback (aplay -l)";    aplay -l 2>&1
echo "-- sounddevice"
$PY -c "import sounddevice as sd; print(sd.query_devices())" 2>&1
command -v wpctl >/dev/null && { echo "-- PipeWire default sink"; wpctl inspect @DEFAULT_AUDIO_SINK@ 2>&1 | grep -E "node.description|node.name"; }

section "Services"
systemctl is-active raspotify 2>/dev/null && grep -E "^LIBRESPOT_NAME" /etc/raspotify/conf 2>/dev/null || echo "raspotify: not installed/running"
systemctl --user is-active luna 2>/dev/null || echo "luna service: not running"
} 2>&1 | tee "$REPORT"

echo
echo "Report saved to $PROJECT_DIR/$REPORT"
