"""`.auto trigger` -- what fires a flow, and the parser behind it."""
from __future__ import annotations

import json
import random
import re
import shlex
import time
from types import SimpleNamespace

from discord.ext import commands

from core import api
from plugins.config.extended.automation.plugin import (
    FIRE_BUDGET,
    MATCH_MODES,
    MAX_ACTIONS,
    MAX_CONDITIONS,
    MAX_FLOWS,
    NAME,
    SCHEDULED_TYPES,
    TEMPLATES,
    TRIGGER_TYPES,
    describe_action,
    describe_condition,
    describe_trigger,
    parse_clock,
    parse_condition,
    parse_day,
    parse_duration,
    parse_id,
    slugify,
)


class AutoTriggerMixin:
    async def auto_trigger(self, ctx, name: str = "", kind: str = "", *, spec: str = ""):
        """set what fires a flow.

        usage:
        `.auto trigger greet message hello [contains|exact|starts|ends|regex]`
        `.auto trigger greet join|leave|voice|voiceleave|roleadd|roleremove`
        `.auto trigger greet react 🔥|unreact 🔥`
        `.auto trigger greet every 30m` · `daily 9:30` · `weekly mon 9:30`
        """
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`. `.auto create {name}`")
        token = (kind or "").strip().lower()
        spec = (spec or "").strip()
        try:
            trigger = self._parse_trigger(ctx, token, spec)
        except ValueError as exc:
            return await ctx.warn(str(exc))
        flow["trigger"] = trigger
        if token in SCHEDULED_TYPES:
            flow["channel"] = getattr(getattr(ctx, "channel", None), "id", None) or flow.get("channel")
        await self._save_flows()
        await ctx.approve(f"`{flow.get('name')}` trigger is now **{describe_trigger(trigger)}**.")

    def _parse_trigger(self, ctx, token: str, spec: str):
        guild = getattr(ctx, "guild", None)
        if token == "message":
            tokens = spec.split()
            mode = "contains"
            if tokens and tokens[-1].lower() in MATCH_MODES:
                mode = tokens.pop().lower()
            keyword = " ".join(tokens).strip()
            if not keyword:
                raise ValueError("usage: `.auto trigger <flow> message <word> [contains|exact|starts|ends|regex]`")
            if mode == "regex":
                try:
                    re.compile(keyword)
                except re.error as exc:
                    raise ValueError(f"that regex does not compile: {exc}") from exc
            return {"type": "message", "keyword": keyword[:200], "mode": mode}
        if token in ("join", "leave", "voice", "voiceleave"):
            return {"type": token}
        if token in ("react", "unreact"):
            emoji = spec.split()[0] if spec else ""
            return {"type": token, "emoji": emoji or None}
        if token in ("roleadd", "roleremove"):
            role_id = parse_id(spec)
            if spec and role_id is None:
                raise ValueError(f"`{token}` wants a role id or mention, or nothing for any role")
            return {"type": token, "role": role_id}
        if token == "every":
            seconds = parse_duration(spec or "30m")
            if seconds is None or seconds < 60:
                raise ValueError("usage: `.auto trigger <flow> every 30m` (at least a minute)")
            return {"type": "every", "minutes": max(1, seconds // 60)}
        if token in ("daily", "weekly"):
            if token == "daily":
                clock = parse_clock(spec)
                day = None
            else:
                parts = spec.split()
                if len(parts) != 2:
                    raise ValueError("usage: `.auto trigger <flow> weekly mon 9:30`")
                day = parse_day(parts[0])
                clock = parse_clock(parts[1])
                if day is None:
                    raise ValueError("weekday is `mon`..`sun` or `0`..`6`")
            if clock is None:
                raise ValueError("time is `9:30` or `21:00` (24-hour)")
            trigger = {"type": token, "hour": clock[0], "minute": clock[1]}
            if day is not None:
                trigger["day"] = day
            return trigger
        raise ValueError(
            "trigger is `message`, `join`, `leave`, `voice`, `voiceleave`, `react`, "
            "`unreact`, `roleadd`, `roleremove`, `every`, `daily` or `weekly`"
        )

    # ------------------------------------------------------------ conditions
