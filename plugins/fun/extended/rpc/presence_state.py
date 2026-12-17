"""The saved presence: storing it, forgetting it, and re-applying it on ready.

The JS project sets presence from config on every login. Ours lives in
``features.presence`` (where reminders and automation live) and is re-sent on
ready a few seconds late, so the boot and dashboard presence land first and the
user's own presence wins.
"""
import asyncio

from discord.ext import commands

from core import api
from core.quiet import is_quiet

from .presence_build import build
from .rpcgen import STATUSES


class PresenceStateMixin:
    """Owns ``features.presence`` and the restore-on-ready hook."""

    def _saved_presence(self):
        saved = (self.bot.config.data.get("features") or {}).get("presence")
        return saved if isinstance(saved, dict) else {}

    async def _remember_presence(self, raw, status=None):
        saved = {"raw": raw, "status": status}
        features = self.bot.config.data.setdefault("features", {})
        features.pop("fakeplay", None)  # one presence comes back: the newest one
        features["presence"] = saved
        await api.save_feature(self.bot, "presence", saved, tag="PRESENCE")

    async def _forget_presence(self):
        self.bot.config.data.setdefault("features", {}).pop("presence", None)
        await api.save_feature(self.bot, "presence", None, tag="PRESENCE")

    async def _apply_saved(self, raw, status=None):
        """Re-send saved arguments; returns ``(activity, note)``."""
        activity, built_status, note = await build(self.bot, raw or "")
        if activity is None:
            return None, note
        word = (status or built_status or "").lower() or None
        self.bot.locked_presence = True
        await self.bot.change_presence(activity=activity, status=STATUSES.get(word))
        return activity, note

    @commands.Cog.listener()
    async def on_ready(self):
        if is_quiet(self.bot):
            return
        saved = self._saved_presence()
        if not saved.get("raw"):
            return
        await asyncio.sleep(3)  # let the boot and dashboard presence land first
        try:
            await self._apply_saved(saved.get("raw"), saved.get("status"))
            print("[PRESENCE] restored the saved presence")
        except Exception as e:  # noqa: BLE001 - a bad save must not break ready
            print(f"[PRESENCE] restore failed: {e}")
