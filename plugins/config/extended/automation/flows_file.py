"""`.flows export|import|rename|duplicate` -- flows as json."""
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


class FlowsFileMixin:
    async def flows_rename(self, ctx, name: str = "", *, new_name: str = ""):
        """rename a flow. usage: .flows rename greet hello"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        token = (new_name or "").strip().lower()
        if not NAME.match(token):
            return await ctx.warn("2-24 characters: letters, numbers, `-` or `_`.")
        if self._flow(token) is not None:
            return await ctx.warn(f"`{token}` already exists.")
        flow["name"] = token
        await self._save_flows()
        await ctx.approve(f"renamed to `{token}`.")

    async def flows_duplicate(self, ctx, name: str = "", *, new_name: str = ""):
        """copy a flow. usage: .flows duplicate greet greet2"""
        flow = self._flow(name)
        if flow is None:
            return await ctx.warn(f"no flow `{name}`.")
        token = (new_name or f"{flow.get('name')}-copy").strip().lower()
        if not NAME.match(token):
            return await ctx.warn("2-24 characters: letters, numbers, `-` or `_`.")
        if self._flow(token) is not None:
            return await ctx.warn(f"`{token}` already exists.")
        copy = json.loads(json.dumps(flow))
        copy.update({"id": self._next_flow_id(), "name": token, "enabled": False, "errors": 0})
        self._flows().append(copy)
        await self._save_flows()
        await ctx.approve(f"duplicated into `{token}` (disabled).")

    async def flows_export(self, ctx, *, name: str = ""):
        """print flows as json. usage: .flows export greet · .flows export"""
        if name.strip():
            flow = self._flow(name)
            if flow is None:
                return await ctx.warn(f"no flow `{name}`.")
            payload = json.dumps(flow, indent=1)
            header = f"flow `{flow.get('name')}`"
        else:
            flows = self._flows()
            if not flows:
                return await ctx.warn("no automations to export.")
            payload = json.dumps(flows, indent=1)
            header = f"{len(flows)} flow(s)"
        if len(payload) > 1850:
            return await ctx.warn(
                "that is too big for one message — `.flows export <name>` one at a time."
            )
        await ctx.send(f"{header}:\n```json\n{payload}\n```")

    async def flows_import(self, ctx, *, payload: str = ""):
        """create flows from json. usage: .flows import <json>"""
        raw = (payload or "").strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.lower().startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        try:
            loaded = json.loads(raw)
        except ValueError as exc:
            return await ctx.warn(f"that is not json: {exc}")
        candidates = loaded if isinstance(loaded, list) else [loaded]
        created, skipped = [], []
        for item in candidates[:MAX_FLOWS]:
            if not isinstance(item, dict):
                skipped.append("not an object")
                continue
            name = str(item.get("name") or "").strip().lower()
            if not NAME.match(name) or self._flow(name) is not None:
                skipped.append(name or "unnamed")
                continue
            if len(self._flows()) >= MAX_FLOWS:
                skipped.append(f"{name} (cap)")
                continue
            trigger = item.get("trigger") if isinstance(item.get("trigger"), dict) else None
            if trigger and trigger.get("type") not in TRIGGER_TYPES:
                skipped.append(f"{name} (bad trigger)")
                continue
            actions = [
                action for action in item.get("actions") or [] if isinstance(action, dict)
            ][:MAX_ACTIONS]
            conditions = [
                condition for condition in item.get("conditions") or [] if isinstance(condition, dict)
            ][:MAX_CONDITIONS]
            flow = {
                "id": self._next_flow_id(),
                "name": name,
                "enabled": False,
                "trigger": trigger,
                "conditions": conditions,
                "mode": "any" if item.get("mode") == "any" else "all",
                "actions": actions,
                "cooldown": max(0, min(600, int(item.get("cooldown") or 0))),
                "channel": item.get("channel") if isinstance(item.get("channel"), int) else None,
                "created": time.time(),
                "errors": 0,
            }
            self._flows().append(flow)
            created.append(name)
        if created:
            await self._save_flows()
        if not created:
            return await ctx.warn(
                "nothing imported" + (f" — skipped {', '.join(skipped)}" if skipped else ".")
            )
        tail = f" · skipped {', '.join(skipped)}" if skipped else ""
        await ctx.approve(
            f"imported **{len(created)}** flow(s): {', '.join(created)}{tail} "
            f"— they start disabled, `.auto enable <name>`"
        )
