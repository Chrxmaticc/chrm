"""`.flows migrate` -- old autorespond/autoreact entries into flows."""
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


class FlowsLegacyMixin:
    async def flows_legacy(self, ctx):
        """turn old autorespond/autoreact entries into flows. usage: .flows migrate"""
        features = self.bot.config.data.setdefault("features", {})
        replies = features.get("autorespond") if isinstance(features.get("autorespond"), dict) else {}
        reactions = features.get("autoreact") if isinstance(features.get("autoreact"), dict) else {}
        if not replies and not reactions:
            return await ctx.warn("no legacy `.responder` / `.reaction` entries to migrate.")
        moved = 0
        for trigger, config in list(replies.items()):
            name = slugify(trigger, "reply")
            if self._flow(name) is not None:
                continue
            if isinstance(config, str):
                responses, reply, scope, channel_id = [config], False, "all", None
            else:
                responses = list(config.get("responses") or [])
                reply = bool(config.get("reply"))
                scope = config.get("scope", "all")
                channel_id = config.get("channel_id")
            text = random.choice(responses) if responses else ""
            if not text:
                continue
            actions = [
                {"type": "reply" if reply else "send", "text": str(text)[:2000]},
            ]
            conditions = []
            if scope == "channel" and channel_id:
                conditions.append({"type": "channel", "op": "is", "value": int(channel_id)})
            self._flows().append({
                "id": self._next_flow_id(), "name": name, "enabled": True,
                "trigger": {"type": "message", "keyword": str(trigger)[:200], "mode": "contains"},
                "conditions": conditions, "mode": "all", "actions": actions,
                "cooldown": 3, "channel": None, "created": time.time(), "errors": 0,
            })
            moved += 1
        for trigger, config in list(reactions.items()):
            name = slugify(trigger, "react")
            if self._flow(name) is not None:
                continue
            emojis = config if isinstance(config, str) else config.get("emojis", "")
            emojis = [part.strip() for part in str(emojis).split(",") if part.strip()][:5]
            if not emojis:
                continue
            conditions = []
            if isinstance(config, dict):
                if config.get("scope") == "channel" and config.get("channel_id"):
                    conditions.append(
                        {"type": "channel", "op": "is", "value": int(config["channel_id"])}
                    )
            self._flows().append({
                "id": self._next_flow_id(), "name": name, "enabled": True,
                "trigger": {"type": "message", "keyword": str(trigger)[:200], "mode": "contains"},
                "conditions": conditions, "mode": "all",
                "actions": [{"type": "react", "emojis": emojis}],
                "cooldown": 2, "channel": None, "created": time.time(), "errors": 0,
            })
            moved += 1
        features["autorespond"] = {}
        features["autoreact"] = {}
        await self._save_flows()
        await self._save_extra(features)
        await ctx.approve(
            f"moved **{moved}** entr{'y' if moved == 1 else 'ies'} into automation; "
            "the old responses are off, `.auto` lists the new flows."
        )

    async def _save_extra(self, features):
        """Persist the legacy keys once they have been emptied."""
        await api.save_feature(self.bot, "autorespond", features.get("autorespond", {}), tag="AUTO")
        await api.save_feature(self.bot, "autoreact", features.get("autoreact", {}), tag="AUTO")
