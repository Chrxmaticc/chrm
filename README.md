# chrm
a public software as a service site, offering a discord sb.

## music

`plugins/music` plays audio in a voice channel through [Lavalink](https://github.com/lavalink-devs/Lavalink).
The account never decodes audio, it only forwards the voice state and the track
commands, so `discord.py-self` does not need a local audio library.

Before the first music command the bot sends a warning:

> you sure u wanna use this? your mic needs to be on. you can use your own
> lavalink, or use ours. also: streaming unlicensed or leaked music will get ya
> banned from chrm.

Two ways to give it a node, checked in this order:

1. **your own** — set `LAVALINK_URI` and `LAVALINK_PASSWORD` in `.env`, or
   `settings.music.uri` / `settings.music.password` from the dashboard. This is
   the option for Render, where there is no java.
2. **ours** — with neither set and `java` on the host, the plugin downloads
   `Lavalink.jar` plus the youtube-source plugin into `lavalink/`, writes an
   `application.yml` with a generated password and runs it on a free local port.
   `MUSIC_LOCAL_NODE=0` turns that off. That folder holds a ~50 MB jar, the
   generated password and the node log, so do not commit it.

Commands: `.play`, `.vjoin`, `.pause`, `.resume`, `.skip`, `.stop`, `.queue`,
`.np`, `.volume`, `.loop`, `.leave`, `.music`. (`.join` belongs to the party cog.)
