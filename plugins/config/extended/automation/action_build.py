"""`.auto action` argument parsing: channels, roles, text."""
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


class AutoActionBuildMixin:
    def _build_action(self, ctx, kind: str, rest: str):
        guild = getattr(ctx, "guild", None)
        text = (rest or "").strip()
        if kind == "reply":
            if not text:
                raise ValueError("usage: `.auto action add <flow> reply <text>`")
            return {"type": "reply", "text": text[:2000]}
        if kind in ("send", "log"):
            channel_id, leftover = self._split_channel(guild, text)
            body = " ".join(leftover).strip()
            if not body:
                raise ValueError(f"usage: `.auto action add <flow> {kind} [#channel] <text>`")
            return {"type": kind, "channel": channel_id, "text": body[:2000]}
        if kind == "embed":
            channel_id, leftover = self._split_channel(guild, text)
            body = " ".join(leftover).strip()
            if not body:
                raise ValueError("usage: `.auto action add <flow> embed [#channel] <title | text>`")
            return {"type": "embed", "channel": channel_id, "text": body[:4000]}
        if kind == "dm":
            if not text:
                raise ValueError("usage: `.auto action add <flow> dm <text>`")
            return {"type": "dm", "text": text[:2000]}
        if kind == "react":
            emojis = [part for part in re.split(r"[,\s]+", text) if part][:5]
            if not emojis:
                raise ValueError("usage: `.auto action add <flow> react 🔥` (up to 5, comma separated)")
            return {"type": "react", "emojis": emojis}
        if kind in ("addrole", "removerole", "togglerole"):
            role_id = parse_id(text)
            if role_id is None:
                raise ValueError(f"usage: `.auto action add <flow> {kind} <role id | @role>`")
            op = {"addrole": "add", "removerole": "remove", "togglerole": "toggle"}[kind]
            return {"type": "role", "op": op, "role": role_id}
        if kind in ("delete", "pin", "unpin"):
            return {"type": kind}
        if kind == "webhook":
            parts = text.split()
            if len(parts) < 2 or not parts[0].startswith("http"):
                raise ValueError("usage: `.auto action add <flow> webhook <url> <text>`")
            return {"type": "webhook", "url": parts[0][:500], "text": " ".join(parts[1:])[:2000]}
        if kind == "run":
            target = self._flow(text)
            if target is None:
                raise ValueError(f"no flow `{text}` to chain into.")
            return {"type": "run", "name": target.get("name")}
        if kind == "wait":
            token = text.split()[0] if text else ""
            if not token.isdigit():
                raise ValueError("usage: `.auto action add <flow> wait 3` (1-30 seconds)")
            return {"type": "wait", "seconds": max(1, min(30, int(token)))}
        if kind == "nick":
            if not text:
                raise ValueError("usage: `.auto action add <flow> nick <name>`")
            return {"type": "nick", "text": text[:32]}
        if kind == "thread":
            if not text:
                raise ValueError("usage: `.auto action add <flow> thread <name>`")
            return {"type": "thread", "text": text[:90]}
        raise ValueError(
            "action is `reply`, `send`, `dm`, `react`, `addrole`, `removerole`, "
            "`togglerole`, `delete`, `pin`, `unpin`, `log`, `embed`, `webhook`, `run`, "
            "`wait`, `nick` or `thread`"
        )

    def _split_channel(self, guild, text: str):
        """``#general hi`` / ``123 hi`` / ``here hi`` -> ``(id | None, words)``."""
        parts = (text or "").split()
        if not parts:
            return None, []
        head = parts[0]
        if head.lower() in ("here", "this", "current"):
            return None, parts[1:]
        if head.startswith("<#") or head.isdigit():
            channel_id = parse_id(head)
            if channel_id:
                return channel_id, parts[1:]
        if head.startswith("#"):
            wanted = head[1:].lower()
            for channel in getattr(guild, "text_channels", None) or []:
                if str(getattr(channel, "name", "")).lower() == wanted:
                    return getattr(channel, "id", None), parts[1:]
            raise ValueError(f"no channel named `{head}`")
        return None, parts
