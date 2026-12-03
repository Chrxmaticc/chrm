"""`.auto` -- one command, dispatched on its first word.

A self-bot registers a single `auto` command instead of a group with thirty
subcommands: the first word (`create`, `trigger`, `action`, `react`, ...) picks
the method, so the whole surface can be spread over small modules without any
decorator ordering to get wrong. `.flows` works the same way.
"""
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


class AutoCommandsMixin:
    """The `.auto` dispatcher: the first word picks the method."""

    #: word -> (method, keyword it wants the rest of the line in)
    SIMPLE = {
        "list": ("auto_list", "query"),
        "all": ("auto_list", "query"),
        "info": ("auto_info", "name"),
        "show": ("auto_info", "name"),
        "create": ("auto_create", "name"),
        "new": ("auto_create", "name"),
        "add": ("auto_create", "name"),
        "delete": ("auto_delete", "name"),
        "del": ("auto_delete", "name"),
        "remove": ("auto_delete", "name"),
        "rm": ("auto_delete", "name"),
        "enable": ("auto_enable", "name"),
        "disable": ("auto_disable", "name"),
        "run": ("auto_run", "name"),
        "test": ("auto_run", "name"),
        "fire": ("auto_run", "name"),
    }

    #: word -> (method, keywords for the first words of the line)
    PAIRS = {
        "cooldown": ("auto_cooldown", ("name", "seconds")),
        "cd": ("auto_cooldown", ("name", "seconds")),
        "mode": ("auto_mode", ("name", "mode")),
    }

    @commands.command(name="auto", aliases=["automation"])
    async def auto(self, ctx, *, args: str = ""):
        """automation flows: trigger -> conditions -> actions."""
        tokens = (args or "").split()
        if not tokens:
            return await self._index(ctx)
        head, rest = tokens[0].lower(), tokens[1:]
        text = " ".join(rest).strip()

        if head in self.SIMPLE:
            method, key = self.SIMPLE[head]
            return await getattr(self, method)(ctx, **{key: text})
        if head in self.PAIRS:
            method, keys = self.PAIRS[head]
            return await getattr(self, method)(ctx, **dict(zip(keys, (rest + ["", ""])[: len(keys)])))
        if head in ("trigger", "on"):
            words = (rest + ["", ""])[:2]
            return await self.auto_trigger(
                ctx, name=words[0], kind=words[1], spec=" ".join(rest[2:]).strip()
            )
        if head in ("react", "autoreact"):
            return await self.auto_react(
                ctx, keyword=rest[0] if rest else "", emoji=" ".join(rest[1:]).strip()
            )
        if head in ("respond", "autorespond", "autoreply"):
            return await self.auto_respond(
                ctx, keyword=rest[0] if rest else "", text=" ".join(rest[1:]).strip()
            )
        if head in ("stats", "summary"):
            return await self.auto_stats(ctx)
        if head in ("recent", "history", "fires"):
            return await self.auto_recent(ctx)
        if head in ("condition", "cond", "if"):
            return await self._dispatch_condition(ctx, rest)
        if head in ("action", "do", "then"):
            return await self._dispatch_action(ctx, rest)
        return await ctx.warn(
            "`.auto list` · `.auto create <name>` · `.auto trigger <name> message <word>` · "
            "`.auto condition add <name> <type> [value]` · `.auto action add <name> <type> [args]` · "
            "`.auto enable <name>` · `.auto react <word> <emoji>` · `.flows`"
        )

    async def _dispatch_condition(self, ctx, rest):
        sub = rest[0].lower() if rest else ""
        body = rest[1:]
        name = body[0] if body else ""
        if sub == "add":
            return await self.auto_condition_add(ctx, name=name, spec=" ".join(body[1:]).strip())
        if sub in ("remove", "rm", "delete"):
            return await self.auto_condition_remove(
                ctx, name=name, index=body[1] if len(body) > 1 else ""
            )
        if sub == "clear":
            return await self.auto_condition_clear(ctx, name=" ".join(body).strip())
        if sub == "list":
            return await self.auto_condition_list(ctx, name=" ".join(body).strip())
        return await self._condition_help(ctx)

    async def _dispatch_action(self, ctx, rest):
        sub = rest[0].lower() if rest else ""
        body = rest[1:]
        name = body[0] if body else ""
        if sub == "add":
            return await self.auto_action_add(
                ctx,
                name=name,
                kind=body[1] if len(body) > 1 else "",
                rest=" ".join(body[2:]).strip(),
            )
        if sub in ("remove", "rm", "delete"):
            return await self.auto_action_remove(ctx, name=name, index=body[1] if len(body) > 1 else "")
        if sub == "clear":
            return await self.auto_action_clear(ctx, name=" ".join(body).strip())
        if sub == "list":
            return await self.auto_action_list(ctx, name=" ".join(body).strip())
        return await self._action_help(ctx)
