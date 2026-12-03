import platform
import subprocess


SYSTEM = platform.system()

if SYSTEM == "Windows":
    import ctypes


# -------------------------
# Windows volume controls
# -------------------------

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF

KEYEVENTF_KEYUP = 0x0002


def _press_windows_key(key):
    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
    ctypes.windll.user32.keybd_event(key, 0, KEYEVENTF_KEYUP, 0)


def _linux_volume(wpctl_args, amixer_args):
    """Use PipeWire (wpctl) if present, otherwise ALSA (amixer)."""
    try:
        subprocess.run(["wpctl", *wpctl_args], check=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        subprocess.run(["amixer", "-q", "sset", "Master", *amixer_args], check=False)


# -------------------------
# Public functions
# -------------------------

def volume_up(steps=2):
    if SYSTEM == "Windows":
        for _ in range(steps):
            _press_windows_key(VK_VOLUME_UP)
    else:
        _linux_volume(["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{steps * 5}%+"],
                      [f"{steps * 5}%+"])


def volume_down(steps=2):
    if SYSTEM == "Windows":
        for _ in range(steps):
            _press_windows_key(VK_VOLUME_DOWN)
    else:
        _linux_volume(["set-volume", "@DEFAULT_AUDIO_SINK@", f"{steps * 5}%-"],
                      [f"{steps * 5}%-"])


def mute():
    if SYSTEM == "Windows":
        _press_windows_key(VK_VOLUME_MUTE)
    else:
        _linux_volume(["set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], ["toggle"])
