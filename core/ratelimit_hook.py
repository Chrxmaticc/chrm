"""The hook that puts :class:`core.ratelimit.Guard` on the outgoing path.

One patch on ``Messageable.send`` per process covers commands, custom commands,
autorespond, automation flows and the scheduler (``ctx.send``, ``channel.send``
and ``message.reply`` all end there). ``Message.add_reaction`` is patched too,
because ``autoreact`` can make more reactions than messages.

Every bot in this process has its own budget, found by the ``self_id`` on the
object's connection state, so hosting many accounts does not mix them up.
"""
from collections import deque

import discord

from core.ratelimit import Guard, Refused

_BOTS = {}
_SENT = {}
_ORIGINAL_SEND = discord.abc.Messageable.send
_ORIGINAL_REACT = discord.Message.add_reaction
_PATCHED = False


def _bot_for(target):
    state = getattr(target, "_state", None)
    return _BOTS.get(getattr(state, "self_id", None))


def _allowed(bot):
    settings = (bot.config.data or {}).get("settings")
    return bot.action_guard.allow(settings, getattr(bot, "guard_command", ""))


def _notice(bot):
    """One visible line when a command is stopped, so silence never happens.

    A refused send returns a stand-in, and a command that only sends then looks
    like it did nothing at all. This answers once per command, through the
    unpatched send, so the notice itself can never be blocked.
    """
    command = getattr(bot, "guard_command", "")
    if not command or getattr(bot, "guard_notified", True):
        return ""
    bot.guard_notified = True
    limit = getattr(getattr(bot, "action_guard", None), "limit", 0)
    return (
        f"the guard stopped `{command}`: **{limit}** actions in a minute is the limit "
        f"and this minute is full. `.ratelimit off` unlocks it."
    )


def _remember(bot, message):
    """Keep the ids this client sent, so a menu never reads its own reply."""
    message_id = getattr(message, "id", 0)
    if not message_id:
        return
    ids = _SENT.setdefault(getattr(bot, "user_id", 0), deque(maxlen=300))
    ids.append(message_id)


def was_sent_by_bot(bot, message_id):
    """Whether this message id came from this client, not from a person."""
    return bool(message_id) and message_id in _SENT.get(getattr(bot, "user_id", 0), ())


async def _send(self, *args, **kwargs):
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot):
        note = _notice(bot)
        if note:
            _remember(bot, await _ORIGINAL_SEND(self, note))
        return Refused()
    sent = await _ORIGINAL_SEND(self, *args, **kwargs)
    _remember(bot, sent)
    return sent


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
    bot.guard_notified = True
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
        bot.guard_notified = False
        try:
            return await original(ctx)
        finally:
            bot.guard_command = ""

    bot.invoke = invoke
    bot._guard_wrapped = True
