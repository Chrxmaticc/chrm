"""Music: real audio in a voice channel, through Lavalink.

A self-bot cannot decode audio itself (Discord mutes an account that joins a
channel and never sends a voice payload), so the heavy part stays on a Lavalink
node: this bot only forwards the voice state and the track commands. Think of it
as the account pointing at a player, not being the player.

Sub-cogs (``extended/``):

    music   ``.play`` / ``.skip`` / ``.queue`` / ``.np`` / ``.volume`` ... the commands
    node    where the audio comes from: your node, or one started from here

SoundCloud is the default source: it needs no key. Deezer works too, if the node
has an ``arl`` cookie. There is no youtube path: ``node`` writes an
``application.yml`` with ``youtube: false`` and the plugin list has no youtube
entry, so the bot cannot fall back to it by accident.

Loosely based on antixcodes/Music-Selfbot (play/queue/skip/stop/volume/loop/dc),
but rebuilt on a small client of our own and cut free of the node it hardcoded --
that repo pointed every install at somebody else's Lavalink, with the password in
the file. Here the node comes from your environment or the dashboard, and
nothing is borrowed. ``wavelink`` is deliberately not a dependency: it pulls
``discord.py``, which overwrites ``discord.py-self`` on install.
"""
from discord.ext import commands

from core import context as help_context
from plugins.music.extended.music import MusicMixin

#: The help surface is a static dict in ``core/context.py``, but the music package
#: owns its own wording. Registering it here keeps ``.help music`` working without
#: core having to know which plugins exist, and a reload of this package is safe
#: because both writes are idempotent.
HELP_LINES = [
    ("play <song or link> / vjoin", "queue a track, or only sit in a voice channel"),
    ("pause / resume", "hold the track, then continue it"),
    ("skip / stop", "next track, or stop and clear the queue"),
    ("queue [page] / np", "what is waiting, and what is playing"),
    ("seek <time>", "jump inside the track, for example `.seek 1:30`"),
    ("remove <n> / clear / shuffle", "take one out, empty the queue, or mix it"),
    ("move <from> <to> / jump <n>", "reorder the queue, or play one of it now"),
    ("grab", "the link for the track that is playing"),
    ("volume [0-150] / loop off|track|queue", "loudness and repeat"),
    ("leave", "drop out of the voice channel"),
    ("services", "which services the node can search, and the one in use"),
    ("music", "which lavalink node is in use, and how to set yours"),
]

HELP_KEYS = {
    name: "music"
    for name in (
        "music", "lavalink", "play", "song", "queue", "np", "nowplaying",
        "seek", "remove", "rm", "clear", "shuffle", "mix", "move", "jump",
        "skipto", "grab",
        "volume", "loop", "skip", "pause", "resume", "services", "sources",
    )
}

help_context.CATEGORIES.setdefault("music", HELP_LINES)
for _key, _category in HELP_KEYS.items():
    help_context.EXTRA_KEYS.setdefault(_key, _category)


class Music(MusicMixin, commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        #: {"ready", "uri", "identifier", "local"} for the node this instance uses
        self.node_state = {}

    def cog_unload(self):
        self.cog_unload_music()


async def setup(bot):
    cog = Music(bot)
    for cmd in list(cog.get_commands()):
        if bot.get_command(cmd.name):
            cog.__cog_commands__ = tuple(c for c in cog.__cog_commands__ if c is not cmd)
            continue
        taken = [a for a in cmd.aliases if bot.get_command(a)]
        if taken:
            cmd.aliases = [a for a in cmd.aliases if a not in taken]
    await bot.add_cog(cog)
    # a plugin that loads and then says nothing looks the same as one that never
    # loaded, so the console gets one line with the node this run will use
    from plugins.music.extended.music import node as nodes
    spec = nodes.from_config(bot)
    where = spec[0] if spec else "no node set, local start is the fallback"
    print(f"[MUSIC] commands loaded · node {where}")

    # a plugin that loads and then says nothing looks the same as one that never
    # loaded, so the console gets one line with the node this run will use
    from plugins.music.extended.music import node as nodes

    spec = nodes.from_config(bot)
    where = spec[0] if spec else "no node set, local start is the fallback"
    print(f"[MUSIC] commands loaded · node {where}")
