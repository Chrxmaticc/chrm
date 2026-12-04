"""Automation: one rules engine for the whole account, not for a server.

A flow is **trigger -> conditions -> actions**, and it lives in
``features.automation`` next to reminders and schedules, so a redeploy keeps it
and nothing has to be rebuilt by hand::

    .auto create greet
    .auto trigger greet message hello
    .auto action add greet react 👋
    .auto action add greet reply hi {user.name}
    .auto enable greet

    .auto react gm 🌅                 one-liner: react to every "gm"
    .auto respond laptop not now      one-liner: auto-reply

Triggers come from the gateway events a user account already receives --
messages, reactions, joins and leaves, voice, role changes -- plus a scheduler
for ``every`` / ``daily`` / ``weekly``. A self-bot gets no interactions, so
there is no button trigger here and nothing is registered as a slash command.

Actions run in order, capped at twelve per flow and thirty seconds of waiting,
and a chain may only go two flows deep. Anything that sends goes through
``bot.human_delay()`` when the engine has one, so automation does not look like
a machine gun. Failures are printed with one line and the flow is switched off
after five of them, so a stale role id cannot spam the console forever.

Scope note: this is the self-bot's own account. Role changes, nickname edits and
moderation need permissions a user token usually does not have, so those actions
fail quietly in the log instead of taking the flow down. React, reply, send, dm,
embed, webhook, delete, pin and threads are the ones that work everywhere.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import shlex
import time
from collections import deque
from datetime import datetime
from types import SimpleNamespace

import discord
from discord.ext import commands, tasks

from core import api

#: how many flows one account may hold, and how deep a single flow may go
MAX_FLOWS = 40
MAX_ACTIONS = 12
MAX_CONDITIONS = 8
MAX_CHAIN = 2
#: seconds a single flow may spend in ``wait`` actions before it stops
MAX_WAIT = 30
#: fires per flow per minute, so a busy channel cannot melt the account
FIRE_BUDGET = 30
#: how often due schedules are checked
CHECK_SECONDS = 20
#: fires kept for ``.auto recent`` (memory only; never written to the blob)
RECENT_SIZE = 20

UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
DURATION = re.compile(r"(\d+)\s*([smhdw])", re.IGNORECASE)
CLOCK = re.compile(r"^(\d{1,2})(?::(\d{1,2}))?$")
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,23}$")
SNOWFLAKE = re.compile(r"\d{5,25}")

TRIGGER_TYPES = (
    "message", "join", "leave", "voice", "voiceleave", "react", "unreact",
    "roleadd", "roleremove", "every", "daily", "weekly",
)
SCHEDULED_TYPES = ("every", "daily", "weekly")
MATCH_MODES = ("contains", "exact", "starts", "ends", "regex", "word")
ROLE_KINDS = ("add", "remove", "toggle")

DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAYS = {name: index for index, name in enumerate(DAY_NAMES)}
DAYS.update({"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
             "friday": 4, "saturday": 5, "sunday": 6})

#: starter flows for ``.auto from-template``; created disabled on purpose
TEMPLATES = {
    "greet": {
        "trigger": {"type": "message", "keyword": "hello", "mode": "contains"},
        "actions": [{"type": "reply", "text": "hi {user.name}"}],
    },
    "autoreact": {
        "trigger": {"type": "message", "keyword": "", "mode": "contains"},
        "actions": [{"type": "react", "emojis": ["🔥"]}],
        "needs": "set a keyword: `.auto trigger <flow> message <word>`",
    },
    "timer": {
        "trigger": {"type": "every", "minutes": 60},
        "actions": [{"type": "log", "channel": None, "text": "still here · {now}"}],
        "needs": "run it in the channel it should post in: `.auto run <flow>`",
    },
    "welcome": {
        "trigger": {"type": "join"},
        "actions": [{"type": "dm", "text": "welcome to {server}, {user.name}!"}],
    },
}


# ==========================================
# 1. PARSING HELPERS
# ==========================================
def parse_duration(text: str):
    """``30m`` / ``1h30m`` / ``2`` -> seconds. ``None`` when nothing parses."""
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text) * 60  # a bare number is minutes
    total, used = 0, 0
    for amount, unit in DURATION.findall(text):
        total += int(amount) * UNITS[unit.lower()]
        used += 1
    return total if used else None


def pretty_duration(seconds: int) -> str:
    seconds = max(1, int(seconds))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m{seconds % 60}s"


def parse_clock(text: str):
    """``9`` / ``09:30`` -> ``(hour, minute)``, or ``None``."""
    match = CLOCK.match((text or "").strip())
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour, minute
    return None


def parse_day(text: str):
    """``mon`` / ``monday`` / ``0`` -> weekday index (0 = Monday), or ``None``."""
    token = (text or "").strip().lower()
    if token.isdigit() and 0 <= int(token) <= 6:
        return int(token)
    return DAYS.get(token)


def slugify(text: str, prefix: str) -> str:
    """``("gm!", "react")`` -> ``react-gm`` -- a flow name from a keyword."""
    stem = re.sub(r"[^a-z0-9]", "", str(text or "").lower())[:18]
    return f"{prefix}-{stem}" if stem else prefix


def parse_id(text: str):
    """Pull the first snowflake out of a mention, an id or a bare number."""
    match = SNOWFLAKE.search(str(text or ""))
    return int(match.group(0)) if match else None


def parse_number(text: str):
    """``>=30`` / ``<5`` / ``30`` -> ``(op, number)``; op is ``>=`` or ``<``."""
    token = (text or "").strip()
    op = ">="
    if token.startswith((">=", "=>")):
        token = token[2:]
    elif token.startswith("<"):
        op, token = "<", token[1:]
    elif token.startswith(">"):
        op, token = ">=", token[1:]
    token = token.strip()
    if not token.lstrip("-").isdigit():
        return None
    return op, int(token)


def parse_condition(tokens):
    """Build one condition dict. Raises ``ValueError`` with a usage line."""
    tokens = [str(token) for token in tokens if str(token).strip()]
    if not tokens:
        raise ValueError(
            "usage: `.auto condition add <flow> <type> [value]` -- "
            "channel, category, role, anyrole, contains, length, user, bot, "
            "attachment, age, members, time, day"
        )
    op = "is"
    if tokens[0].lower() in ("not", "isnot", "is-not", "!"):
        op = "is not"
        tokens.pop(0)
    if not tokens:
        raise ValueError("what should it not be? e.g. `.auto condition add greet not bot`")
    kind = tokens[0].lower()
    value = " ".join(tokens[1:]).strip()

    if kind in ("channel", "category", "role", "user"):
        target = parse_id(value)
        if target is None:
            raise ValueError(f"`{kind}` needs an id, a mention or `#channel`")
        return {"type": kind, "op": op, "value": target}
    if kind in ("anyrole", "roles"):
        ids = [parse_id(part) for part in re.split(r"[,\s]+", value) if parse_id(part)]
        if not ids:
            raise ValueError("`anyrole` needs at least one role id")
        return {"type": "anyrole", "op": op, "value": ids[:10]}
    if kind in ("contains", "content"):
        if not value:
            raise ValueError("`contains` needs the text to look for")
        return {"type": "contains", "op": op, "value": value[:200]}
    if kind in ("length", "age", "members"):
        parsed = parse_number(value)
        if parsed is None:
            raise ValueError(f"`{kind}` needs a number, e.g. `{kind} >=30`")
        number_op, number = parsed
        return {"type": kind, "op": op, "value": number, "compare": number_op}
    if kind in ("bot", "isbot"):
        flag = value.lower() not in ("false", "no", "0")
        return {"type": "bot", "op": op, "value": flag}
    if kind in ("attachment", "attachments"):
        flag = value.lower() not in ("false", "no", "0")
        return {"type": "attachment", "op": op, "value": flag}
    if kind in ("time", "hour"):
        parts = re.split(r"\s*-\s*|\s+to\s+", value)
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            raise ValueError("`time` needs an hour range, e.g. `time 9-17`")
        start, end = int(parts[0]), int(parts[1])
        if not (0 <= start <= 23 and 0 <= end <= 24 and start < end):
            raise ValueError("`time` wants `9-17`, with 0-23 and start before end")
        return {"type": "time", "op": op, "value": [start, end]}
    if kind in ("day", "weekday"):
        days = []
        for part in re.split(r"[,\s]+", value):
            parsed = parse_day(part)
            if parsed is not None:
                days.append(parsed)
        if not days:
            raise ValueError("`day` needs weekdays, e.g. `day mon,tue` or `day 0,1`")
        return {"type": "day", "op": op, "value": sorted(set(days))[:7]}
    raise ValueError(f"unknown condition `{kind}`")


def describe_condition(condition) -> str:
    kind = condition.get("type")
    negative = condition.get("op") == "is not"
    value = condition.get("value")
    if kind in ("channel", "category", "role", "user"):
        shown = f"<#{value}>" if kind in ("channel", "category") else f"`{value}`"
    elif kind == "anyrole":
        shown = ", ".join(f"<@&{item}>" for item in value or [])
    elif kind in ("length", "age", "members"):
        shown = f"{condition.get('compare', '>=')}{value}"
    elif kind == "time":
        shown = f"{value[0]:02d}-{value[1]:02d}"
    elif kind == "day":
        shown = ",".join(DAY_NAMES[day] for day in value or [])
    elif kind in ("bot", "attachment"):
        shown = "" if value else "no"
    else:
        shown = str(value or "")
    return f"{'not ' if negative else ''}{kind} {shown}".strip()


def describe_trigger(trigger) -> str:
    trigger = trigger or {}
    kind = trigger.get("type") or "none"
    if kind == "message":
        keyword = trigger.get("keyword") or "?"
        return f'message "{keyword}" ({trigger.get("mode", "contains")})'
    if kind in ("react", "unreact"):
        return f"{kind} {trigger.get('emoji') or 'any emoji'}"
    if kind in ("roleadd", "roleremove"):
        return f"{kind} {trigger.get('role') or 'any role'}"
    if kind == "every":
        return f"every {pretty_duration(int(trigger.get('minutes') or 1) * 60)}"
    if kind == "daily":
        return f"daily {int(trigger.get('hour') or 0):02d}:{int(trigger.get('minute') or 0):02d}"
    if kind == "weekly":
        day = DAY_NAMES[int(trigger.get("day") or 0) % 7]
        return f"weekly {day} {int(trigger.get('hour') or 0):02d}:{int(trigger.get('minute') or 0):02d}"
    return kind


def describe_action(action) -> str:
    kind = action.get("type")
    text = str(action.get("text") or "").replace("\n", " ")[:32]
    if kind == "reply":
        return f'reply "{text}"'
    if kind in ("send", "log"):
        return f'{kind} "{text}"'
    if kind == "react":
        return "react " + " ".join(action.get("emojis") or [])
    if kind == "role":
        return f"{action.get('op', 'add')} role `{action.get('role')}`"
    if kind == "dm":
        return f'dm "{text}"'
    if kind == "embed":
        return f'embed "{text}"'
    if kind == "nick":
        return f'nick "{text}"'
    if kind == "thread":
        return f'thread "{text}"'
    if kind == "webhook":
        return "webhook post"
    if kind == "run":
        return f"run `{action.get('name')}`"
    if kind == "wait":
        return f"wait {action.get('seconds', 1)}s"
    return str(kind)


# ==========================================
# 2. ENGINE (pure pieces, so they are testable)
# ==========================================
def resolve_vars(text: str, ctx) -> str:
    """Fill ``{user}``, ``{server.count}``, ``{random.1-6}`` and friends."""
    if not text:
        return ""
    user = getattr(ctx, "user", None)
    guild = getattr(ctx, "guild", None)
    channel = getattr(ctx, "channel", None)
    message = getattr(ctx, "message", None)
    reaction = getattr(ctx, "reaction", None)
    role = getattr(ctx, "role", None)

    def replace(match):
        key = match.group(1).strip().lower()
        if key == "user":
            return f"<@{getattr(user, 'id', '')}>" if getattr(user, "id", None) else ""
        if key in ("user.name", "username"):
            return str(getattr(user, "name", "") or getattr(user, "display_name", ""))
        if key in ("user.display", "user.displayname", "nick"):
            return str(getattr(user, "display_name", "") or getattr(user, "name", ""))
        if key == "user.id":
            return str(getattr(user, "id", "") or "")
        if key == "user.tag":
            return str(getattr(user, "tag", "") or "")
        if key == "server":
            return str(getattr(guild, "name", "") or "")
        if key == "server.count":
            return str(getattr(guild, "member_count", "") or "")
        if key == "channel":
            return f"<#{getattr(channel, 'id', '')}>" if getattr(channel, "id", None) else ""
        if key == "channel.name":
            return str(getattr(channel, "name", "") or "")
        if key == "message":
            return str(getattr(message, "content", "") or "")[:500]
        if key == "now":
            return datetime.now().strftime("%Y-%m-%d %H:%M")
        if key == "emoji":
            return str(getattr(reaction, "emoji", "") or "")
        if key == "role":
            return f"<@&{getattr(role, 'id', '')}>" if getattr(role, "id", None) else ""
        match_random = re.match(r"^random\.(\d+)-(\d+)$", key)
        if match_random:
            low, high = int(match_random.group(1)), int(match_random.group(2))
            if low > high:
                low, high = high, low
            return str(random.randint(low, high))
        return match.group(0)

    return re.sub(r"\{([^{}]+)\}", replace, str(text))


def _emoji_text(value) -> str:
    return str(value or "").strip()


def trigger_matches(trigger, ctx) -> bool:
    """Does this event satisfy the flow's trigger?"""
    trigger = trigger or {}
    kind = (trigger.get("type") or "").lower()
    event = getattr(ctx, "event", None)
    if not kind:
        return False

    if kind == "message":
        message = getattr(ctx, "message", None)
        keyword = str(trigger.get("keyword") or "")
        if message is None or not keyword:
            return False
        content = str(getattr(message, "content", "") or "")
        mode = str(trigger.get("mode") or "contains").lower()
        if mode == "exact":
            return content.strip().lower() == keyword.strip().lower()
        if mode == "starts":
            return content.lower().startswith(keyword.lower())
        if mode == "ends":
            return content.lower().endswith(keyword.lower())
        if mode == "word":
            pattern = rf"(?<!\w){re.escape(keyword.strip())}(?!\w)"
            return re.search(pattern, content, re.IGNORECASE) is not None
        if mode == "regex":
            try:
                return re.search(keyword, content, re.IGNORECASE) is not None
            except re.error:
                return False
        return keyword.lower() in content.lower()

    if kind in ("react", "unreact"):
        if event != kind:
            return False
        wanted = _emoji_text(trigger.get("emoji"))
        if not wanted:
            return True
        return wanted == _emoji_text(getattr(getattr(ctx, "reaction", None), "emoji", None))

    if kind in ("roleadd", "roleremove"):
        if event != kind:
            return False
        wanted = trigger.get("role")
        if not wanted:
            return True
        return int(wanted) == int(getattr(getattr(ctx, "role", None), "id", 0) or 0)

    return event == kind


def condition_holds(condition, ctx) -> bool:
    """One condition against one event."""
    kind = (condition.get("type") or "").lower()
    negative = condition.get("op") == "is not"
    value = condition.get("value")
    channel = getattr(ctx, "channel", None)
    member = getattr(ctx, "member", None)
    message = getattr(ctx, "message", None)
    user = getattr(ctx, "user", None)
    guild = getattr(ctx, "guild", None)

    def role_ids():
        roles = getattr(member, "roles", None) or []
        return {int(getattr(role, "id", role) or 0) for role in roles}

    if kind == "channel":
        result = int(getattr(channel, "id", 0) or 0) == int(value or 0)
    elif kind == "category":
        result = int(getattr(channel, "category_id", 0) or 0) == int(value or 0)
    elif kind == "role":
        result = int(value or 0) in role_ids()
    elif kind == "anyrole":
        result = bool(role_ids() & {int(item) for item in value or []})
    elif kind == "contains":
        result = str(value or "").lower() in str(getattr(message, "content", "") or "").lower()
    elif kind == "length":
        length = len(str(getattr(message, "content", "") or ""))
        result = length >= int(value or 0) if condition.get("compare", ">=") == ">=" else length < int(value or 0)
    elif kind == "user":
        result = int(getattr(user, "id", 0) or 0) == int(value or 0)
    elif kind == "bot":
        result = bool(getattr(user, "bot", False)) is bool(value)
    elif kind == "attachment":
        result = bool(getattr(message, "attachments", None)) is bool(value)
    elif kind == "age":
        created = getattr(user, "created_at", None)
        days = int((time.time() - created.timestamp()) / 86400) if created else 0
        result = days >= int(value or 0) if condition.get("compare", ">=") == ">=" else days < int(value or 0)
    elif kind == "members":
        count = int(getattr(guild, "member_count", 0) or 0)
        result = count >= int(value or 0) if condition.get("compare", ">=") == ">=" else count < int(value or 0)
    elif kind == "time":
        start, end = (value or [0, 24])[:2]
        hour = datetime.now().hour
        result = int(start) <= hour < int(end)
    elif kind == "day":
        result = datetime.now().weekday() in {int(day) for day in value or []}
    else:
        return True
    return not result if negative else result


def conditions_pass(flow, ctx) -> bool:
    conditions = flow.get("conditions") or []
    if not conditions:
        return True
    results = [condition_holds(condition, ctx) for condition in conditions]
    return any(results) if flow.get("mode") == "any" else all(results)


def schedule_due(trigger, last_run, now) -> bool:
    """Should a scheduled flow fire at ``now``?"""
    trigger = trigger or {}
    kind = trigger.get("type")
    if kind == "every":
        minutes = max(1, int(trigger.get("minutes") or 5))
        return now.timestamp() - float(last_run or 0) >= minutes * 60
    if kind not in ("daily", "weekly"):
        return False
    if kind == "weekly" and now.weekday() != int(trigger.get("day") or 0) % 7:
        return False
    target = int(trigger.get("hour") or 0) * 60 + int(trigger.get("minute") or 0)
    current = now.hour * 60 + now.minute
    if not target <= current < target + 5:
        return False
    if last_run:
        try:
            if datetime.fromtimestamp(float(last_run)).date() == now.date():
                return False
        except (ValueError, OSError):
            pass
    return True


# ==========================================
# 3. THE COG MIXIN
# ==========================================
class AutomationMixin:
    """Commands for this sub-cog; assembled into the package cog."""

    # ------------------------------------------------------------ state
    def setup_automation(self):
        """Called from the package ``__init__`` before the loop starts."""
        self._auto_cooldowns = {}
        self._auto_last = {}
        self._auto_budget = {}
        self._auto_recent = deque(maxlen=RECENT_SIZE)

    def cog_unload_automation(self):
        self.check_automation.cancel()

    # ------------------------------------------------------------ storage
    def _flows(self) -> list:
        features = self.bot.config.data.setdefault("features", {})
        flows = features.get("automation")
        if not isinstance(flows, list):
            flows = []
            features["automation"] = flows
        return flows

    def _flow(self, name: str):
        token = str(name or "").strip().lower().lstrip("#")
        for flow in self._flows():
            if str(flow.get("name", "")).lower() == token:
                return flow
        if token.isdigit():
            for flow in self._flows():
                if int(flow.get("id") or 0) == int(token):
                    return flow
        return None

    def _next_flow_id(self) -> int:
        return max([int(flow.get("id") or 0) for flow in self._flows()] or [0]) + 1

    async def _save_flows(self, tag: str = "AUTO"):
        await api.save_feature(self.bot, "automation", self._flows(), tag=tag)

    # ------------------------------------------------------------ engine
    async def on_message_automation(self, message):
        author = getattr(message, "author", None)
        self_id = getattr(self.bot, "user_id", None) or getattr(getattr(self.bot, "user", None), "id", None)
        if getattr(author, "id", None) == self_id:
            return  # never react to our own output, or every reply becomes a loop
        ctx = SimpleNamespace(
            message=message, user=author, member=author,
            channel=getattr(message, "channel", None),
            guild=getattr(message, "guild", None),
            client=self.bot, reaction=None, role=None, event="message",
        )
        await self._dispatch("message", ctx)

    @commands.Cog.listener()
    async def on_reaction_add(self, reaction, user):
        await self._reaction_event("react", reaction, user)

    @commands.Cog.listener()
    async def on_reaction_remove(self, reaction, user):
        await self._reaction_event("unreact", reaction, user)

    async def _reaction_event(self, event, reaction, user):
        self_id = getattr(self.bot, "user_id", None) or getattr(getattr(self.bot, "user", None), "id", None)
        if getattr(user, "id", None) == self_id:
            return
        message = getattr(reaction, "message", None)
        ctx = SimpleNamespace(
            message=message, user=user, member=user,
            channel=getattr(message, "channel", None),
            guild=getattr(message, "guild", None),
            client=self.bot, reaction=reaction, role=None, event=event,
        )
        await self._dispatch(event, ctx)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        ctx = SimpleNamespace(
            message=None, user=getattr(member, "user", member), member=member,
            channel=None, guild=getattr(member, "guild", None),
            client=self.bot, reaction=None, role=None, event="join",
        )
        await self._dispatch("join", ctx)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        ctx = SimpleNamespace(
            message=None, user=getattr(member, "user", member), member=member,
            channel=None, guild=getattr(member, "guild", None),
            client=self.bot, reaction=None, role=None, event="leave",
        )
        await self._dispatch("leave", ctx)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        try:
            old = {int(getattr(role, "id", 0)) for role in before.roles}
            new = {int(getattr(role, "id", 0)) for role in after.roles}
        except Exception:  # noqa: BLE001 - partial member objects on a user account
            return
        for event, changed in (("roleadd", new - old), ("roleremove", old - new)):
            for role_id in changed:
                ctx = SimpleNamespace(
                    message=None, user=getattr(after, "user", after), member=after,
                    channel=None, guild=getattr(after, "guild", None),
                    client=self.bot, reaction=None,
                    role=SimpleNamespace(id=role_id), event=event,
                )
                await self._dispatch(event, ctx)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        was = getattr(before, "channel", None)
        now = getattr(after, "channel", None)
        if was is None and now is not None:
            event, channel = "voice", now
        elif was is not None and now is None:
            event, channel = "voiceleave", was
        else:
            return
        ctx = SimpleNamespace(
            message=None, user=getattr(member, "user", member), member=member,
            channel=channel, guild=getattr(member, "guild", None),
            client=self.bot, reaction=None, role=None, event=event,
        )
        await self._dispatch(event, ctx)

    async def _dispatch(self, event: str, ctx):
        """Run every enabled flow whose trigger matches this event."""
        flows = [flow for flow in self._flows() if flow.get("enabled")]
        if not flows:
            return
        for flow in sorted(flows, key=lambda item: int(item.get("id") or 0)):
            if (flow.get("trigger") or {}).get("type") != event:
                continue
            try:
                if not trigger_matches(flow.get("trigger"), ctx):
                    continue
                if not conditions_pass(flow, ctx):
                    continue
                if self._cooling(flow, ctx):
                    continue
                await self._fire(flow, ctx, 0)
                flow["errors"] = 0
            except Exception as exc:  # noqa: BLE001 - one bad flow must not stop the rest
                flow["errors"] = int(flow.get("errors") or 0) + 1
                print(f"[AUTO] {flow.get('name')} failed: {type(exc).__name__}: {exc}")
                if flow["errors"] >= 5:
                    flow["enabled"] = False
                    print(f"[AUTO] {flow.get('name')} disabled after 5 errors")
                    await self._save_flows()

    def _cooling(self, flow, ctx) -> bool:
        """Per-flow, per-user cooldown. Records the fire when it lets one through."""
        seconds = int(flow.get("cooldown") or 0)
        if seconds <= 0:
            return False
        key = (int(flow.get("id") or 0), int(getattr(getattr(ctx, "user", None), "id", 0) or 0))
        last = self._auto_cooldowns.get(key, 0.0)
        if time.time() - last < seconds:
            return True
        self._auto_cooldowns[key] = time.time()
        return False

    def _budget_ok(self, flow) -> bool:
        now = time.time()
        bucket = self._auto_budget.setdefault(int(flow.get("id") or 0), [0, now])
        if now > bucket[1] + 60:
            bucket[:] = [0, now]
        if bucket[0] >= FIRE_BUDGET:
            return False
        bucket[0] += 1
        return True

    async def _fire(self, flow, ctx, depth: int = 0) -> int:
        """Run the flow's actions. Returns how many were attempted."""
        if depth > MAX_CHAIN:
            return 0
        if not self._budget_ok(flow):
            return 0
        actions = list(flow.get("actions") or [])[:MAX_ACTIONS]
        started = time.time()
        attempted = 0
        for action in actions:
            if time.time() - started > MAX_WAIT:
                print(f"[AUTO] {flow.get('name')}: wait budget spent, stopping")
                break
            attempted += 1
            try:
                await self._run_action(flow, action, ctx, depth)
            except Exception as exc:  # noqa: BLE001 - one action is not the whole flow
                print(
                    f"[AUTO] {flow.get('name')}: {action.get('type')} failed: "
                    f"{type(exc).__name__}: {exc}"
                )
        self._auto_last[int(flow.get("id") or 0)] = time.time()
        self._auto_recent.append(
            {
                "name": flow.get("name"),
                "at": time.time(),
                "user": str(getattr(getattr(ctx, "user", None), "id", "") or "system"),
                "actions": attempted,
            }
        )
        return attempted

    def _target_channel(self, flow, action, ctx):
        channel_id = action.get("channel")
        if channel_id:
            return self.bot.get_channel(channel_id)
        channel = getattr(ctx, "channel", None)
        if channel is not None and hasattr(channel, "send"):
            return channel
        if flow.get("channel"):
            return self.bot.get_channel(flow.get("channel"))
        return None

    async def _say(self, channel, text: str, **kwargs):
        if channel is None:
            return False
        delay = getattr(self.bot, "human_delay", None)
        if callable(delay):
            try:
                await delay()
            except Exception:  # noqa: BLE001 - a delay must not block the action
                pass
        await channel.send(str(text)[:2000], **kwargs)
        return True

    async def _run_action(self, flow, action, ctx, depth: int):
        kind = (action.get("type") or "").lower()
        message = getattr(ctx, "message", None)
        text = resolve_vars(action.get("text") or "", ctx)

        if kind == "reply":
            if message is not None and hasattr(message, "reply"):
                delay = getattr(self.bot, "human_delay", None)
                if callable(delay):
                    try:
                        await delay()
                    except Exception:  # noqa: BLE001
                        pass
                await message.reply(text[:2000], mention_author=False)
            else:
                await self._say(self._target_channel(flow, action, ctx), text)
            return
        if kind in ("send", "log"):
            await self._say(self._target_channel(flow, action, ctx), text)
            return
        if kind == "react":
            if message is None or not hasattr(message, "add_reaction"):
                return
            for emoji in action.get("emojis") or []:
                try:
                    await message.add_reaction(emoji)
                except Exception as exc:  # noqa: BLE001 - one bad emoji is not fatal
                    print(f"[AUTO] could not react with {emoji}: {type(exc).__name__}: {exc}")
            return
        if kind == "dm":
            user = getattr(ctx, "user", None)
            if user is None or not hasattr(user, "send") or not getattr(user, "id", None):
                return
            await user.send(text[:2000])
            return
        if kind == "role":
            member = getattr(ctx, "member", None)
            role_id = action.get("role")
            if member is None or not role_id:
                return
            role = getattr(getattr(ctx, "guild", None), "get_role", lambda _id: None)(role_id)
            role = role or discord.Object(id=int(role_id))
            holding = int(role_id) in {
                int(getattr(item, "id", item) or 0) for item in (getattr(member, "roles", None) or [])
            }
            op = action.get("op", "add")
            if op == "toggle":
                op = "remove" if holding else "add"
            if op == "add" and not holding:
                await member.add_roles(role)
            elif op == "remove" and holding:
                await member.remove_roles(role)
            return
        if kind == "delete":
            if message is not None:
                await message.delete()
            return
        if kind in ("pin", "unpin"):
            if message is not None:
                await getattr(message, kind)()
            return
        if kind == "nick":
            me = getattr(getattr(ctx, "guild", None), "me", None)
            if me is not None:
                await me.edit(nick=text[:32] or None)
            return
        if kind == "thread":
            if message is None or not hasattr(message, "start_thread"):
                return
            await message.start_thread(name=(text or "thread")[:90], auto_archive_duration=1440)
            return
        if kind == "embed":
            channel = self._target_channel(flow, action, ctx)
            if channel is None:
                return
            title, _, body = text.partition("\n")
            embed = discord.Embed(
                title=title[:256] or None,
                description=body[:4000] or None,
                colour=discord.Colour(action.get("colour") or 0x1F1F23),
            )
            await self._say(channel, "", embed=embed)
            return
        if kind == "webhook":
            url = str(action.get("url") or "")
            if not url.startswith(("http://", "https://")):
                return
            async with api.session().post(url, json={"content": text[:1900]}) as response:
                await response.read()
            return
        if kind == "run":
            if depth >= MAX_CHAIN:
                return
            target = self._flow(action.get("name") or "")
            if target is not None and target.get("enabled"):
                await self._fire(target, ctx, depth + 1)
            return
        if kind == "wait":
            await asyncio.sleep(max(1, min(30, int(action.get("seconds") or 1))))

    @tasks.loop(seconds=CHECK_SECONDS)
    async def check_automation(self):
        """Fire every scheduled flow that is due. Nothing else sends on a timer."""
        ready = getattr(self.bot, "is_ready", None)
        try:
            if callable(ready) and not ready():
                return
        except Exception:  # noqa: BLE001 - a half-closed client is not a reason to stop
            return

        scheduled = [
            flow for flow in self._flows()
            if flow.get("enabled") and (flow.get("trigger") or {}).get("type") in SCHEDULED_TYPES
        ]
        if not scheduled:
            return
        now = datetime.now()
        changed = False
        for flow in scheduled:
            if not schedule_due(flow.get("trigger"), self._auto_last.get(int(flow.get("id") or 0)), now):
                continue
            ctx = SimpleNamespace(
                message=None, user=SimpleNamespace(id="system", name="system", bot=True),
                member=None, channel=None,
                guild=self.bot.get_guild(flow.get("guild")) if hasattr(self.bot, "get_guild") else None,
                client=self.bot, reaction=None, role=None, event="scheduled",
            )
            try:
                await self._fire(flow, ctx, 0)
            except Exception as exc:  # noqa: BLE001
                print(f"[AUTO] scheduled {flow.get('name')} failed: {type(exc).__name__}: {exc}")
            changed = True
        if changed:
            await self._save_flows()

    @check_automation.before_loop
    async def before_automation(self):
        wait = getattr(self.bot, "wait_until_ready", None)
        if callable(wait):
            await wait()
