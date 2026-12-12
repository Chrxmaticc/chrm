"""A small Lavalink v4 client: REST load, one socket, one player per guild.

Why not ``wavelink``: it declares ``discord.py`` as a dependency, the engine runs
``discord.py-self``, and pip installs both -- two distributions that write the
same ``discord`` package, so the last one wins and the engine boots against the
wrong fork. The lock is ``pip install -r requirements.txt`` on Render, so there is
no place to say ``--no-deps``. This module is the part of Lavalink we actually
use, on the ``aiohttp`` the engine already depends on:

    node.load("never gonna give you up")   -> [Track] or a Playlist
    channel.connect(cls=Player, ...)       -> forwards the voice state
    player.play(track) / pause / seek / set_volume / stop / disconnect

Protocol notes that are easy to get wrong:

* Lavalink connects with the password in a header, not in the URL, and originates
  the socket from *us* as a websocket **client**.
* A player is only "there" after ``voiceUpdate``, which needs both halves of the
  handshake: ``session_id`` from ``VOICE_STATE_UPDATE`` and the token+endpoint
  from ``VOICE_SERVER_UPDATE``. Either order is possible, so both are stored and
  the send happens when the second one lands.
* Track end is announced to us; nothing plays by itself. :meth:`Player._on_track_end`
  is the only place that decides what comes next.
"""
from __future__ import annotations

import asyncio
import json
import time

import aiohttp
import discord

#: how long to wait for Lavalink's ``ready`` frame
READY_TIMEOUT = 15.0
#: seconds before the one retry of a failed lookup
RETRY_DELAY = 0.8
#: seconds between reconnect attempts, in order
RECONNECT_DELAYS = (1.0, 3.0, 9.0)
#: Lavalink wants a client name in the handshake
CLIENT_NAME = "chrm/1.0"

#: search prefix per source manager, in Lavalink's own spelling. A bare query is
#: not valid in v4, so every search needs one of these in front of it.
PREFIX_OF = {
    "deezer": "dzsearch",
    "applemusic": "amsearch",
    "spotify": "spsearch",
    "yandexmusic": "ymsearch",
    "tidal": "tdsearch",
    "qobuz": "qbsearch",
    "jiosaavn": "jssearch",
    "vkmusic": "vksearch",
    "soundcloud": "scsearch",
    # soundy is the soundcloud plugin that reads the one format soundcloud still
    # serves; it answers the same scsearch: prefix
    "soundy": "scsearch",
    "bandcamp": "bcsearch",
}

#: tried in this order when the person did not name a source. Soundcloud needs
#: no key on any node, so it is first; the rest need keys, and deezer needs the
#: arl cookie, which only a browser's devtools can read.
FALLBACK_SOURCES = (
    "soundcloud",
    "soundy",
    "deezer",
    "applemusic",
    "spotify",
    "yandexmusic",
)

#: the backup search. Soundcloud answers it, with no plugin and no key, so every
#: node has it.
BACKUP_PREFIX = "scsearch"

#: a query that already says where to look, so it is left alone. Youtube is not
#: in here on purpose: this bot never searches it.
KNOWN_PREFIXES = tuple(PREFIX_OF.values()) + (
    "dzisrc",
    "dzrec",
    "dzprev",
    "sprec",
    "http",
    "https",
    "local",
    "file",
)


#: mobile hosts that a source manager may not match. A phone share gives
#: ``m.soundcloud.com``, and lavalink only knows the main host.
MOBILE_HOSTS = {
    "m.soundcloud.com": "soundcloud.com",
    "m.deezer.com": "deezer.com",
}


class MusicError(Exception):
    """A problem the user has to fix. ``str(error)`` is safe to show in chat."""


def _plain_cause(cause: str) -> str:
    """``java.io.IOException: 429`` -> ``429``; a line with no class name is kept."""
    text = (cause or "").strip()
    if not text:
        return ""
    line = text.splitlines()[0].strip()
    head, sep, tail = line.partition(": ")
    if sep and tail and head.endswith(("Exception", "Error", "Throwable")):
        return tail.strip()
    return line


def _plain_host(text: str) -> str:
    """``https://m.soundcloud.com/x`` -> ``https://soundcloud.com/x``."""
    low = text.lower()
    for mobile, plain in MOBILE_HOSTS.items():
        if mobile in low:
            start = low.index(mobile)
            text = text[:start] + plain + text[start + len(mobile):]
            low = text.lower()
    return text


def _deep_cause(block: dict) -> str:
    """The last ``Caused by:`` line in the stack traces, or ``""``.

    Lavalink wraps every lookup fault in the same sentence, and the reason worth
    reading is at the bottom of ``causeStackTrace``: a status code, a timeout, or
    the name of the thing that went wrong.
    """
    parts = []
    exception = block.get("exception")
    for source in (block, exception if isinstance(exception, dict) else {}):
        for key in ("cause", "causeStackTrace", "stackTrace"):
            value = source.get(key)
            if isinstance(value, str):
                parts.append(value)
    deepest = ""
    for text in parts:
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("Caused by:"):
                deepest = line[len("Caused by:"):].strip()
    return deepest


def _load_error(data, identifier: str = "") -> str:
    """A line for a failed load.

    Lavalink often says only "something went wrong while looking up the track"
    and puts the reason in ``cause``. The reason is printed whole, and the common
    ones become a sentence a person can act on. When nothing is usable, the raw
    answer goes in the line, so the chat alone is enough to report the fault.
    """
    block = data if isinstance(data, dict) else {}
    try:
        print(f"[MUSIC] load error for {identifier!r}: {json.dumps(block)[:400]}")
    except (TypeError, ValueError):
        print(f"[MUSIC] load error for {identifier!r}: {block}")
    if not block:
        return "could not load that track. the node gave an empty answer. try again."
    exception = block.get("exception")
    bits = [str(block.get(key) or "") for key in ("message", "cause")]
    if isinstance(exception, dict):
        bits.extend(str(exception.get(key) or "") for key in ("message", "cause"))
    stack = _deep_cause(block)
    text = " ".join(bits).lower()
    if stack:
        text = f"{text} {stack.lower()}"
    for words, line in (
        (
            ("429", "too many requests", "rate limit"),
            "the service is limiting the node. wait a minute, then try again.",
        ),
        (("timed out", "timeout"), "the service answered too slowly. try again."),
        (("404", "no tracks", "not found"), "the service does not have that track."),
        (("401", "403", "invalid client", "unauthorized"), "the node could not sign in to the service."),
        (("500", "502", "503", "504", "unavailable"), "the service is down for a moment. try again."),
        (
            ("did not detect any supported formats",),
            "the node cannot read this service's audio format.",
        ),
    ):
        if any(word in text for word in words):
            return f"could not load that track. {line}"
    cause = str(block.get("cause") or "").strip()
    if not cause and isinstance(exception, dict):
        cause = str(exception.get("cause") or "").strip()
    plain = _plain_cause(stack or cause)
    if plain and "something went wrong" not in plain.lower():
        return f"could not load that track: {plain[:140]}"
    raw = str(block.get("message") or "").strip()
    if raw and "something went wrong" not in raw.lower():
        return f"could not load that track: {raw[:140]}"
    # a stack trace is too long for chat: keep the fields that name the fault
    short = {key: value for key, value in block.items() if "stacktrace" not in str(key).lower()}
    try:
        detail = json.dumps(short, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError):
        detail = str(short)
    return f"could not load that track. the node did not say why: {detail[:160]}"


class Track:
    """One playable result. ``encoded`` is the whole track for Lavalink."""

    __slots__ = ("encoded", "title", "author", "length", "uri", "is_stream", "identifier")

    def __init__(self, payload: dict):
        info = payload.get("info") or {}
        self.encoded = str(payload.get("encoded") or "")
        self.title = str(info.get("title") or "unknown")
        self.author = str(info.get("author") or "")
        try:
            self.length = int(info.get("length") or 0)
        except (TypeError, ValueError):
            self.length = 0
        self.uri = str(info.get("uri") or "")
        self.is_stream = bool(info.get("isStream"))
        self.identifier = str(info.get("identifier") or "")

    @classmethod
    def from_event(cls, payload) -> "Track | None":
        data = payload.get("track") if isinstance(payload, dict) and "track" in payload else payload
        return cls(data) if isinstance(data, dict) and data.get("encoded") else None

    def __repr__(self) -> str:
        return f"<Track {self.title!r} {self.length}ms>"


class Playlist:
    """A loaded playlist: its name and the tracks in it."""

    __slots__ = ("name", "tracks")

    def __init__(self, payload: dict):
        info = payload.get("info") or {}
        self.name = str(info.get("name") or "playlist")
        self.tracks = [Track(item) for item in payload.get("tracks") or [] if isinstance(item, dict)]


class Node:
    """One Lavalink server: ``GET /v4/loadtracks`` plus the ``/v4/websocket``."""

    def __init__(self, uri: str, password: str, identifier: str = "chrm"):
        self.uri = uri.rstrip("/")
        self.password = password
        self.identifier = identifier
        self.users = 0
        self.players: dict[int, "Player"] = {}
        #: source names the node reported, and the one we search
        self._info = None
        self.prefer: tuple[str, ...] = ()
        self.prefix = ""
        self._client = None
        self._session = None
        self._ws = None
        self._listener = None
        self._closing = False

    # ------------------------------------------------------------ plumbing
    def _http(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            # searches can take longer than the dashboard's 10s budget
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        return self._session

    @property
    def headers(self) -> dict:
        return {"Authorization": self.password}

    @property
    def sources(self) -> list[str]:
        """Source managers the node said it has, lowercased. Empty if unknown."""
        info = self._info or {}
        return [str(name).lower() for name in info.get("sourceManagers") or [] if name]

    @property
    def plugins(self) -> list[str]:
        """Plugin names the node reported, with versions."""
        info = self._info or {}
        names = []
        for item in info.get("plugins") or []:
            if isinstance(item, dict) and item.get("name"):
                version = str(item.get("version") or "").strip()
                names.append(f"{item.get('name')} {version}".strip())
        return names

    async def info(self) -> dict:
        """``GET /v4/info``: version, source managers, plugins. Cached.

        This is how the bot adapts to *your* node instead of assuming: whatever
        sources it runs are the sources the bot can use, and nothing else.
        """
        if self._info is not None:
            return self._info
        try:
            async with self._http().get(f"{self.uri}/v4/info", headers=self.headers) as resp:
                if resp.status != 200:
                    print(f"[MUSIC] node {self.identifier} info answered {resp.status}")
                    return {}
                data = await resp.json()
        except Exception as exc:  # noqa: BLE001 - info is a nicety, not a blocker
            print(f"[MUSIC] node {self.identifier} info failed: {type(exc).__name__}: {exc}")
            return {}
        self._info = data if isinstance(data, dict) else {}
        return self._info

    def pick_source(self, prefer=()) -> str:
        """The first source both wanted and present on the node, or ``""``."""
        have = set(self.sources)
        for name in tuple(prefer or ()) + FALLBACK_SOURCES:
            key = str(name or "").strip().lower()
            if key in have and key in PREFIX_OF:
                return key
        return ""

    async def prepare(self, prefer=()) -> str:
        """Read the node's sources and remember the one to search."""
        self.prefer = tuple(str(name).strip().lower() for name in prefer or () if str(name).strip())
        await self.info()
        self.prefix = self.pick_source(self.prefer)
        return self.prefix

    def prefixed(self, query: str) -> str:
        """Add the search prefix, unless the query is a link or names its own."""
        text = (query or "").strip()
        if not text:
            return text
        text = _plain_host(text)
        low = text.lower()
        for prefix in KNOWN_PREFIXES:
            if low.startswith(f"{prefix}:"):
                return text
        if "://" in low or low.startswith("www."):
            return text
        if not self.prefix:
            return text
        return f"{PREFIX_OF[self.prefix]}:{text}"

    @property
    def ws_url(self) -> str:
        base = self.uri.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        return f"{base}/v4/websocket"

    async def close(self):
        self._closing = True
        if self._listener is not None:
            self._listener.cancel()
            self._listener = None
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        self._ws = None
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    # ------------------------------------------------------------ rest
    async def load(self, query: str):
        """Search, or resolve a link. Returns ``[Track]``, :class:`Playlist` or ``[]``.

        An error or an empty answer is asked once more. These lookups fail now and
        then for no reason -- a rate limit, a slow api -- and the second ask works.
        A plain search that still gives nothing is asked once on soundcloud, the
        one source every node has.
        """
        identifier = self.prefixed(query)
        payload = {}
        for attempt in (0, 1):
            payload = await self._request(identifier)
            if not self._gave_nothing(payload) or attempt:
                break
            await asyncio.sleep(RETRY_DELAY)
        if self._gave_nothing(payload) and self._backup_fits(query, identifier):
            backup = f"{BACKUP_PREFIX}:{query.strip()}"
            print(f"[MUSIC] {identifier!r} gave nothing, asking {backup!r}")
            payload, identifier = await self._request(backup), backup
        return self._parse(payload, identifier)

    @staticmethod
    def _gave_nothing(payload: dict) -> bool:
        """True for an error, an empty answer, or no ``loadType`` at all."""
        return str(payload.get("loadType") or "").lower() in ("error", "empty", "")

    def _backup_fits(self, query: str, identifier: str) -> bool:
        """A plain search can be asked on soundcloud, unless it just was."""
        text = (query or "").strip()
        if not text or "://" in text or text.lower().startswith("www."):
            return False
        if identifier.lower().startswith(f"{BACKUP_PREFIX}:"):
            return False
        have = set(self.sources)
        return not have or "soundcloud" in have or "soundy" in have

    async def _request(self, identifier: str) -> dict:
        """One ``/v4/loadtracks`` call. Raises :class:`MusicError` on a bad answer."""
        try:
            async with self._http().get(
                f"{self.uri}/v4/loadtracks",
                params={"identifier": identifier},
                headers=self.headers,
            ) as resp:
                if resp.status == 401:
                    raise MusicError("the node rejected the password. check `LAVALINK_PASSWORD`.")
                if resp.status != 200:
                    raise MusicError(f"the node answered **{resp.status}** for that search.")
                payload = await resp.json()
        except MusicError:
            raise
        except asyncio.TimeoutError:
            raise MusicError("the node did not answer the search in time.") from None
        except Exception as exc:  # noqa: BLE001 - dns, tls, refused
            raise MusicError(f"could not reach the node: {type(exc).__name__}: {exc}") from None
        return payload if isinstance(payload, dict) else {}

    def _parse(self, payload: dict, identifier: str = ""):
        kind = str(payload.get("loadType") or "")
        data = payload.get("data")
        if kind in ("TRACK", "track"):
            track = Track.from_event(data)
            return [track] if track else []
        if kind in ("SEARCH", "search"):
            return [Track(item) for item in data or [] if isinstance(item, dict)]
        if kind in ("PLAYLIST", "playlist"):
            playlist = Playlist(data or {})
            # several sources answer a search with a playlist (soundy returns up
            # to ten tracks that way). A search is a list of picks, not a queue.
            if any(identifier.lower().startswith(f"{prefix}:") for prefix in PREFIX_OF.values()):
                return playlist.tracks
            return playlist
        if kind in ("EMPTY", "empty"):
            return []
        raise MusicError(_load_error(data, identifier))

    # ------------------------------------------------------------ socket
    async def connect(self, client) -> "Node":
        """Open the websocket and wait for ``ready``. Raises :class:`MusicError`."""
        if client is not None:
            self._client = client
        self.users = getattr(getattr(self._client, "user", None), "id", 0) or 0
        try:
            self._ws = await self._http().ws_connect(
                self.ws_url,
                headers={
                    **self.headers,
                    "User-Id": str(self.users),
                    "Client-Name": CLIENT_NAME,
                },
                heartbeat=30,
                max_msg_size=0,
            )
            ready = await asyncio.wait_for(self._ws.receive_json(), READY_TIMEOUT)
        except MusicError:
            raise
        except asyncio.TimeoutError:
            raise MusicError("the node accepted the socket but never said ready.") from None
        except Exception as exc:  # noqa: BLE001 - refused, 401, not lavalink
            raise MusicError(
                f"could not open the node socket at `{self.ws_url}`: {type(exc).__name__}: {exc}"
            ) from None

        if str(ready.get("op")) != "ready":
            raise MusicError(f"`{self.uri}` did not answer like lavalink v4 (no ready frame).")
        self._closing = False
        self._listener = asyncio.create_task(self._listen())
        return self

    async def send(self, payload: dict) -> None:
        if self._ws is None or self._ws.closed:
            raise MusicError("the node socket is closed.")
        try:
            await self._ws.send_json(payload)
        except Exception as exc:  # noqa: BLE001 - socket died between checks
            raise MusicError(f"could not talk to the node: {type(exc).__name__}: {exc}") from None

    async def _listen(self):
        assert self._ws is not None
        try:
            async for message in self._ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    if message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                    continue
                try:
                    payload = json.loads(message.data)
                except ValueError:
                    continue
                await self._dispatch(payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a dead socket is not a crash
            print(f"[MUSIC] node {self.identifier} socket: {type(exc).__name__}: {exc}")
        if not self._closing:
            print(f"[MUSIC] node {self.identifier} dropped; reconnecting")
            asyncio.create_task(self._reconnect())

    async def _reconnect(self):
        for delay in RECONNECT_DELAYS:
            await asyncio.sleep(delay)
            try:
                if self._ws is not None and not self._ws.closed:
                    await self._ws.close()
                await self.connect(None)
            except Exception:  # noqa: BLE001 - try the next delay
                continue
            for player in list(self.players.values()):
                await player.resend_voice()
            print(f"[MUSIC] node {self.identifier} back up")
            return
        print(f"[MUSIC] node {self.identifier} stayed down")

    async def _dispatch(self, payload: dict) -> None:
        op = str(payload.get("op") or "")
        if op == "playerUpdate":
            player = self.players.get(_as_int(payload.get("guildId")))
            if player is not None:
                player._on_player_update(payload.get("state") or {})
            return
        if op != "event":
            return
        player = self.players.get(_as_int(payload.get("guildId")))
        if player is None:
            return
        kind = str(payload.get("type") or "")
        if kind == "TrackStartEvent":
            player._on_track_start(Track.from_event(payload))
        elif kind == "TrackEndEvent":
            await player._on_track_end(str(payload.get("reason") or ""))
        elif kind == "TrackExceptionEvent":
            print(f"[MUSIC] track error in {payload.get('guildId')}: {payload.get('exception')}")
            await player._on_track_end("exception")
        elif kind == "TrackStuckEvent":
            await player._on_track_end("stuck")
        elif kind == "WebSocketClosedEvent":
            print(f"[MUSIC] voice socket closed in {payload.get('guildId')}: {payload.get('code')}")


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


class Player(discord.VoiceProtocol):
    """The voice connection plus the Lavalink player on the other end of it.

    ``discord.py`` talks to this object for voice state, so the account joins the
    channel exactly like a normal voice client would; the audio stays on the node.
    """

    def __init__(self, client, channel, *, node: "Node | None" = None):
        super().__init__(client, channel)
        self.node = node
        self.session_id: str | None = None
        self._server: dict | None = None
        self._ready = asyncio.Event()
        self._pending = None
        self._connected = False
        #: True when a track end should pull the next one (``.skip``) instead of
        #: staying quiet (``.stop``)
        self._advance = False

        self.queue: list[Track] = []
        #: "off", "track" or "queue"
        self.mode = "off"
        self.current: Track | None = None
        self.playing = False
        self.paused = False
        self.volume = 100

        self._position = 0
        self._position_time = time.monotonic()

    # ------------------------------------------------------------ discord side
    @property
    def guild(self):
        return getattr(self.channel, "guild", None)

    @property
    def guild_id(self) -> int:
        guild = self.guild
        return int(getattr(guild, "id", 0) or 0)

    @property
    def position(self) -> int:
        """Elapsed milliseconds, interpolated between player updates."""
        if not self.playing or self.paused:
            return self._position
        drift = int((time.monotonic() - self._position_time) * 1000)
        length = self.current.length if self.current else 0
        value = self._position + max(0, drift)
        return min(value, length) if length else value

    async def connect(self, *, timeout: float, reconnect: bool, self_deaf=False, self_mute=False, self_video=False):
        if self.node is None:
            raise MusicError("this player has no node.")
        if self.guild is None:
            raise MusicError("voice needs a server channel, not a dm.")
        self.node.players[self.guild_id] = self
        await self.guild.change_voice_state(channel=self.channel, self_deaf=self_deaf, self_mute=self_mute)
        try:
            await asyncio.wait_for(self._ready.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            # drop the player, but do not leave: the account is the person using
            # it, so a failed join must not pull them out of their channel
            await self._forget()
            raise
        self._connected = True
        if self._pending is not None:
            track, self._pending = self._pending, None
            await self.play(track)

    async def disconnect(self, *, force: bool = False):
        if self.node is not None:
            try:
                await self.node.send({"op": "destroy", "guildId": str(self.guild_id)})
            except MusicError:
                pass
            self.node.players.pop(self.guild_id, None)
        self.queue.clear()
        self.current = None
        self.playing = False
        self._connected = False
        self._ready.clear()
        self.session_id = None
        self._server = None
        if self.guild is not None:
            try:
                await self.guild.change_voice_state(channel=None)
            except Exception as exc:  # noqa: BLE001 - gateway may be gone
                print(f"[MUSIC] leave failed: {type(exc).__name__}: {exc}")
        self.cleanup()

    async def _forget(self) -> None:
        """Drop the player on the node without leaving the voice channel."""
        if self.node is not None:
            try:
                await self.node.send({"op": "destroy", "guildId": str(self.guild_id)})
            except MusicError:
                pass
            self.node.players.pop(self.guild_id, None)
        self.cleanup()

    async def move_to(self, channel) -> None:
        self.channel = channel
        if self.guild is not None:
            await self.guild.change_voice_state(channel=channel, self_deaf=False)

    # ------------------------------------------------------------ voice handshake
    async def on_voice_state_update(self, data) -> None:
        session = data.get("session_id")
        if session:
            self.session_id = str(session)
            await self._send_voice_update()

    async def on_voice_server_update(self, data) -> None:
        self._server = data or {}
        await self._send_voice_update()

    async def _send_voice_update(self) -> None:
        if self.node is None or not self.session_id or not self._server:
            return
        event = {
            "token": self._server.get("token"),
            "endpoint": self._server.get("endpoint"),
            "guild_id": str(self.guild_id),
        }
        try:
            await self.node.send({
                "op": "voiceUpdate",
                "guildId": str(self.guild_id),
                "sessionId": self.session_id,
                "event": event,
            })
        except MusicError as exc:
            print(f"[MUSIC] voice update failed: {exc}")
            return
        if not self._ready.is_set():
            self._ready.set()

    async def resend_voice(self) -> None:
        """After a node reconnect, hand it the voice state again."""
        self._ready.clear()
        await self._send_voice_update()

    # ------------------------------------------------------------ lavalink side
    async def play(self, track: Track) -> Track:
        if self.node is None:
            raise MusicError("this player has no node.")
        if not self._ready.is_set():
            self._pending = track
            return track
        await self.node.send({
            "op": "play",
            "guildId": str(self.guild_id),
            "track": {"encoded": track.encoded},
            "volume": self.volume,
        })
        self.current = track
        self.playing = True
        self.paused = False
        self._position = 0
        self._position_time = time.monotonic()
        return track

    async def pause(self, value: bool, /) -> None:
        await self._send({"op": "pause", "pause": bool(value)})
        self.paused = bool(value)
        self._position = self.position
        self._position_time = time.monotonic()

    async def set_volume(self, value: int = 100, /) -> None:
        self.volume = max(0, min(int(value), 1000))
        await self._send({"op": "volume", "volume": self.volume})

    async def stop(self) -> None:
        """Stop the current track and do not start the next one."""
        self._advance = False
        await self._send({"op": "stop"})
        self.playing = False
        self.paused = False
        self.current = None
        self._position = 0

    async def skip(self) -> None:
        """Stop the current track; the end event then pulls the next one."""
        self._advance = True
        await self._send({"op": "stop"})
        self._position = 0

    async def _send(self, payload: dict) -> None:
        if self.node is None:
            raise MusicError("this player has no node.")
        await self.node.send({**payload, "guildId": str(self.guild_id)})

    # ------------------------------------------------------------ node callbacks
    def _on_player_update(self, state: dict) -> None:
        try:
            self._position = int(state.get("position") or 0)
        except (TypeError, ValueError):
            return
        self._position_time = time.monotonic()
        if state.get("connected") is False:
            self.playing = False

    def _on_track_start(self, track: Track | None) -> None:
        if track is not None:
            self.current = track
        self.playing = True
        self.paused = False
        self._position = 0
        self._position_time = time.monotonic()

    async def _on_track_end(self, reason: str) -> None:
        finished = self.current
        self.playing = False
        self.paused = False
        self._position = 0

        if reason == "replaced":
            return
        if reason == "stopped" and not self._advance:
            return
        if reason == "cleanup":
            return
        self._advance = False

        if self.mode == "track" and finished is not None:
            await self.play(finished)
            return
        if self.queue:
            if self.mode == "queue" and finished is not None:
                self.queue.append(finished)
            await self.play(self.queue.pop(0))
            return
        self.current = None
