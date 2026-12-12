# chrm
a public software as a service site, offering a discord sb.

## music

`plugins/music` plays audio in a voice channel through [Lavalink](https://github.com/lavalink-devs/Lavalink).
The account never decodes audio, it only forwards the voice state and the track
commands, so `discord.py-self` does not need a local audio library.

Before the first music command the bot sends a warning:

> you sure u wanna use this? your mic needs to be on, you can use your own
> lavalink, or use ours. also: streaming unlicensed or leaked music will get ya
> banned from chrm.

### sources

Deezer is the default, and the only one searched unless you say otherwise. It
plays its own audio, so nothing has to be mirrored onto it.

There is no youtube path anywhere: it is not searched, the plugin is not
installed, and our own node writes `youtube: false`. Do not expect it.

Other services are there if you want them. Set `MUSIC_SOURCES` (or
`settings.music.sources`) to the list you want tried, in order:

| source | search | what it needs |
| --- | --- | --- |
| `deezer` | `dzsearch:` | `DEEZER_ARL` + `DEEZER_MASTER_KEY` on the node |
| `spotify` | `spsearch:` | `SPOTIFY_CLIENT_ID` + `SPOTIFY_CLIENT_SECRET`, mirrored |
| `applemusic` | `amsearch:` | apple keys, set on the node itself, mirrored |
| `yandexmusic` | `ymsearch:` | yandex token, set on the node itself |
| `soundcloud` | `scsearch:` | nothing |

The bot does not assume any of this: it reads the node's `/v4/info` and uses the
first source from your list that the node actually reports. That is why a node
you set up yourself works as well as ours. `.services` prints what it found, and
one search can pick another service: `.play spsearch: ocean drive`.

### the node

Two ways to give it one, checked in this order:

1. **your own** — set `LAVALINK_URI` and `LAVALINK_PASSWORD` in `.env`, or
   `settings.music.uri` / `settings.music.password` from the dashboard. This is
   the option for Render, where there is no java.

   Ours is [chrm-lavalink](https://github.com/Chrxmaticc/chrm-lavalink): a
   Dockerfile, a Render blueprint and the LavaSrc plugin, ready to deploy. Deploy
   it on Render, paste your deezer keys there, then put its URL here as
   `LAVALINK_URI` and the password Render generated as `LAVALINK_PASSWORD`. It
   searches deezer by default, falls back to soundcloud, and has no youtube.

   Your own node needs the same plugin for deezer:

   ```yaml
   lavalink:
     plugins:
       - dependency: "com.github.topi314.lavasrc:lavasrc-plugin:4.8.3"
         repository: "https://maven.lavalink.dev/releases"
   plugins:
     lavasrc:
       providers:
         - "dzsearch:%QUERY%"
         - "scsearch:%QUERY%"
       sources:
         deezer: true
       deezer:
         arl: "your deezer arl cookie"
         masterDecryptionKey: "your deezer master decryption key"
   ```

   Those two deezer values are the reason deezer cannot be a zero-config
   source: get the arl from a logged-in deezer browser session, and the master
   key from the deezer plugin's own docs. Keep both on the node, not in this
   repo.
2. **ours** — with neither set and `java` on the host, the plugin downloads
   `Lavalink.jar` into `lavalink/`, writes an `application.yml` with a generated
   password and the LavaSrc plugin, and runs it on a free local port. A source
   whose keys are missing stays off, and the console says which env var it wants.
   `MUSIC_LOCAL_NODE=0` turns that off. That folder holds a ~50 MB jar, the
   generated password and the node log, so do not commit it.

Commands: `.play`, `.vjoin`, `.pause`, `.resume`, `.skip`, `.stop`, `.queue`,
`.np`, `.volume`, `.loop`, `.leave`, `.services`, `.music`. (`.join` belongs to
the party cog.)
