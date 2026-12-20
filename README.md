# chrm (local branch)

This branch, `chrm-local`, runs the whole selfbot on one computer. It has no
dashboard, no hosted API, no database and no chrm account. The `main` branch is
the hosted version and is not changed by this branch.

## Everything stays on this computer

| file | what it holds |
| --- | --- |
| `.env` | your Discord token and optional settings. Never commit it. |
| `config.json` | starting defaults: prefix, delay, emojis, features |
| `local.json` | settings, features and stats saved by commands. Made on first run. |
| `lavalink/` | the local music node, made when you first use music |

Nothing here talks to a chrm server. Your token only goes to Discord. Saved
changes from commands (`.quiet`, `.setname`, `.reminder`, `.backup`, levels,
wordle stats, automation flows and so on) are written to `local.json`, so they
survive a restart. Delete `local.json` to start from fresh defaults.

## Run it

1. Install **Python 3.10 or newer**. For music, also install **Java 17 or newer**
   and make sure `java` works in a terminal.
2. Clone this branch and install the small dependency list:

   ```bash
   git clone -b chrm-local https://github.com/Chrxmaticc/chrm.git
   cd chrm
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # macOS / Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and put your Discord account token after
   `DISCORD_TOKEN=`:

   ```env
   DISCORD_TOKEN=your.token.here
   ```

   A user token is needed, not a bot token. Do not share it or commit `.env`.
   The account id is read from the token. Set `DISCORD_ID=` if you want to
   override it.

4. Start it from the project folder:

   ```bash
   python main.py
   ```

5. Use commands in Discord with the prefix `.` (try `.help`). The account that
   logs in can use `.sysinfo`. Stop it with Ctrl+C and run `python main.py`
   again to restart it.

## Music (local by default)

SoundCloud is the default source and needs no key. There is no YouTube support
anywhere. The first music command (`.play`) does this:

- with no node configured, it downloads `Lavalink.jar` and the soundy plugin
  into `lavalink/` (about 50 MB, once) and runs the node on `127.0.0.1`
- if you set `LAVALINK_URI` and `LAVALINK_PASSWORD` in `.env`, it uses your
  own Lavalink v4.2.0+ node instead
- `MUSIC_LOCAL_NODE=0` forbids the automatic download and local node

Deezer is optional: set `DEEZER_ARL` and `DEEZER_MASTER_KEY` in `.env`. Without
those, music stays on SoundCloud. The bot warns before the first music command:

> you sure u wanna use this? your mic needs to be on, you can either use your custom lavalink or use ours. also: streaming unlicensed or leaked music will get ya banned from chrm.

## Good to know

- Quiet mode is **on** by default: no automatic presence is sent on login or
  reconnect. Commands you type still change presence. `.quiet on|off` toggles it.
- The action guard is **on** by default at 10 actions a minute. `.ratelimit`
  shows it and lets you change it.
- `.backup` and `.restore` work as before, but they save into `local.json`
  (or read a file/URL you give them); they no longer need a dashboard.
- Other commands that use public internet services (weather, wiki, lyrics, AI
  chat, fakeplay catalogue, song lookups, etc.) still call those public
  services. They are features, not storage for chrm.
- Level XP and stats live in `local.json` too.
- If Discord rejects the token, the console says so and waits 15 minutes before
  retrying. Fix `DISCORD_TOKEN` in `.env` and restart the program.

## Docs

The music notes are still in [docs/music.md](docs/music.md) and
[docs/music-voice.md](docs/music-voice.md).
