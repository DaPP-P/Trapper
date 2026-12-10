#!/usr/bin/env bash
# Luna - Raspberry Pi setup. Safe to run more than once: it reuses what's
# already installed (venv, Vosk model, Piper) and only fills in what's missing.
#
# Usage:
#   bash scripts/pi/setup_pi.sh                 # core setup
#   bash scripts/pi/setup_pi.sh --raspotify     # + make the Pi a Spotify speaker "Luna"
#   bash scripts/pi/setup_pi.sh --service       # + start Luna automatically at boot
#   bash scripts/pi/setup_pi.sh --hostname luna     # + rename the Pi to "luna" (ssh pidaniel@luna.local)
#   bash scripts/pi/setup_pi.sh --hostname luna --raspotify --service

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$PROJECT_DIR"

WANT_RASPOTIFY=0
WANT_SERVICE=0
NEW_HOSTNAME=""
while [ $# -gt 0 ]; do
    case "$1" in
        --raspotify) WANT_RASPOTIFY=1 ;;
        --service)   WANT_SERVICE=1 ;;
        --hostname)  NEW_HOSTNAME="${2:-}"; shift ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
    shift
done

step() { echo; echo ">>> $1"; }
warn() { echo "!!! $1"; }

VOSK_NAME="vosk-model-small-en-us-0.15"
PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_aarch64.tar.gz"
VOICE_BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium"

step "Luna setup in $PROJECT_DIR ($(uname -m))"
[ "$(uname -m)" = "aarch64" ] || warn "Expected aarch64 (64-bit Pi OS). Piper download may not match."

# 1. System packages -----------------------------------------------------------
step "Installing system packages (needs sudo)"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-dev libportaudio2 portaudio19-dev \
    alsa-utils unzip wget curl git

# 2. Python virtual environment -------------------------------------------------
step "Python virtual environment"
if [ -x venv/bin/python ] && venv/bin/python -c "import sys" 2>/dev/null; then
    echo "Reusing existing venv ($(venv/bin/python --version))"
else
    python3 -m venv venv
    echo "Created venv ($(venv/bin/python --version))"
fi
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt
echo "Python packages installed."

# 3. Folders and .env -----------------------------------------------------------
mkdir -p data models media
if [ ! -f .env ]; then
    cp .env.example .env
    warn "Created .env from .env.example - copy your real .env from the PC or fill in the keys."
fi

# Ask config.py where things should be, so the script and Luna always agree.
read_config() {
    venv/bin/python -c "import sys; sys.path.insert(0, 'src'); import config; print(config.$1)"
}

# 4. Vosk speech model ----------------------------------------------------------
step "Vosk speech model"
VOSK_PATH="$(read_config VOSK_MODEL_PATH)"
if [ -d "$VOSK_PATH" ]; then
    echo "Found $VOSK_PATH"
else
    wget -q --show-progress -O /tmp/vosk.zip "https://alphacephei.com/vosk/models/$VOSK_NAME.zip"
    unzip -q -o /tmp/vosk.zip -d models
    rm /tmp/vosk.zip
    echo "Downloaded to models/$VOSK_NAME"
fi

# 5. Piper text-to-speech -------------------------------------------------------
step "Piper text-to-speech"
PIPER_BIN="$(read_config PIPER_BIN)"
if [ -x "$PIPER_BIN" ]; then
    echo "Found $PIPER_BIN"
else
    wget -q --show-progress -O /tmp/piper.tar.gz "$PIPER_URL"
    tar -xzf /tmp/piper.tar.gz -C "$HOME"   # creates ~/piper/piper
    rm /tmp/piper.tar.gz
    PIPER_BIN="$HOME/piper/piper"
    echo "Installed $PIPER_BIN"
fi

PIPER_MODEL="$(read_config PIPER_MODEL)"
if [ -f "$PIPER_MODEL" ]; then
    echo "Found voice $PIPER_MODEL"
else
    mkdir -p "$HOME/piper-voices"
    wget -q --show-progress -O "$HOME/piper-voices/en_US-lessac-medium.onnx" "$VOICE_BASE/en_US-lessac-medium.onnx"
    wget -q -O "$HOME/piper-voices/en_US-lessac-medium.onnx.json" "$VOICE_BASE/en_US-lessac-medium.onnx.json"
    PIPER_MODEL="$HOME/piper-voices/en_US-lessac-medium.onnx"
    echo "Downloaded voice to $PIPER_MODEL"
fi

[ -f media/alarm_sound.mp3 ] || warn "media/alarm_sound.mp3 is missing - copy it from the PC or alarms will be silent."

# 6. Quick speech test ------------------------------------------------------------
step "Speaker test - you should hear Luna now"
if echo "Hello Daniel. Luna is set up on the Raspberry Pi." | \
        "$PIPER_BIN" --model "$PIPER_MODEL" --output_file /tmp/luna-setup-test.wav 2>/dev/null \
        && aplay -q /tmp/luna-setup-test.wav; then
    echo "Speech OK."
else
    warn "Speech test failed. Check 'aplay -l' and LUNA_APLAY_DEVICE in .env."
fi

# 7. Optional: Raspotify (Pi becomes the Spotify Connect speaker "Luna") ----------
if [ "$WANT_RASPOTIFY" = 1 ]; then
    step "Raspotify (Spotify Connect speaker)"
    if ! command -v librespot >/dev/null && [ ! -f /etc/raspotify/conf ]; then
        echo "Installing Raspotify with its official installer (dtcooper.github.io/raspotify)."
        curl -sL https://dtcooper.github.io/raspotify/install.sh | sh
    fi
    if [ -f /etc/raspotify/conf ]; then
        sudo sed -i -E 's/^#?\s*LIBRESPOT_NAME=.*/LIBRESPOT_NAME="Luna"/' /etc/raspotify/conf
        grep -q '^LIBRESPOT_NAME=' /etc/raspotify/conf || echo 'LIBRESPOT_NAME="Luna"' | sudo tee -a /etc/raspotify/conf >/dev/null
        sudo systemctl restart raspotify
        echo "Raspotify running as 'Luna'. Open Spotify on your phone and pick 'Luna' once."
    else
        warn "Raspotify config not found - install may have failed."
    fi
fi

# 8. Optional: start Luna automatically at boot -----------------------------------
if [ "$WANT_SERVICE" = 1 ]; then
    step "Luna auto-start service"
    mkdir -p "$HOME/.config/systemd/user"
    sed "s|__PROJECT_DIR__|$PROJECT_DIR|g" scripts/pi/luna.service > "$HOME/.config/systemd/user/luna.service"
    # Linger lets user services (and the audio system) run without logging in.
    sudo loginctl enable-linger "$USER"
    systemctl --user daemon-reload
    systemctl --user enable --now luna
    echo "Luna service started. Logs: journalctl --user -u luna -f"
fi

# 9. Optional: rename the Pi ------------------------------------------------------
if [ -n "$NEW_HOSTNAME" ] && [ "$(hostname)" != "$NEW_HOSTNAME" ]; then
    step "Renaming this Pi to '$NEW_HOSTNAME'"
    if command -v raspi-config >/dev/null; then
        sudo raspi-config nonint do_hostname "$NEW_HOSTNAME"
    else
        sudo hostnamectl set-hostname "$NEW_HOSTNAME"
        sudo sed -i -E "s/^(127\.0\.1\.1\s+).*/\1$NEW_HOSTNAME/" /etc/hosts
    fi
    warn "Reboot to finish renaming (sudo reboot). Afterwards connect with: ssh $USER@$NEW_HOSTNAME.local"
fi

step "Done"
echo "Run Luna by hand:   cd $PROJECT_DIR && venv/bin/python src/main.py"
echo "Health check:       bash scripts/pi/check_pi.sh"
