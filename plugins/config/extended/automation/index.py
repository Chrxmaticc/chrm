"""`.auto` index and the flow CRUD commands."""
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


class AutoIndexMixin:
    async def _index(self, ctx):
        """automation flows: trigger -> conditions -> actions."""
        flows = self._flows()
        if not flows:
            return await ctx.warn(
                "no automations yet. `.auto create greet` then "
                "`.auto trigger greet message hello` and `.auto action add greet reply hi`"
            )
        lines = [f"### automation · {len(flows)} flow{'s' if len(flows) != 1 else ''}"]
        for flow in sorted(flows, key=lambda item: int(item.get("id") or 0)):
            mark = "on" if flow.get("enabled") else "off"
            lines.append(
                f"`{flow.get('id')}` **{mark}** {flow.get('name')} · "
                f"{describe_trigger(flow.get('trigger'))} · "
                f"{len(flow.get('actions') or [])} action(s)"
            )
        lines.append(
            "-# `.auto info <name>` · `.auto create <name>` · `.auto react <word> <emoji>` · "
            "`.auto respond <word> <text>` · `.flows` for backups"
        )
        await ctx.send("\n".join(lines))

    async def auto_list(self, ctx, *, query: str = ""):
        """list flows, optionally filtered. usage: .auto list [word]"""
        needle = (query or "").strip().lower()
        flows = self._flows()
        if needle:
            flows = [
                flow for flow in flows
                if needle in str(flow.get("name", "")).lower()
                or needle in describe_trigger(flow.get("trigger")).lower()
                or any(needle in describe_action(action).lower() for action in flow.get("actions") or [])
            ]
        if not flows:
            return await ctx.warn("nothing matches." if needle else "no automations yet.")
        lines = [f"### automation · {len(flows)} match{'es' if len(flows) != 1 else ''}"]
        for flow in flows:
            lines.append(
                f"`{flow.get('id')}` {'on' if flow.get('enabled') else 'off'} "
                f"**{flow.get('name')}** · {describe_trigger(flow.get('trigger'))}"
            )
        await ctx.send("\n".join(lines))

    async def auto_info(self, ctx, *, name: str = ""):
        """one flow in full. usage: .auto info greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`. `.auto` lists them.")
        lines = [
            f"### automation · {flow.get('name')}",
            f"`{flow.get('id')}` · {'enabled' if flow.get('enabled') else 'disabled'} · "
            f"cooldown {int(flow.get('cooldown') or 0)}s · mode {flow.get('mode', 'all')}",
            f"**trigger** {describe_trigger(flow.get('trigger'))}",
        ]
        conditions = flow.get("conditions") or []
        lines.append(f"**conditions** ({len(conditions)})")
        if not conditions:
            lines.append("-# none")
        for index, condition in enumerate(conditions, start=1):
            lines.append(f"`{index}` {describe_condition(condition)}")
        actions = flow.get("actions") or []
        lines.append(f"**actions** ({len(actions)})")
        if not actions:
            lines.append("-# none")
        for index, action in enumerate(actions, start=1):
            lines.append(f"`{index}` {describe_action(action)}")
        last = self._auto_last.get(int(flow.get("id") or 0))
        if last:
            lines.append(f"-# last fired <t:{int(last)}:R>")
        if flow.get("errors"):
            lines.append(f"-# {flow['errors']} error(s) since the last success")
        await ctx.send("\n".join(lines))

    async def auto_create(self, ctx, *, name: str = ""):
        """new, disabled flow. usage: .auto create greet"""
        token = (name or "").strip().lower()
        if not NAME.match(token):
            return await ctx.warn("2-24 characters: letters, numbers, `-` or `_`. `.auto create greet`")
        if self._flow(token) is not None:
            return await ctx.warn(f"`{token}` already exists. `.auto info {token}`")
        if len(self._flows()) >= MAX_FLOWS:
            return await ctx.warn(f"the cap is {MAX_FLOWS} flows — delete one first.")
        flow = {
            "id": self._next_flow_id(),
            "name": token,
            "enabled": False,
            "trigger": None,
            "conditions": [],
            "mode": "all",
            "actions": [],
            "cooldown": 2,
            "channel": getattr(getattr(ctx, "channel", None), "id", None),
            "created": time.time(),
            "errors": 0,
        }
        self._flows().append(flow)
        await self._save_flows()
        await ctx.approve(
            f"created `{flow['name']}` (`{flow['id']}`). next: "
            f"`.auto trigger {flow['name']} message <word>` · "
            f"`.auto action add {flow['name']} reply hi` · `.auto enable {flow['name']}`"
        )

    async def auto_delete(self, ctx, *, name: str = ""):
        """delete a flow. usage: .auto delete greet"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        self._flows().remove(flow)
        await self._save_flows()
        await ctx.approve(f"deleted `{flow.get('name')}`.")
