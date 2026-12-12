# sources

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
