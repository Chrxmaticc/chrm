"""Keeping the fake game: the saved copy, and sending it again after a login.

A self-bot loses its presence when the client logs in again, so ``.fakeplay``
keeps the query it last used under ``features.fakeplay`` and runs it again a few
seconds after ready -- the same way ``.presence`` does.

An account shows one presence, so the two saves would fight. Setting a fake game
therefore drops a saved ``.presence``, and ``.presence`` drops this one: whatever
you set last is the one that comes back.
"""
import asyncio

from discord.ext import commands

from core import api

#: seconds after ready; the boot status and the dashboard presence land first
RESTORE_DELAY = 6.0


class FakePlayStateMixin:
    """Owns ``features.fakeplay`` and the restore-on-ready hook."""

    def _saved_fakeplay(self):
        saved = (self.bot.config.data.get("features") or {}).get("fakeplay")
        return saved if isinstance(saved, dict) else {}

    async def _remember_fakeplay(self, raw):
        features = self.bot.config.data.setdefault("features", {})
        features.pop("presence", None)  # one presence comes back: the newest one
        features["fakeplay"] = {"raw": raw}
        await api.save_feature(self.bot, "fakeplay", {"raw": raw}, tag="FAKEPLAY")

    async def _forget_fakeplay(self):
        self.bot.config.data.setdefault("features", {}).pop("fakeplay", None)
        await api.save_feature(self.bot, "fakeplay", None, tag="FAKEPLAY")

    @commands.Cog.listener()
    async def on_ready(self):
        raw = self._saved_fakeplay().get("raw")
        if not raw:
            return
        await asyncio.sleep(RESTORE_DELAY)  # after the boot presence
        try:
            await self._apply_fakeplay(None, raw)
            print("[FAKEPLAY] restored the saved game")
        except Exception as e:  # noqa: BLE001 - a bad save must not break ready
            print(f"[FAKEPLAY] restore failed: {e}")
