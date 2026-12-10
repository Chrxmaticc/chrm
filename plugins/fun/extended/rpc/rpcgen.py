"""The RPC generator: the ``discordrpcgenerator`` builder, in Python.

mewzax/Discord-RPC-Selfbot builds one raw activity from a config object, and
sends it with setPresence. These setters keep the same names.
"""
import uuid

import discord

# re-exported for the presence modules
from .rpcdata import STATUSES, TYPES  # noqa: F401


class Rpc:
    """Setters return ``self``; ``to_activity()`` gives the payload object."""

    def __init__(self):
        self.name = "chrm"
        self.type = "playing"
        self.application_id = None
        self.details = self.state = None
        self.large_image = self.large_text = None
        self.small_image = self.small_text = None
        self.start = self.end = None
        self.party_id = self.party_current = self.party_max = None
        self.buttons = []
        self.url = None

    def setName(self, value):
        self.name = (value or "chrm").strip() or "chrm"
        return self

    def setType(self, value):
        if (value or "").lower() in TYPES:
            self.type = value.lower()
        return self

    def setApplicationId(self, value):
        text = str(value or "").strip()
        self.application_id = int(text) if text.isdigit() else None
        return self

    def setDetails(self, value):
        self.details = (value or "").strip() or None
        return self

    def setState(self, value):
        self.state = (value or "").strip() or None
        return self

    def setAssetsLargeImage(self, value):
        self.large_image = value or None
        return self

    def setAssetsLargeText(self, value):
        self.large_text = (value or "").strip() or None
        return self

    def setAssetsSmallImage(self, value):
        self.small_image = value or None
        return self

    def setAssetsSmallText(self, value):
        self.small_text = (value or "").strip() or None
        return self

    def setStartTimestamp(self, value):
        self.start = value
        return self

    def setEndTimestamp(self, value):
        self.end = value
        return self

    def setUrl(self, value):
        self.url = (value or "").strip() or None
        return self

    def setParty(self, size=None, ident=None):
        """``size`` is 'current/max'; the id stays random when not given."""
        current, _, maximum = (size or "").partition("/")
        if current.strip().isdigit() and maximum.strip().isdigit():
            self.party_current, self.party_max = int(current), int(maximum)
            self.party_id = ident or f"chrm:{uuid.uuid4().hex[:10]}"
        return self

    def setButtons(self, buttons):
        """Up to two ``{"label": ..., "url": ...}`` pairs, like the JS array."""
        self.buttons = [button for button in buttons if button][:2]
        return self

    def to_activity(self):
        """The discord.py activity; its ``to_dict()`` is the gateway payload."""
        assets = None
        if self.large_image or self.small_image:
            assets = discord.ActivityAssets(
                large_image=self.large_image,
                large_text=self.large_text or self.name,
                small_image=self.small_image,
                small_text=self.small_text or self.name,
            )
        stamps = None
        if self.start or self.end:
            stamps = discord.ActivityTimestamps(start=self.start, end=self.end)
        party = None
        if self.party_current is not None:
            party = discord.ActivityParty(
                id=self.party_id, current_size=self.party_current, max_size=self.party_max
            )
        # labels go in `buttons`, links in `metadata.button_urls`: what the client sends
        urls = [button["url"] for button in self.buttons]
        return discord.Activity(
            type=TYPES.get(self.type, discord.ActivityType.playing),
            name=self.name,
            url=self.url,
            details=self.details,
            state=self.state,
            assets=assets,
            timestamps=stamps,
            party=party,
            application_id=self.application_id,
            buttons=[button["label"] for button in self.buttons] or None,
            metadata={"button_urls": urls} if urls else None,
        )

    def to_dict(self):
        return self.to_activity().to_dict()
