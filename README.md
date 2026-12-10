# Luna

A locally hosted personal assistant.

| Device | Name | Role |
|---|---|---|
| Raspberry Pi 4 (your room) | **Luna** | Voice: wake word "Luna", speech, alarms, Spotify speaker |
| Always-on server (GTX 1070, coming) | **Trapper** | The brain: AI model, memory, reminders, tasks, digest. Runs on the 5060 Ti PC until then |
| iPhone | **Felix** | Chat page + notifications, from anywhere via Tailscale |
| 5060 Ti PC | — | On-demand "heavy" model (Strata) |

Right now Luna (the Pi) works on its own: offline speech recognition (Vosk),
speech (Piper), alarms, timers, weather and Spotify.

## What you can say

| Say | Luna does |
|---|---|
| "Luna, set an alarm for six forty five" | Alarm at the next 6:45 (add "am"/"pm" or "in the morning" to be explicit) |
| "Luna, set an alarm for seven every day" | Daily alarm |
| "Luna, when is my next alarm" / "cancel my alarms" | |
| "stop" / "off" / "okay" (while ringing) | Turns the alarm off, says good morning and the weather |
| "Luna, set a timer for twenty minutes" / "cancel the timer" | |
| "Luna, what's the weather" / "what time is it" | |
| "Luna, play Everlong" / "play" / "pause" / "next" / "previous" | Spotify, on the Pi's own "Luna" speaker |
| "Luna, volume up" / "volume down" / "mute" | |

Alarms are saved in `data/alarms.json` and survive reboots.

## Trapper (the brain) - on this PC for now

Trapper is the server that holds reminders, tasks and memories (SQLite, in
`data/luna.db`) and talks to the AI model. It runs on this PC today and moves
to the always-on GTX 1070 box later without code changes.

1. Make sure Strata is running with its API server on.
2. Double-click **`test_models.bat`** - checks Luna can reach Strata, which
   model names it offers, and whether tool calling works.
3. Double-click **`start_core.bat`**, then open <http://localhost:8765>.

Try: "Remind me to go to the gym tomorrow at 7:30", "Add buy milk to my list",
"I prefer Celsius and short answers" (saved as a memory), "What's on my list?".
The panel on the right shows reminders, tasks and memories; ✕ removes one.

Models: `auto` uses the fast model if it's up, otherwise the heavy one.
`heavy` asks for the 5060 Ti model and falls back if this PC's Strata is off.
All model settings are in `.env` (see `.env.example`).

API docs (for the Pi and future apps): <http://localhost:8765/docs>

### Hevy

Put your key in `.env` as `HEVY_API_KEY`. Then ask "How many times did I train
this week?" or "What did I do at the gym on Monday?". Your last 7 days also
appear in the morning digest.

### Morning email digest

Every morning at `DIGEST_TIME` Trapper emails you: a short AI-written
good-morning note, weather, today's reminders, your to-do list, your Hevy week,
and headlines for world news, NZ, rugby, basketball, NZ sport and AI.

- **Preview it any time:** click **Digest** on the chat page (or open
  <http://localhost:8765/digest/preview>). No email needed.
- **Set up email:** fill in `DIGEST_TO`, `SMTP_USER`, `SMTP_PASSWORD` in `.env`
  (see `.env.example` for Gmail App Password steps), restart Trapper, then
  test with `POST /digest/send` at <http://localhost:8765/docs>.
- **Change the news:** edit `config/digest.json` - any RSS/Atom feed, item
  counts and keyword filters.
- If Trapper is off at 6:30 it sends when it next starts, up to
  `DIGEST_CATCHUP_UNTIL`. It only sends once a day.

## Raspberry Pi setup

From the PC, open PowerShell and connect to the Pi:

```powershell
ssh pidaniel@raspberrypi.local      # or the Pi's IP; luna.local after renaming
```

On the Pi:

```bash
cd ~/Trapper
git status                 # if it lists changes you want to keep: git stash
git pull
bash scripts/pi/check_pi.sh          # report of what's installed (changes nothing)
bash scripts/pi/setup_pi.sh --hostname luna --raspotify --service
sudo reboot                          # finishes the rename; then: ssh pidaniel@luna.local
```

Copy your secrets from the PC (they are never in git). In PowerShell, in the
project folder on the PC:

```powershell
scp .env .cache pidaniel@luna.local:~/Trapper/
scp media\alarm_sound.mp3 pidaniel@luna.local:~/Trapper/media/
```

On the Pi, set `SPOTIFY_DEVICE=Luna` in `~/Trapper/.env`. Then open Spotify on
your phone and pick the "Luna" speaker once, so it's logged in. (Spotify
Connect needs Premium.)

### Day to day

```bash
journalctl --user -u luna -f        # watch Luna's log
systemctl --user restart luna       # restart after a git pull
systemctl --user stop luna          # stop it (e.g. to run by hand)
venv/bin/python src/main.py         # run by hand
venv/bin/python src/spotify_login.py   # log in to Spotify if .cache wasn't copied
```

If the wrong microphone or speaker is used, see `check_pi.sh`'s audio section
and set `LUNA_MIC_NAME` / `LUNA_APLAY_DEVICE` in `.env`.

## Layout

```
src/
  main.py          start Luna
  assistant.py     wake word loop + command matching
  config.py        all settings (override in .env)
  speech.py        Vosk speech recognition
  tts.py           Piper speech
  scheduler.py     saved alarms and timers
  timeparse.py     "seven thirty" -> 07:30
  spotify_login.py one-time Spotify login on the Pi
  server.py        AI server (Windows now, GTX 1070 box later)
  commands/        weather, alarm sound, Spotify, volume
config/digest.json news feeds for the morning digest
core/              Trapper server
  app.py           HTTP API + chat page (static/index.html)
  agent.py         conversation loop with tool calling
  llm.py           model router (fast / heavy), OpenAI-compatible
  tools.py         reminders, tasks, memories, weather, time
  db.py            SQLite storage
  notifier.py      fires due reminders (+ ntfy push) and the daily digest
  digest.py        morning email digest
  hevy.py          Hevy workouts
scripts/pi/        setup_pi.sh, check_pi.sh, luna.service
scripts/test_llm.py  model connectivity + tool-calling check
```

## Roadmap

1. ✅ Pi runs Luna on its own (this)
2. ✅ Trapper server: SQLite memory, tasks, reminders, Hevy, morning digest (v1)
3. Luna becomes a voice client of Trapper (Whisper + AI model for anything not matched here)
4. Felix (iPhone): Tailscale + web app + ntfy notifications
5. Calendar sync
6. Move Trapper to the always-on GTX 1070 box; 5060 Ti PC as on-demand heavy model
