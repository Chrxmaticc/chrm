"""The hook that puts :class:`core.ratelimit.Guard` on the outgoing path.

One patch on ``Messageable.send`` per process covers commands, custom commands,
autorespond, automation flows and the scheduler (``ctx.send``, ``channel.send``
and ``message.reply`` all end there). ``Message.add_reaction`` and
``Message.edit`` are patched too, because ``autorespond`` can make more
reactions than messages, and ``.clone`` and ``.transcript`` edit a lot.

Two more paths make requests: ``HTTPClient.delete_message``, which is where
``.purge`` spends its budget (it deletes one by one), and ``GroupChannel.edit``,
which ``.gcname`` and ``.spamname`` use to rename a group.

Presence changes are a gateway request with a limit of their own: Discord takes
about five a minute per session. ``change_presence`` is wrapped per bot so badge
rotation, status rotators and live lyrics are spaced out instead of hammering
the gateway (a custom status also sends a settings edit, so those were double).

A refused action is logged with the command that caused it, so the spammy one
is easy to find in the console and in ``.ratelimit``.

Every bot in this process has its own budget, found by the ``self_id`` on the
object's connection state, so hosting many accounts does not mix them up.
"""
import asyncio
import time
from collections import deque

import discord
from discord.http import HTTPClient

from core.ratelimit import Guard, Refused

#: seconds between two presence updates for one account (5 a minute max)
PRESENCE_INTERVAL = 12.0

_BOTS = {}
_BY_TOKEN = {}
_SENT = {}
_ORIGINAL_SEND = discord.abc.Messageable.send
_ORIGINAL_REACT = discord.Message.add_reaction
_ORIGINAL_EDIT = discord.Message.edit
_ORIGINAL_DELETE = HTTPClient.delete_message
_ORIGINAL_GC_EDIT = discord.GroupChannel.edit
_PATCHED = False


def _bot_for(target):
    state = getattr(target, "_state", None)
    return _BOTS.get(getattr(state, "self_id", None))


def bot_for_http(http):
    """The guard for a bare HTTPClient, which has a token and no state."""
    return _BY_TOKEN.get(getattr(http, "token", None))


def _allowed(bot, action="send"):
    settings = (bot.config.data or {}).get("settings")
    return bot.action_guard.allow(settings, getattr(bot, "guard_command", ""), action)


def _notice(bot, action="send"):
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
        f"the guard stopped `{command}` ({action}): **{limit}** actions in a minute is "
        "the limit and this minute is full. `.ratelimit` shows the worst ones."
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
    if bot is not None and not _allowed(bot, "send"):
        note = _notice(bot, "send")
        if note:
            _remember(bot, await _ORIGINAL_SEND(self, note))
        return Refused()
    sent = await _ORIGINAL_SEND(self, *args, **kwargs)
    _remember(bot, sent)
    return sent


async def _react(self, emoji, *args, **kwargs):
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot, "reaction"):
        return Refused()
    return await _ORIGINAL_REACT(self, emoji, *args, **kwargs)


async def _edit(self, *args, **kwargs):
    """A message edit is a request too; one command can make hundreds."""
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot, "edit"):
        note = _notice(bot, "edit")
        channel = getattr(self, "channel", None)
        if note and channel is not None:
            _remember(bot, await _ORIGINAL_SEND(channel, note))
        return Refused()
    return await _ORIGINAL_EDIT(self, *args, **kwargs)


async def _delete(self, channel_id, message_id, **kwargs):
    """A delete is a request too; ``.purge`` makes up to 100 of them."""
    bot = bot_for_http(self)
    if bot is not None and not _allowed(bot, "delete"):
        return None
    return await _ORIGINAL_DELETE(self, channel_id, message_id, **kwargs)


async def _gc_edit(self, *args, **kwargs):
    """A group rename is a request too; ``.spamname`` makes 15 of them."""
    bot = _bot_for(self)
    if bot is not None and not _allowed(bot, "rename"):
        note = _notice(bot, "rename")
        if note:
            _remember(bot, await _ORIGINAL_SEND(self, note))
        return self
    return await _ORIGINAL_GC_EDIT(self, *args, **kwargs)


def _wrap_presence(bot):
    """Space out presence changes so one account stays under Discord's limit."""
    original = getattr(bot, "change_presence", None)
    if not callable(original) or getattr(bot, "_presence_wrapped", False):
        return
    lock = asyncio.Lock()
    last = [0.0]

    async def change_presence(*args, **kwargs):
        async with lock:
            wait = PRESENCE_INTERVAL - (time.monotonic() - last[0])
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                return await original(*args, **kwargs)
            finally:
                last[0] = time.monotonic()

    bot.change_presence = change_presence
    bot._presence_wrapped = True


async def delete_now(message):
    """Delete one of our own messages with the guard out of the way.

    Only for cleanup after a refusal, so a "loading" line is never left behind.
    """
    return await _ORIGINAL_DELETE(message._state.http, message.channel.id, message.id)


def install(bot):
    """Give this bot its guard and patch the outgoing paths (once)."""
    global _PATCHED
    bot.action_guard = Guard().configure((bot.config.data or {}).get("settings"))
    bot.guard_command = ""
    bot.guard_notified = True
    _BOTS[bot.user_id] = bot
    token = getattr(getattr(bot, "http", None), "token", None)
    if token:
        _BY_TOKEN[token] = bot
    _wrap_presence(bot)
    if not _PATCHED:
        discord.abc.Messageable.send = _send
        discord.Message.add_reaction = _react
        discord.Message.edit = _edit
        HTTPClient.delete_message = _delete
        discord.GroupChannel.edit = _gc_edit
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
