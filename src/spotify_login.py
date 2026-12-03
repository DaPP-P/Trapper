"""
One-time Spotify login for a headless Pi.

Run:  python src/spotify_login.py
It prints a link. Open it on your phone or PC, log in, then copy the full URL
you get redirected to (it may show "can't connect" - that's fine) and paste it
back here. The token is saved to the project's .cache file.

Alternatively, copy .cache from your Windows project folder to the Pi.
"""

from commands.spotify import get_spotify, show_devices


if __name__ == "__main__":
    user = get_spotify().current_user()
    print(f"Logged in to Spotify as {user.get('display_name') or user['id']}.")
    print("Devices Spotify can see right now:")
    show_devices()
