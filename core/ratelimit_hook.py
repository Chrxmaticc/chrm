"""The hook that puts :class:`core.ratelimit.Guard` on the outgoing path.

One patch on ``Messageable.send`` per process covers commands, custom commands,
autorespond, automation flows and the scheduler (``ctx.send``, ``channel.send``
and ``message.reply`` all end there). ``Message.add_reaction`` is patched too,
because ``autoreact`` can make more reactions than messages.

Every bot in this process has its own budget, found by the ``self_id`` on the
object's connection state, so hosting many accounts does not mix them up.
"""
import discord

from core.ratelimit import Guard, Refused

_BOTS = {}
_ORIGINAL_SEND = discord.abc.Messageable.send
_ORIGINAL_REACT = discord.Message.add_reaction
_PATCHED = False


def _bot_for(target):
    state = getattr(target, "_state", None)
    return _BOTS.get(getattr(state, "self_id", None))


def _allowed(bot):
    settings = (bot.config.data or {}).get("settings")
    return bot.action_guard.allow(settings, getattr(bot, "guard_command", ""))


async def _send(self, *args, **kwargs):
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot):
        return Refused()
    return await _ORIGINAL_SEND(self, *args, **kwargs)


async def _react(self, emoji, *args, **kwargs):
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot):
        return Refused()
    return await _ORIGINAL_REACT(self, emoji, *args, **kwargs)


def install(bot):
    """Give this bot its guard and patch the two outgoing paths (once)."""
    global _PATCHED
    bot.action_guard = Guard().configure((bot.config.data or {}).get("settings"))
    bot.guard_command = ""
    _BOTS[bot.user_id] = bot
    if not _PATCHED:
        discord.abc.Messageable.send = _send
        discord.Message.add_reaction = _react
        _PATCHED = True
    _wrap_invoke(bot)
    return bot.action_guard


def _wrap_invoke(bot):
    """Remember which command is running, so the guard's own replies pass."""
    if getattr(bot, "_guard_wrapped", False):
        return
    original = bot.invoke

    async def invoke(ctx):
        command = getattr(ctx, "command", None)
        bot.guard_command = getattr(command, "name", "") or ""
        try:
            return await original(ctx)
        finally:
            bot.guard_command = ""

    bot.invoke = invoke
    bot._guard_wrapped = True
