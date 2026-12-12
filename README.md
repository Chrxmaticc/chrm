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

SoundCloud is the default and needs no key.

The node must be on a host that keeps **UDP**. Render drops UDP, so a node on
Render joins the channel with no audio, answers **500** and shows a warning icon.
Railway, Fly.io and a VPS work.

| file | what it holds |
| --- | --- |
| [docs/music.md](docs/music.md) | sources, keys, soundcloud through soundy, the error codes |
| [docs/music-voice.md](docs/music-voice.md) | DAVE, REST, the warning icon, the 500, UDP |
| [docs/music-node.md](docs/music-node.md) | your node or ours, ports, your PC and a free tunnel |

After a search with several results, the bot lists up to ten with numbers. Send the
number (for example `2`) in the same channel to pick one; the list stays open for
a minute. A number outside the list gets the range back.

Commands: `.play`, `.vjoin`, `.pause`, `.resume`, `.skip`, `.stop`, `.seek`,
`.remove`, `.clear`, `.shuffle`, `.move`, `.jump`, `.grab`, `.queue`, `.np`,
`.volume`, `.loop`, `.leave`, `.services`, `.music`. (`.join` belongs to the
party cog.)
