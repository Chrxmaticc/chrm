"""Where the audio comes from: your Lavalink node, or one we start ourselves.

Lavalink does the decoding, so this account never touches the audio stream. Two
ways to get a node, checked in this order:

1. **yours** -- ``LAVALINK_URI`` + ``LAVALINK_PASSWORD`` in the environment, or
   ``settings.music.uri`` / ``settings.music.password`` from the dashboard. This
   is the option that works on Render, where there is no java at all.
2. **ours** -- with neither set, and ``java`` on the host, :func:`start_local`
   downloads ``Lavalink.jar`` and the youtube-source plugin into ``lavalink/``,
   writes an ``application.yml`` with a generated password and runs it on a free
   local port. That is the "lavalink inside the code" the js repo had, in python.
   ``MUSIC_LOCAL_NODE=0`` turns it off and nothing is downloaded.

One node serves every instance in the engine, so :func:`start_local` keeps a
single process for the whole python run and :func:`ensure` opens one socket per
bot.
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

from .lavalink import MusicError, Node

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

#: stable URLs: the Lavalink release asset and the youtube plugin API
JAR_URL = "https://github.com/lavalink-devs/Lavalink/releases/latest/download/Lavalink.jar"
YOUTUBE_API = "https://api.github.com/repos/lavalink-devs/youtube-source/releases/latest"

DEFAULT_PORT = 2333
START_TIMEOUT = 90.0

#: the one local node, shared by every bot instance in this process
_PROCESS = None
_SPEC = None


# ---------------------------------------------------------------- settings
def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def normalize_uri(raw: str) -> str:
    """``host:2333`` -> ``http://host:2333``; a trailing slash is dropped."""
    text = (raw or "").strip().rstrip("/")
    if not text:
        return ""
    if "://" not in text:
        text = f"http://{text}"
    return text


def from_config(bot):
    """``(uri, password, identifier)`` from env or the dashboard, or ``None``.

    The environment wins, so a host can set the node once without the dashboard
    blob (which is rewritten on every sync) forgetting it.
    """
    block = {}
    try:
        block = (bot.config.data.get("settings") or {}).get("music") or {}
    except AttributeError:
        block = {}
    if not isinstance(block, dict):
        block = {}

    uri = normalize_uri(_env("LAVALINK_URI") or str(block.get("uri") or ""))
    password = _env("LAVALINK_PASSWORD") or str(block.get("password") or "")
    identifier = _env("LAVALINK_IDENTIFIER") or str(block.get("identifier") or "chrm")
    if not uri or not password:
        return None
    return uri, password, identifier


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


def application_yml(password: str, port: int) -> str:
    """A minimal Lavalink v4 config: no built-in youtube, plugin does that."""
    return f"""server:
  port: {port}
  address: 127.0.0.1
lavalink:
  pluginsDir: ./plugins
  server:
    password: "{password}"
    sources:
      youtube: false
      bandcamp: true
      soundcloud: true
      twitch: true
      vimeo: true
      nico: false
      http: true
      local: false
plugins:
  youtube:
    enabled: true
    clients:
      - MUSIC
      - ANDROID_VR
      - WEB
      - WEBEMBEDDED
logging:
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


async def _youtube_plugin():
    """``(name, url)`` of the newest ``youtube-plugin-*.jar``, or ``None``."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            async with session.get(
                YOUTUBE_API, headers={"Accept": "application/vnd.github+json"}
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
    except Exception as exc:  # noqa: BLE001 - a missing plugin is not fatal
        print(f"[MUSIC] youtube plugin lookup failed: {type(exc).__name__}: {exc}")
        return None
    for asset in data.get("assets") or []:
        name = str(asset.get("name") or "")
        if name.startswith("youtube-plugin") and name.endswith(".jar") and "sources" not in name:
            return name, str(asset.get("browser_download_url") or "")
    return None


def _has_youtube_plugin() -> bool:
    try:
        return any(
            name.startswith("youtube-plugin") and name.endswith(".jar")
            for name in os.listdir(PLUGIN_DIR)
        )
    except OSError:
        return False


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


async def start_local():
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
    if not _has_youtube_plugin():
        found = await _youtube_plugin()
        if found:
            print(f"[MUSIC] downloading {found[0]} ...")
            await _download(found[1], os.path.join(PLUGIN_DIR, found[0]))
        else:
            print("[MUSIC] youtube plugin missing: only links the node knows will load")

    password = _password()
    port = _free_port()
    with open(CONFIG_PATH, "w", encoding="utf-8") as handle:
        handle.write(application_yml(password, port))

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
        spec = await start_local()

    uri, password, identifier = spec
    node = Node(uri, password, identifier)
    try:
        await node.connect(bot)
    except MusicError:
        await node.close()
        raise

    state.update(ready=True, uri=uri, identifier=identifier, local=local, node=node)
    print(f"[MUSIC] node {identifier} ready at {uri}")
    return node
