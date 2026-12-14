"""The music commands: search, queue, skip, loop, volume.

The node plays one track at a time and tells us when it ends (``TrackEndEvent``);
:meth:`~.lavalink.Player._on_track_end` is the only place that pulls the next one,
so a queue keeps going without a listener here.

Every send goes through ``ctx.approve`` / ``ctx.warn`` / ``ctx.send``, so the
action guard in ``core/ratelimit_hook.py`` counts music traffic like any other.
"""
from __future__ import annotations

import asyncio
import random
import time
from functools import partial
from types import SimpleNamespace

import discord
from discord.ext import commands

from core import api

from . import node as nodes
from .lavalink import PREFIX_OF, Playlist, Player

#: above 150% the node clips; discord itself allows 0-200
MAX_VOLUME = 150
#: tracks per ``.queue`` page
PAGE_SIZE = 10
#: characters for the seek bar in ``.np``
BAR_WIDTH = 12
#: results shown for a pick
PICK_LIMIT = 10
#: seconds a numbered list stays open
PICK_SECONDS = 60.0
#: seconds a command waits for a quiet node before it says anything
NODE_PATIENCE = 3.0
#: seconds it keeps waiting after that, so a cold local node still gets its chance
NODE_START_WAIT = 75.0


# ---------------------------------------------------------------- formatting
def mmss(milliseconds) -> str:
    """``234000`` -> ``3:54``; adds hours only when there are any."""
    seconds = max(0, int((milliseconds or 0) / 1000))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def parse_time(text: str) -> int | None:
    """``90``, ``1:30`` or ``1:02:03`` -> milliseconds. None for anything else."""
    token = str(text or "").strip().lower().removesuffix("s")
    if not token:
        return None
    parts = token.split(":")
    if len(parts) > 3:
        return None
    total = 0
    for part in parts:
        if not part.isdigit():
            return None
        total = total * 60 + int(part)
    return total * 1000


def bar(position: int, length: int) -> str:
    """A text seek bar; empty string when the length is unknown (a live stream)."""
    if not length:
        return ""
    filled = max(0, min(BAR_WIDTH, round(BAR_WIDTH * position / length)))
    empty = max(0, BAR_WIDTH - filled - 1)
    return "▬" * filled + "🔘" + "▬" * empty


def label(track) -> str:
    """One line for a track, with markdown from the title defused."""
    title = discord.utils.escape_markdown(str(getattr(track, "title", "unknown")))[:80]
    author = discord.utils.escape_markdown(str(getattr(track, "author", "") or ""))[:40]
    return f"**{title}** — {author}" if author else f"**{title}**"


def _older(version: str, want=(4, 2, 0)) -> bool:
    """True when ``version`` is below ``want``; ``""`` and junk say False."""
    if not str(version or "").strip():
        return False
    parts = []
    for chunk in str(version or "").split(".")[:3]:
        digits = "".join(char for char in chunk if char.isdigit())
        parts.append(int(digits) if digits else 0)
    return bool(parts) and tuple(parts) < tuple(want)


def queue_length(queue) -> int:
    """Total runtime of everything waiting, in milliseconds."""
    total = 0
    for track in queue:
        total += int(getattr(track, "length", 0) or 0)
    return total


class MusicMixin:
    """Commands for this sub-cog; assembled into the package cog."""

    # ------------------------------------------------------------ plumbing
    def _state(self) -> dict:
        state = getattr(self, "node_state", None)
        if state is None:
            state = self.node_state = {}
        return state

    def _player(self, ctx):
        """The player in this guild, or ``None``."""
        guild = getattr(ctx, "guild", None)
        player = getattr(guild, "voice_client", None) if guild is not None else None
        return player if isinstance(player, Player) else None

    async def _accepted(self, ctx) -> bool:
        """The one-time warning. True means the user already said yes."""
        features = self.bot.config.data.setdefault("features", {})
        if features.get("music_accepted"):
            return True
        features["music_accepted"] = True
        await ctx.send(nodes.WARNING)
        try:
            await api.save_feature(self.bot, "music_accepted", True, tag="MUSIC")
        except Exception as exc:  # noqa: BLE001 - a failed write must not block music
            print(f"[MUSIC] could not save acceptance: {type(exc).__name__}: {exc}")
        return False

    def _connecting(self, state: dict):
        """The one node connect in flight, or a new one.

        Two commands at once must not open two sockets, and a connect that is
        still running from last time is reused instead of restarted.
        """
        task = state.get("connecting")
        if task is None or task.done():
            task = asyncio.create_task(nodes.ensure(self.bot, state))
            # read the result even when no command waits on it any more
            task.add_done_callback(lambda done: done.cancelled() or done.exception())
            state["connecting"] = task
        return task

    async def _ensure(self, ctx):
        """The node, or ``None`` after saying why. Never waits, never fails, in silence.

        Any surprise from the node is answered too: a command that dies before it
        speaks is the one thing a person cannot report.
        """
        try:
            return await self._connect_node(ctx)
        except Exception as exc:  # noqa: BLE001 - an odd node error must still speak
            print(f"[MUSIC] node connect failed: {type(exc).__name__}: {exc}")
            await ctx.warn(f"the node failed: `{type(exc).__name__}: {exc}`")
            return None

    async def _connect_node(self, ctx):
        """The node, or ``None`` after saying why.

        A refused node answers in milliseconds, so its reason comes back at once.
        A node that is still starting says so after `NODE_PATIENCE` seconds, while
        the connect keeps going in the background for the next command to use.
        """
        state = self._state()
        node = state.get("node")
        if state.get("ready") and node is not None:
            return node

        task = self._connecting(state)
        try:
            return await asyncio.wait_for(asyncio.shield(task), NODE_PATIENCE)
        except asyncio.TimeoutError:
            await ctx.warn(
                "the node is still starting, so this may take a moment. "
                "send the command again shortly. `.music` shows the address."
            )
        except nodes.MusicError as exc:
            await ctx.warn(str(exc))
            return None
        try:
            return await asyncio.wait_for(asyncio.shield(task), NODE_START_WAIT)
        except asyncio.TimeoutError:
            await ctx.warn("the node did not answer in time. check `.music`, then try again.")
            return None
        except nodes.MusicError as exc:
            await ctx.warn(str(exc))
            return None

    async def _voice(self, ctx, node):
        """The player in this guild, joining the author's channel when needed."""
        player = self._player(ctx)
        if player is not None:
            player.node = node
            return player

        channel = getattr(getattr(ctx.author, "voice", None), "channel", None)
        if channel is None:
            await ctx.warn("you are not in a voice channel.")
            return None
        try:
            # no self_deaf: this account is the person using it, and deafen hides
            # their own mic icon
            return await channel.connect(cls=partial(Player, node=node), self_deaf=False, timeout=30)
        except asyncio.TimeoutError:
            await ctx.warn("discord did not answer the voice connect. try again.")
        except nodes.MusicError as exc:
            await ctx.warn(str(exc))
        except discord.ClientException as exc:
            await ctx.warn(f"could not join: {discord.utils.escape_markdown(str(exc))}")
        except Exception as exc:  # noqa: BLE001 - permissions, rate limit, channel gone
            await ctx.warn(f"could not join the voice channel: {type(exc).__name__}: {exc}")
        return None

    def cog_unload_music(self):
        """Nothing to cancel: the node lives for the whole python run."""
        return None

    # ------------------------------------------------------------ playback
    @commands.command(name="play", aliases=["p"])
    async def play(self, ctx, *, query: str = ""):
        """a song, a link or a playlist. usage: .play never gonna give you up"""
        text = (query or "").strip()
        if not text:
            return await ctx.warn("usage: `.play <song or link>`")
        if not await self._accepted(ctx):
            return
        node = await self._ensure(ctx)
        if node is None:
            return

        # the join waits for the lookup: a bad search must not pull the account
        # out of the voice channel it is already in
        if self._player(ctx) is None:
            channel = getattr(getattr(ctx.author, "voice", None), "channel", None)
            if channel is None:
                return await ctx.warn("you are not in a voice channel.")

        try:
            async with ctx.typing():
                results = await node.load(text)
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))

        if not results:
            where = node.prefixed(text)
            return await ctx.warn(
                f"no tracks for `{where}`. if every song does this, check `.services`."
            )

        if isinstance(results, Playlist):
            player = await self._voice(ctx, node)
            if player is None:
                return
            for track in results.tracks:
                player.queue.append(track)
            await ctx.approve(
                f"queued playlist **{discord.utils.escape_markdown(results.name)[:60]}** — "
                f"{len(results.tracks)} tracks."
            )
            if not player.playing and not player.paused and player.queue:
                await player.play(player.queue.pop(0))
            return

        if len(results) > 1:
            return await self._offer(ctx, results, text)

        player = await self._voice(ctx, node)
        if player is None:
            return

        track = results[0]
        if not player.playing and not player.paused:
            await player.play(track)
            return await ctx.approve(f"now playing {label(track)} · `{mmss(track.length)}`")

        player.queue.append(track)
        await ctx.approve(f"queued {label(track)} · {len(player.queue)} waiting")

    # ------------------------------------------------------------ picks
    def _picks(self) -> dict:
        """The open numbered lists, keyed by (channel id, author id)."""
        state = self._state()
        picks = state.get("picks")
        if not isinstance(picks, dict):
            picks = state["picks"] = {}
        return picks

    async def _offer(self, ctx, tracks, query: str) -> None:
        """Number the results and wait for a bare number."""
        shown = list(tracks[:PICK_LIMIT])
        lines = [f"### results · {discord.utils.escape_markdown(query)[:60]}"]
        for index, track in enumerate(shown, start=1):
            lines.append(f"`{index:02d}` {label(track)} · `{mmss(getattr(track, 'length', 0))}`")
        lines.append(f"-# send a number 1-{len(shown)}")
        await ctx.send("\n".join(lines))
        self._picks()[(getattr(ctx.channel, "id", 0), getattr(ctx.author, "id", 0))] = {
            "tracks": shown,
            "at": time.monotonic(),
        }

    @commands.Cog.listener()
    async def on_message(self, message):
        """A bare number picks from the list ``.play`` just showed."""
        try:
            await self._pick(message)
        except Exception as exc:  # noqa: BLE001 - a listener must not raise
            print(f"[MUSIC] pick failed: {type(exc).__name__}: {exc}")

    async def _pick(self, message) -> None:
        text = str(getattr(message, "content", "") or "").strip()
        if not text.isdigit():
            return
        author = getattr(message, "author", None)
        channel = getattr(message, "channel", None)
        if author is None or channel is None:
            return
        key = (getattr(channel, "id", 0), getattr(author, "id", 0))
        pending = self._picks().get(key)
        if pending is None:
            return
        if time.monotonic() - float(pending.get("at") or 0.0) > PICK_SECONDS:
            self._picks().pop(key, None)
            return await channel.send("that list is old. send `.play` again.")
        tracks = list(pending.get("tracks") or [])
        number = int(text)
        if not 1 <= number <= len(tracks):
            return await channel.send(f"pick 1-{len(tracks)}.")
        self._picks().pop(key, None)
        await self._play_pick(channel, author, getattr(message, "guild", None), tracks[number - 1])

    async def _play_pick(self, channel, author, guild, track) -> None:
        """Play one chosen result, joining the author's channel when needed."""
        ctx = SimpleNamespace(author=author, channel=channel, guild=guild)
        ctx.send = ctx.warn = ctx.approve = channel.send
        node = await self._ensure(ctx)
        if node is None:
            return
        player = await self._voice(ctx, node)
        if player is None:
            return
        if not player.playing and not player.paused:
            await player.play(track)
            return await channel.send(f"now playing {label(track)} · `{mmss(track.length)}`")
        player.queue.append(track)
        await channel.send(f"queued {label(track)} · {len(player.queue)} waiting")

    @commands.command(name="vjoin", aliases=["joinvc"])
    async def vjoin(self, ctx):
        """join your voice channel without playing. usage: .vjoin

        Not ``.join``: the party cog already owns that name for lobbies.
        """
        if not await self._accepted(ctx):
            return
        node = await self._ensure(ctx)
        if node is None:
            return
        player = await self._voice(ctx, node)
        if player is None:
            return
        channel = getattr(player, "channel", None)
        where = discord.utils.escape_markdown(getattr(channel, "name", "voice"))
        await ctx.approve(f"joined **{where}**.")

    @commands.command(name="skip", aliases=["next"])
    async def skip(self, ctx):
        """skip the current track. usage: .skip"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.playing and player.current is None:
            return await ctx.warn("nothing is playing.")
        upcoming = player.queue[0] if player.queue else None
        try:
            await player.skip()
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        if upcoming is None:
            return await ctx.approve("skipped.")
        await ctx.approve(f"skipped · next is {label(upcoming)}")

    @commands.command(name="stop")
    async def stop(self, ctx):
        """stop and clear the queue, stay in the channel. usage: .stop"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        player.queue.clear()
        try:
            await player.stop()
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        await ctx.approve("stopped. queue cleared.")

    @commands.command(name="pause")
    async def pause(self, ctx):
        """hold the track where it is. usage: .pause"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if player.paused:
            return await ctx.warn("it is already paused. `.resume`")
        try:
            await player.pause(True)
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        await ctx.approve("paused.")

    @commands.command(name="resume", aliases=["unpause"])
    async def resume(self, ctx):
        """continue a paused track. usage: .resume"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.paused:
            return await ctx.warn("nothing is paused.")
        try:
            await player.pause(False)
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        await ctx.approve("resumed.")

    @commands.command(name="leave", aliases=["dc"])
    async def leave(self, ctx):
        """drop out of the voice channel. usage: .leave"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        player.queue.clear()
        try:
            await player.disconnect()
        except Exception as exc:  # noqa: BLE001 - already gone
            return await ctx.warn(f"leave failed: {type(exc).__name__}: {exc}")
        await ctx.approve("left the voice channel.")

    # ------------------------------------------------------------ queue edits
    @commands.command(name="seek")
    async def seek(self, ctx, *, where: str = ""):
        """jump to a time in the track. usage: .seek 1:30"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        track = player.current
        if track is None:
            return await ctx.warn("nothing is playing.")
        length = int(getattr(track, "length", 0) or 0)
        if getattr(track, "is_stream", False) or not length:
            return await ctx.warn("this one has no length to seek in.")
        place = parse_time(where)
        if place is None:
            return await ctx.warn("usage: `.seek 1:30` · `.seek 90`")
        place = max(0, min(place, length - 1000))
        try:
            await player._send({"op": "seek", "position": place})
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        # keep the cached bar in step; the node also sends a fresh position
        player._position = place
        player._position_time = time.monotonic()
        await ctx.approve(f"jumped to `{mmss(place)}` · `{mmss(length)}`")

    @commands.command(name="remove", aliases=["rm"])
    async def remove(self, ctx, *, where: str = ""):
        """take one track out of the queue. usage: .remove 3"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.queue:
            return await ctx.warn("the queue is empty.")
        token = (where or "").strip()
        if not token.isdigit():
            return await ctx.warn("usage: `.remove 3` · `.queue` shows the numbers")
        index = int(token) - 1
        if not 0 <= index < len(player.queue):
            return await ctx.warn(f"pick 1-{len(player.queue)}.")
        gone = player.queue.pop(index)
        await ctx.approve(f"removed {label(gone)} · {len(player.queue)} waiting")

    @commands.command(name="clear")
    async def clear(self, ctx):
        """empty the queue, keep the current track. usage: .clear"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.queue:
            return await ctx.warn("the queue is already empty.")
        count = len(player.queue)
        player.queue.clear()
        await ctx.approve(f"cleared {count} tracks. the current one keeps playing.")

    @commands.command(name="shuffle", aliases=["mix"])
    async def shuffle(self, ctx):
        """mix the queue. usage: .shuffle"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if len(player.queue) < 2:
            return await ctx.warn("two or more tracks are needed to mix.")
        items = list(player.queue)
        random.shuffle(items)
        player.queue.clear()
        player.queue.extend(items)
        await ctx.approve(f"mixed {len(items)} tracks.")

    @commands.command(name="move")
    async def move(self, ctx, *, spots: str = ""):
        """move a queued track. usage: .move 3 1"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.queue:
            return await ctx.warn("the queue is empty.")
        parts = (spots or "").replace("->", " ").replace(">", " ").split()
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            return await ctx.warn("usage: `.move 3 1` takes track 3 and puts it first")
        start, end = int(parts[0]) - 1, int(parts[1]) - 1
        total = len(player.queue)
        if not 0 <= start < total or not 0 <= end < total:
            return await ctx.warn(f"pick 1-{total}.")
        if start == end:
            return await ctx.warn("that is the same spot.")
        track = player.queue.pop(start)
        player.queue.insert(end, track)
        await ctx.approve(f"moved {label(track)} to `{end + 1:02d}`.")

    @commands.command(name="jump", aliases=["skipto"])
    async def jump(self, ctx, *, where: str = ""):
        """play a queued track now. usage: .jump 4"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.queue:
            return await ctx.warn("the queue is empty.")
        token = (where or "").strip()
        if not token.isdigit():
            return await ctx.warn("usage: `.jump 4` · `.queue` shows the numbers")
        index = int(token) - 1
        if not 0 <= index < len(player.queue):
            return await ctx.warn(f"pick 1-{len(player.queue)}.")
        dropped = index
        track = player.queue[index]
        del player.queue[:index + 1]
        try:
            await player.play(track)
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        above = f" · dropped {dropped} above it" if dropped else ""
        await ctx.approve(f"jumped to {label(track)}{above} · {len(player.queue)} waiting")

    @commands.command(name="grab")
    async def grab(self, ctx):
        """the link for the current track. usage: .grab"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        track = player.current
        if track is None:
            return await ctx.warn("nothing is playing.")
        lines = [f"### now playing\n{label(track)} · `{mmss(getattr(track, 'length', 0))}`"]
        uri = str(getattr(track, "uri", "") or "")
        lines.append(f"<{uri}>" if uri else "-# the node gave no link for this one")
        await ctx.send("\n".join(lines))

    # ------------------------------------------------------------ state
    @commands.command(name="queue", aliases=["q"])
    async def queue(self, ctx, page: str = "1"):
        """what is waiting. usage: .queue / .queue 2"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        if not player.queue:
            return await ctx.warn("the queue is empty.")

        items = list(player.queue)
        pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
        try:
            wanted = max(1, min(pages, int(page)))
        except (TypeError, ValueError):
            wanted = 1

        start = (wanted - 1) * PAGE_SIZE
        lines = [f"### queue · {len(items)} tracks · ~{mmss(queue_length(player.queue))}"]
        if player.current is not None:
            lines.append(f"`▶` {label(player.current)} · `{mmss(player.current.length)}`")
        for index, track in enumerate(items[start:start + PAGE_SIZE], start=start + 1):
            lines.append(f"`{index:02d}` {label(track)} · `{mmss(track.length)}`")
        if pages > 1:
            lines.append(f"-# page {wanted}/{pages} · `.queue {wanted + 1 if wanted < pages else 1}`")
        await ctx.send("\n".join(lines))

    @commands.command(name="nowplaying", aliases=["np", "currentsong"])
    async def nowplaying(self, ctx):
        """the current track with a seek bar. usage: .np"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        track = player.current
        if track is None:
            return await ctx.warn("nothing is playing.")

        length = int(getattr(track, "length", 0) or 0)
        position = max(0, min(int(player.position or 0), length or 0))
        seek = bar(position, length)
        where = f"\n`{mmss(position)} {seek} {mmss(length)}`" if seek else ""
        await ctx.send(
            f"### now playing\n{label(track)}{where}\n"
            f"-# {len(player.queue)} waiting · volume {player.volume}% · loop {player.mode}"
        )

    @commands.command(name="volume", aliases=["vol"])
    async def volume(self, ctx, value: str = ""):
        """0 to 150. usage: .volume 40"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        token = (value or "").strip().rstrip("%")
        if not token:
            return await ctx.send(f"volume · **{player.volume}%** (0–{MAX_VOLUME})")
        try:
            amount = int(token)
        except ValueError:
            return await ctx.warn(f"usage: `.volume 0-{MAX_VOLUME}`")
        amount = max(0, min(amount, MAX_VOLUME))
        try:
            await player.set_volume(amount)
        except nodes.MusicError as exc:
            return await ctx.warn(str(exc))
        await ctx.approve(f"volume · **{amount}%**")

    @commands.command(name="loop", aliases=["repeat"])
    async def loop(self, ctx, mode: str = ""):
        """off, track or queue. usage: .loop track"""
        player = self._player(ctx)
        if player is None:
            return await ctx.warn("i am not in a voice channel.")
        modes = {
            "off": "off",
            "none": "off",
            "track": "track",
            "song": "track",
            "queue": "queue",
            "all": "queue",
        }
        token = (mode or "").strip().lower()
        if not token:
            token = {"off": "track", "track": "queue"}.get(player.mode, "off")
        if token not in modes:
            return await ctx.warn("usage: `.loop off` · `.loop track` · `.loop queue`")
        player.mode = modes[token]
        if player.mode == "off":
            return await ctx.approve("loop off.")
        await ctx.approve(f"looping the {player.mode}.")

    @commands.command(name="services", aliases=["sources"])
    async def services(self, ctx):
        """which services this node can search. usage: .services"""
        node = await self._ensure(ctx)
        if node is None:
            return
        have = list(getattr(node, "sources", []) or [])
        prefix = getattr(node, "prefix", "") or ""
        lines = ["### services"]
        lines.append(" · ".join(f"`{name}`" for name in have) if have else "the node did not list its sources")
        plugins = list(getattr(node, "plugins", []) or [])
        if plugins:
            lines.append("plugins · " + " · ".join(f"`{name}`" for name in plugins))
        if "soundcloud" in have and not any("soundy" in name.lower() for name in plugins):
            lines.append("-# no soundy plugin: soundcloud cannot play. redeploy the node")
        version = getattr(node, "version", "") or ""
        if version:
            lines.append(f"node · lavalink **{version}**")
            if _older(version):
                lines.append(
                    "-# node is older than 4.2.0: discord voice needs 4.2.0 or newer (DAVE). "
                    "redeploy the node"
                )
        if prefix:
            lines.append(f"searching · **{prefix}** · `{PREFIX_OF.get(prefix, prefix)}:<query>`")
        else:
            lines.append("searching · nothing we know · send a link instead")
        lines.append("-# another one for one search: `.play spsearch: ocean drive`")
        lines.append("-# more services: set them up on your node, then `.music`")
        await ctx.send("\n".join(lines))

    @commands.command(name="music", aliases=["lavalink"])
    async def music(self, ctx):
        """which node is in use, and how to set yours. usage: .music"""
        state = self._state()
        configured = nodes.from_config(self.bot)
        lines = ["### music"]

        if state.get("ready"):
            where = "ours, local" if state.get("local") else f"`{state.get('identifier')}`"
            lines.append(f"node · `{state.get('uri')}` · {where}")
        else:
            lines.append("node · not connected yet, `.play <song>` starts it")

        if configured is None:
            lines.append("your node · unset. set `LAVALINK_URI` + `LAVALINK_PASSWORD`")
            lines.append("-# or `settings.music.uri` / `settings.music.password` from the dashboard")
        else:
            lines.append(f"your node · `{configured[0]}`")

        node = state.get("node") if state.get("ready") else None
        source = state.get("source") or getattr(node, "prefix", "") or ""
        if source:
            lines.append(f"search · **{source}** · `{PREFIX_OF.get(source, source)}:<query>`")
        else:
            lines.append("search · nothing usable yet. `.services` lists what the node has")

        player = self._player(ctx)
        if player is not None:
            channel = getattr(player, "channel", None)
            lines.append(
                f"voice · **{discord.utils.escape_markdown(getattr(channel, 'name', '?'))}** · "
                f"{len(player.queue)} waiting · volume {player.volume}%"
            )

        if not state.get("ready") and configured is None:
            lines.append("-# with no node set and `java` on the host, we download and run one ourselves")
        lines.append("-# `.play` `.pause` `.resume` `.skip` `.stop` `.queue` `.np` `.volume` `.loop`")
        lines.append("-# `.seek` `.remove` `.clear` `.shuffle` `.move` `.jump` `.grab` `.leave` `.vjoin` `.services`")
        await ctx.send("\n".join(lines))
