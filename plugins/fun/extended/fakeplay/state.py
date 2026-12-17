"""Keeping the fake game: the saved copy, and sending it again after a login.

A self-bot loses its presence when the client logs in again, so ``.fakeplay``
keeps the query it last used under ``features.fakeplay`` and runs it again a few
seconds after ready -- the same way ``.presence`` does.

An account shows one presence, so the two saves would fight. Setting a fake game
therefore drops a saved ``.presence``, and ``.presence`` drops this one: whatever
you set last is the one that comes back.

A failed save only prints: the game is already showing, and a dashboard hiccup
must not turn ``.fakeplay`` into an error.
"""
import asyncio

from discord.ext import commands

from core import api
from core.quiet import is_quiet

#: seconds after ready; the boot status and the dashboard presence land first
RESTORE_DELAY = 6.0


class FakePlayStateMixin:
    """Owns ``features.fakeplay`` and the restore-on-ready hook."""

    def _features(self):
        """The saved features dict, or ``None`` if the config cannot hold one."""
        data = getattr(getattr(self.bot, "config", None), "data", None)
        return data.setdefault("features", {}) if isinstance(data, dict) else None

    def _saved_fakeplay(self):
        saved = (self._features() or {}).get("fakeplay")
        return saved if isinstance(saved, dict) else {}

    async def _remember_fakeplay(self, raw):
        features = self._features()
        if features is None:
            return
        features.pop("presence", None)  # one presence comes back: the newest one
        features["fakeplay"] = {"raw": raw}
        try:
            await api.save_feature(self.bot, "fakeplay", {"raw": raw}, tag="FAKEPLAY")
        except Exception as e:  # noqa: BLE001 - the game is already showing
            print(f"[FAKEPLAY] could not save the game: {e}")

    async def _forget_fakeplay(self):
        features = self._features()
        if features is None:
            return
        features.pop("fakeplay", None)
        try:
            await api.save_feature(self.bot, "fakeplay", None, tag="FAKEPLAY")
        except Exception as e:  # noqa: BLE001 - the presence is already cleared
            print(f"[FAKEPLAY] could not clear the save: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        if is_quiet(self.bot):
            return
        raw = self._saved_fakeplay().get("raw")
        if not raw:
            return
        await asyncio.sleep(RESTORE_DELAY)  # after the boot presence
        try:
            await self._apply_fakeplay(None, raw)
            print("[FAKEPLAY] restored the saved game")
        except Exception as e:  # noqa: BLE001 - a bad save must not break ready
            print(f"[FAKEPLAY] restore failed: {e}")
