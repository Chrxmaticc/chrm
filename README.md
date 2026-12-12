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

SoundCloud is the default, and the only one searched unless you say otherwise. It
needs no key on any node, so music works with nothing set.

There is no youtube path anywhere: it is not searched, the plugin is not
installed, and our own node writes `youtube: false`. Do not expect it.

Other services are there if you want them. Set `MUSIC_SOURCES` (or
`settings.music.sources`) to the list you want tried, in order:

| source | search | what it needs |
| --- | --- | --- |
| `soundcloud` | `scsearch:` | nothing |
| `deezer` | `dzsearch:` | `DEEZER_ARL` + `DEEZER_MASTER_KEY` on the node |
| `spotify` | `spsearch:` | `SPOTIFY_CLIENT_ID` + `SPOTIFY_CLIENT_SECRET`, mirrored |
| `applemusic` | `amsearch:` | apple keys, set on the node itself, mirrored |
| `yandexmusic` | `ymsearch:` | yandex token, set on the node itself |

The `arl` that deezer needs is an HttpOnly cookie, so javascript cannot read it.
You can only copy it from a browser's devtools: log in on deezer.com, press F12,
open **Application** -> **Cookies**, and copy the `arl` row. No devtools, no
deezer; soundcloud then does the work.

Soundcloud search goes to the **soundy** plugin on the node. Soundcloud now streams
only a format that lavalink's own soundcloud source cannot read; soundy reads it.
So `soundcloud: false` in the node config, and soundy answers `scsearch:` and
soundcloud links. LavaSrc's `scsearch` provider stays off. When a search from
your first source gives nothing, the bot asks soundcloud once more with
`scsearch:` as a backup.

soundy is not on a maven that lavalink can download from, so it must not go under
`lavalink.plugins`. Our node's `Dockerfile` copies the jar into `plugins/`; a node
of your own needs the jar in `plugins/` too. The release is
`https://github.com/lpaiu-cs/soundy-plugin/releases`.

When soundcloud cannot play a track (encrypted, a 30-second preview, blocked in
the node's country, or no stream), the node ends the fault with
`soundy={"code":...}`, and the bot turns that code into one sentence in chat:
what is wrong with that track, and what to try. The same line comes when a track
starts and then fails. `SOUNDCLOUD_DRM`, `SOUNDCLOUD_PREVIEW`,
`SOUNDCLOUD_BLOCKED`, `SOUNDCLOUD_NOT_STREAMABLE` and `SOUNDCLOUD_NO_STREAM` are
the five it knows; anything else falls back to the node's own words.

The bot does not assume any of this: it reads the node's `/v4/info` and uses the
first source from your list that the node actually reports. That is why a node
you set up yourself works as well as ours. `.services` prints what it found, and
one search can pick another service: `.play dzsearch: ocean drive`.

### voice

The node must run Lavalink **4.2.0 or newer**. Discord now requires end-to-end
encryption (DAVE) in voice, and 4.2.0 is the first node that speaks it. The bot
sends the voice channel id with the voice state, which that version also needs;
`.services` prints the node version and says when it is too old.

In Lavalink v4 the socket only tells us things. Every player change — the voice
state, play, pause, volume, stop — goes over REST to
`/v4/sessions/<id>/players/<guild>`. A client that sends them on the socket gets
nothing at all: the account joins the channel, the chat says now playing, and no
audio comes out.

The account **is** the one streaming, so it cannot hear itself. To check the
sound, listen with a second account (or record the channel). If Discord takes the
account back out of the channel, the bot says so in the channel and names the
voice close code in plain words (kicked, encryption, rate limit).

### the node

Two ways to give it one, checked in this order:

1. **your own** — set `LAVALINK_URI` and `LAVALINK_PASSWORD` in `.env`, or
   `settings.music.uri` / `settings.music.password` from the dashboard. This is
   the option for Render, where there is no java.

   Ours is [chrm-lavalink](https://github.com/Chrxmaticc/chrm-lavalink): a
   Dockerfile, a Render blueprint and the LavaSrc plugin, ready to deploy. Deploy
   it on Render, then put its URL here as `LAVALINK_URI` and the password as
   `LAVALINK_PASSWORD`. It searches soundcloud by default, has deezer ready for
   when you add an `arl`, and has no youtube.

   Ports: an https node is on **443**, a plain node is on **2333**. A URL with no
   port gets the right one by itself. `https://node.example` uses 443, and
   `http://node.example` or just `node.example` uses 2333.

   Your own node needs the soundy jar in `plugins/` (soundcloud) and LavaSrc for
   deezer. Soundy is not on maven, so it does not go in the list below:

   ```yaml
   lavalink:
     plugins:
       - dependency: "com.github.topi314.lavasrc:lavasrc-plugin:4.8.3"
         repository: "https://maven.lavalink.dev/releases"
     server:
       sources:
         soundcloud: false
   plugins:
     soundy:
       enabled: true
     lavasrc:
       providers:
         - "dzsearch:%QUERY%"
       sources:
         deezer: true
       deezer:
         arl: "your deezer arl cookie"
         masterDecryptionKey: "your deezer master decryption key"
   ```

   Those two deezer values are the reason deezer cannot be a zero-config
   source: the arl comes from a logged-in deezer browser session, through its
   devtools, and the master key is `g4el58wc0zvf9na1`. Keep both on the node, not
   in this repo.
2. **ours** — with neither set and `java` on the host, the plugin downloads
   `Lavalink.jar` and the soundy jar into `lavalink/`, writes an `application.yml`
   with a generated password and the LavaSrc plugin, and runs it on a free local
   port. A source whose keys are missing stays off, and the console says which
   env var it wants. `MUSIC_LOCAL_NODE=0` turns that off. That folder holds a
   ~50 MB jar, the generated password and the node log, so do not commit it.

After a search with several results, the bot lists up to ten with numbers. Send the
number (for example `2`) in the same channel to pick one; the list stays open for
a minute. A number outside the list gets the range back.

Commands: `.play`, `.vjoin`, `.pause`, `.resume`, `.skip`, `.stop`, `.queue`,
`.np`, `.volume`, `.loop`, `.leave`, `.services`, `.music`. (`.join` belongs to
the party cog.)
