"""
Spotify control.

On the Pi, Raspotify makes the Pi itself a Spotify Connect speaker called
"Luna" (set by SPOTIFY_DEVICE). If that device isn't found, Luna falls back to
whatever device is currently active, then to any available device.

The Spotify login token lives in the project's .cache file. On a headless Pi,
either copy .cache over from the PC or run:  python src/spotify_login.py
"""

import spotipy
from spotipy.oauth2 import SpotifyOAuth

import config


SCOPE = "user-modify-playback-state user-read-playback-state"

_client = None


def get_spotify():
    """Create the Spotify client on first use, so Luna still starts without Spotify."""
    global _client
    if _client is None:
        _client = spotipy.Spotify(
            auth_manager=SpotifyOAuth(
                scope=SCOPE,
                cache_path=str(config.SPOTIFY_CACHE),
                open_browser=False,
            )
        )
    return _client


def _find_device():
    devices = get_spotify().devices()["devices"]
    if not devices:
        return None

    wanted = config.SPOTIFY_DEVICE.lower()
    for device in devices:
        if device["name"].lower() == wanted:
            return device
    for device in devices:
        if device.get("is_active"):
            return device
    return devices[0]


def _no_device_message():
    return (
        f"I can't see any Spotify speakers. Open Spotify on your phone and "
        f"pick {config.SPOTIFY_DEVICE} once, then try again."
    )


def _now_playing():
    current = get_spotify().current_playback()
    if current and current.get("item"):
        track = current["item"]
        return f"{track['name']} by {track['artists'][0]['name']}"
    return None


def show_devices():
    for device in get_spotify().devices()["devices"]:
        print(device["name"], "-", device["type"], "-", device["id"],
              "(active)" if device.get("is_active") else "")


def play():
    device = _find_device()
    if device is None:
        return _no_device_message()
    try:
        get_spotify().start_playback(device_id=device["id"])
    except spotipy.SpotifyException as error:
        return f"Spotify said: {error.msg}"
    song = _now_playing()
    return f"Playing {song}." if song else "Playing Spotify."


def play_search(search):
    device = _find_device()
    if device is None:
        return _no_device_message()

    results = get_spotify().search(q=search, type="track", limit=1)
    tracks = results["tracks"]["items"]
    if not tracks:
        return f"I couldn't find {search} on Spotify."

    track = tracks[0]
    try:
        get_spotify().start_playback(device_id=device["id"], uris=[track["uri"]])
    except spotipy.SpotifyException as error:
        return f"Spotify said: {error.msg}"
    return f"Playing {track['name']} by {track['artists'][0]['name']}."


def _simple(action):
    try:
        action()
        return True
    except spotipy.SpotifyException as error:
        print(f"[spotify] {error}")
        return False


def pause():
    return _simple(get_spotify().pause_playback)


def next_track():
    return _simple(get_spotify().next_track)


def previous_track():
    return _simple(get_spotify().previous_track)
