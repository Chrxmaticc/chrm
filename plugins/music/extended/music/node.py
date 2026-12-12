"""Where the audio comes from: your Lavalink node, or one we start ourselves.

Lavalink does the decoding, so this account never touches the audio stream. Two
ways to get a node, checked in this order:

1. **yours** -- ``LAVALINK_URI`` + ``LAVALINK_PASSWORD`` in the environment, or
   ``settings.music.uri`` / ``settings.music.password`` from the dashboard. Point
   it at a node on a host that keeps UDP: Railway, Fly.io or a VPS. Render drops
   UDP, so voice cannot work there. The bot reads that node's ``/v4/info`` and
   uses whatever sources it runs, so nothing has to match here.
2. **ours** -- with neither set, and ``java`` on the host, :func:`start_local`
   downloads ``Lavalink.jar`` into ``lavalink/``, writes an ``application.yml``
   with a generated password and the LavaSrc plugin, and runs it on a free local
   port. ``MUSIC_LOCAL_NODE=0`` turns it off and nothing is downloaded.

SoundCloud is the default, because it needs no key on any node. Deezer plays its
own audio, but it needs the ``arl`` cookie of a logged-in deezer account; that
cookie is HttpOnly, so only a browser's devtools can read it. Set ``DEEZER_ARL``
(or put it in the node's ``application.yml``) to turn deezer on. Spotify and
Apple Music have no audio of their own -- LavaSrc mirrors them onto a direct
source -- so ``MUSIC_SOURCES`` turns them on for links and searches. There is no
youtube path at all: not in the search, not in the plugin list.
"""
from __future__ import annotations

import asyncio
import atexit
import os
import secrets
import shutil
import socket
import subprocess
import time

import aiohttp

from .lavalink import PREFIX_OF, MusicError, Node

#: shown once per account, before the first music command does anything
WARNING = (
    "### music · are you sure?\n"
    "**you sure u wanna use this?**\n"
    "your mic needs to be on. you can use your own lavalink, or use ours.\n"
    "also: streaming unlicensed or leaked music will get ya banned from chrm.\n"
    "-# send the same command again to accept."
)

#: where our own node lives
NODE_DIR = "lavalink"
JAR_PATH = os.path.join(NODE_DIR, "Lavalink.jar")
PLUGIN_DIR = os.path.join(NODE_DIR, "plugins")
CONFIG_PATH = os.path.join(NODE_DIR, "application.yml")
LOG_PATH = os.path.join(NODE_DIR, "lavalink.log")
PASSWORD_PATH = os.path.join(NODE_DIR, "password.txt")

#: the Lavalink release asset
JAR_URL = "https://github.com/lavalink-devs/Lavalink/releases/latest/download/Lavalink.jar"

#: the plugin that brings deezer (and spotify/apple music links) to the node
LAVASRC_DEPENDENCY = "com.github.topi314.lavasrc:lavasrc-plugin:4.8.3"
LAVASRC_REPOSITORY = "https://maven.lavalink.dev/releases"
#: soundcloud now serves only fragmented-mp4 streams, and lavalink's own source
#: cannot read them, so this plugin answers scsearch: instead. It is not on a
#: maven that lavalink can download from, so the jar comes from its release.
SOUNDY_URL = (
    "https://github.com/lpaiu-cs/soundy-plugin/releases/download/v1.1.1/"
    "soundy-plugin-1.1.1.jar"
)
SOUNDY_JAR = os.path.join(PLUGIN_DIR, "soundy-plugin-1.1.1.jar")

#: what we search when the person did not say. soundcloud needs no key anywhere
DEFAULT_SOURCES = "soundcloud"

#: hosts that cannot send voice: they drop UDP, so the lavalink join times out
#: with 500 "Failed to connect to voice server" and no audio flows
NO_VOICE_HOSTS = ("onrender.com",)

#: a keyed source needs these in ``plugins.lavasrc`` before it will start
REQUIRED_KEYS = {
    "deezer": ("arl", "masterDecryptionKey"),
    "spotify": ("clientId", "clientSecret"),
}

#: and these are the env vars that fill them
SOURCE_ENV = {
    "deezer": ("DEEZER_ARL", "DEEZER_MASTER_KEY"),
    "spotify": ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET"),
}

#: lavalink's own port when there is no TLS
PLAIN_PORT = 2333
#: the public port when the node is behind TLS (Render does this for you)
SECURE_PORT = 443
DEFAULT_PORT = PLAIN_PORT
START_TIMEOUT = 90.0

#: the one local node, shared by every bot instance in this process
_PROCESS = None
_SPEC = None


# ---------------------------------------------------------------- settings
def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _block(bot) -> dict:
    """``settings.music`` from the dashboard blob, or ``{}``."""
    try:
        block = (bot.config.data.get("settings") or {}).get("music") or {}
    except AttributeError:
        block = {}
    return block if isinstance(block, dict) else {}


#: the port to add when a link does not name one
PORT_OF_SCHEME = {"https": SECURE_PORT, "http": PLAIN_PORT}


def _has_port(host: str) -> bool:
    """True when the host part already ends in a port. Handles ``[::1]``."""
    if host.startswith("["):
        return "]:" in host
    return ":" in host


def normalize_uri(raw: str) -> str:
    """``host`` -> ``http://host:2333``; a trailing slash is dropped.

    A link with no port gets the usual one for its scheme: **443** for https,
    which is what Render gives you, and **2333** for http, which is lavalink's
    own default. So ``https://node.example`` opens the socket on 443, and
    ``http://node.example`` opens it on 2333.
    """
    text = (raw or "").strip().rstrip("/")
    if not text:
        return ""
    if "://" not in text:
        text = f"http://{text}"
    scheme, sep, rest = text.partition("://")
    scheme = scheme.lower()
    host, slash, path = rest.partition("/")
    port = PORT_OF_SCHEME.get(scheme)
    if port and not _has_port(host):
        host = f"{host}:{port}"
    return f"{scheme}{sep}{host}{slash}{path}"


def from_config(bot):
    """``(uri, password, identifier)`` from env or the dashboard, or ``None``.

    The environment wins, so a host can set the node once without the dashboard
    blob (which is rewritten on every sync) forgetting it.
    """
    block = _block(bot)

    uri = normalize_uri(_env("LAVALINK_URI") or str(block.get("uri") or ""))
    password = _env("LAVALINK_PASSWORD") or str(block.get("password") or "")
    identifier = _env("LAVALINK_IDENTIFIER") or str(block.get("identifier") or "chrm")
    if not uri or not password:
        return None
    return uri, password, identifier


def wanted_sources(bot) -> tuple[str, ...]:
    """Sources to try, in order. ``MUSIC_SOURCES=deezer,spotify`` or dashboard."""
    raw = _env("MUSIC_SOURCES") or str(_block(bot).get("sources") or "") or DEFAULT_SOURCES
    names = []
    for part in raw.replace(";", ",").split(","):
        name = part.strip().lower().replace(" ", "")
        if name and name not in names:
            names.append(name)
    return tuple(names)


def _creds() -> dict:
    """Keys for the sources our own node can start, read from the environment."""
    return {
        "deezer": {
            "arl": _env("DEEZER_ARL"),
            "masterDecryptionKey": _env("DEEZER_MASTER_KEY"),
        },
        "spotify": {
            "clientId": _env("SPOTIFY_CLIENT_ID"),
            "clientSecret": _env("SPOTIFY_CLIENT_SECRET"),
        },
    }


def no_voice_host(uri: str) -> bool:
    """True when ``uri`` is on a host that drops the UDP a voice join needs."""
    host = uri.partition("://")[2].partition("/")[0].rsplit("@", 1)[-1]
    host = host.partition(":")[0].strip("[]").lower()
    return any(host == name or host.endswith("." + name) for name in NO_VOICE_HOSTS)


def _usable(name: str, creds: dict) -> bool:
    """True when our own node can enable ``name`` with the keys we have."""
    need = REQUIRED_KEYS.get(name)
    if not need:
        return False
    keys = creds.get(name) or {}
    return all(keys.get(key) for key in need)


def local_allowed() -> bool:
    """``MUSIC_LOCAL_NODE=0`` means never download or start anything."""
    return _env("MUSIC_LOCAL_NODE").lower() not in ("0", "false", "no", "off")


# ---------------------------------------------------------------- local node
def _free_port(default: int = DEFAULT_PORT) -> int:
    """The usual port, or any free one when something else already has it."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", default))
            return default
        except OSError:
            pass
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _port_open(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1.0)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _password() -> str:
    """Keep one password between restarts, so a running node stays usable."""
    try:
        with open(PASSWORD_PATH, "r", encoding="utf-8") as handle:
            saved = handle.read().strip()
        if saved:
            return saved
    except OSError:
        pass
    value = secrets.token_urlsafe(24)
    os.makedirs(NODE_DIR, exist_ok=True)
    with open(PASSWORD_PATH, "w", encoding="utf-8") as handle:
        handle.write(value)
    return value


def application_yml(password: str, port: int, sources=("soundcloud",), creds=None) -> str:
    """Our node's config: LavaSrc for ``sources``, and no youtube anywhere.

    A source only goes in when its keys are present, because a half-configured
    source stops the plugin from loading.
    """
    keys = creds if isinstance(creds, dict) else {}
    have = [
        name
        for name in sources
        if name in PREFIX_OF and name != "soundcloud" and name != "soundy"
        and _usable(name, keys)
    ]

    # soundcloud is not here: soundy answers `scsearch:`, and lavalink's own
    # soundcloud source cannot read the format soundcloud serves now.
    listed = "\n".join(f'      - "{PREFIX_OF[name]}:%QUERY%"' for name in have)
    providers = f"    providers:\n{listed}\n" if listed else "    providers: []\n"

    flags = "\n".join(
        f"      {name}: {'true' if name in have else 'false'}"
        for name in (
            "spotify",
            "applemusic",
            "deezer",
            "yandexmusic",
            "flowerytts",
            "vkmusic",
            "tidal",
            "qobuz",
        )
    )

    extra = ""
    for name, fields in (
        ("deezer", ("arl", "masterDecryptionKey")),
        ("spotify", ("clientId", "clientSecret")),
    ):
        if name not in have:
            continue
        block = keys.get(name) or {}
        extra += f"    {name}:\n" + "".join(
            f'      {field}: "{block.get(field, "")}"\n' for field in fields
        )

    return f"""server:
  port: {port}
  address: 127.0.0.1
lavalink:
  pluginsDir: ./plugins
  plugins:
    - dependency: "{LAVASRC_DEPENDENCY}"
      repository: "{LAVASRC_REPOSITORY}"
  server:
    password: "{password}"
    # a voice join that takes longer than this fails with 500 and no audio
    timeouts:
      connectTimeoutMs: 15000
    sources:
      youtube: false
      bandcamp: true
      soundcloud: false
      twitch: true
      vimeo: true
      nico: false
      http: true
      local: false
plugins:
  soundy:
    enabled: true
  lavasrc:
{providers}    sources:
{flags}
{extra}logging:
  level:
    root: INFO
  logback:
    rollingpolicy:
      max-history: 3
"""


async def _download(url: str, path: str) -> int:
    """Stream ``url`` to ``path``. The shared api session times out at 10s."""

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None)) as session:
        async with session.get(url) as resp:
            if resp.status != 200:
                raise MusicError(f"download failed ({resp.status}) for {url}")
            temporary = f"{path}.part"
            with open(temporary, "wb") as handle:
                async for chunk in resp.content.iter_chunked(1 << 15):
                    handle.write(chunk)
            os.replace(temporary, path)
            return os.path.getsize(path)


def stop_local() -> None:
    """Stop the node we started, if any. Safe to call more than once."""
    global _PROCESS
    if _PROCESS is not None and _PROCESS.poll() is None:
        _PROCESS.terminate()
        try:
            _PROCESS.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - slow JVM
            _PROCESS.kill()
    _PROCESS = None


async def start_local(bot=None):
    """Download and run our own node. Returns ``(uri, password, "local")``."""
    global _PROCESS, _SPEC

    if _SPEC is not None and _PROCESS is not None and _PROCESS.poll() is None:
        return _SPEC

    java = shutil.which("java")
    if not java:
        raise MusicError(
            "no `java` on this host, so i cannot start our own node. set "
            "`LAVALINK_URI` and `LAVALINK_PASSWORD` to your lavalink instead."
        )

    os.makedirs(PLUGIN_DIR, exist_ok=True)
    if not os.path.isfile(JAR_PATH):
        print("[MUSIC] downloading Lavalink.jar (about 50 MB, once) ...")
        await _download(JAR_URL, JAR_PATH)
    if not os.path.isfile(SOUNDY_JAR):
        print("[MUSIC] downloading the soundy plugin ...")
        await _download(SOUNDY_URL, SOUNDY_JAR)

    creds = _creds()
    sources = [name for name in wanted_sources(bot) if name != "soundcloud"]
    usable = [name for name in sources if _usable(name, creds)]
    for name in sources:
        if name in usable:
            continue
        need = SOURCE_ENV.get(name)
        if need:
            print(f"[MUSIC] our node leaves {name} off: set {' and '.join(need)}")
        else:
            print(f"[MUSIC] our node leaves {name} off: no key for it here")
    if not usable:
        print("[MUSIC] no source with keys: searches use soundcloud")

    password = _password()
    port = _free_port()
    with open(CONFIG_PATH, "w", encoding="utf-8") as handle:
        handle.write(application_yml(password, port, sources, creds))

    log = open(LOG_PATH, "ab")
    _PROCESS = subprocess.Popen(
        [java, "-jar", "Lavalink.jar"],
        cwd=NODE_DIR,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    atexit.register(stop_local)

    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if _PROCESS.poll() is not None:
            raise MusicError("our node exited on start. read `lavalink/lavalink.log`.")
        if _port_open(port):
            _SPEC = (f"http://127.0.0.1:{port}", password, "local")
            print(f"[MUSIC] local node up on port {port}")
            return _SPEC
        await asyncio.sleep(1.0)

    raise MusicError("our node did not open its port in time. read `lavalink/lavalink.log`.")


# ---------------------------------------------------------------- connect
async def ensure(bot, state: dict):
    """Connect a node once for ``bot``; return it. The node also lands in ``state``.

    Raises :class:`~.lavalink.MusicError` with a line the user can act on.
    """
    if state.get("ready") and isinstance(state.get("node"), Node):
        return state["node"]

    spec = from_config(bot)
    local = spec is None
    if local:
        if not local_allowed():
            raise MusicError(
                "no node set. put `LAVALINK_URI` and `LAVALINK_PASSWORD` in the "
                "environment, or `settings.music.uri` / `settings.music.password`."
            )
        spec = await start_local(bot)

    uri, password, identifier = spec
    if not local and no_voice_host(uri):
        raise MusicError(
            "this node is on render, and render drops udp. lavalink needs udp for "
            "voice, so the join fails with 500 and people see a warning icon. use a "
            "host with udp, like railway, or run our own node."
        )
    node = Node(uri, password, identifier)
    try:
        await node.connect(bot)
        source = await node.prepare(wanted_sources(bot))
    except MusicError:
        await node.close()
        raise

    state.update(
        ready=True, uri=uri, identifier=identifier, local=local, node=node, source=source
    )
    where = f"searching {source}" if source else "no usable search source"
    print(f"[MUSIC] node {identifier} ready at {uri} · {where}")
    return node
