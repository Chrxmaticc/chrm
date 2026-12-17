"""Quiet mode: stop the sends that happen while you are not using chrm.

The engine used to re-send dashboard presence, saved presence and fakeplay on
every login and reconnect. Those are automatic gateway writes, and a selfbot
account should not look like it is working when nobody is at the keyboard.

Quiet mode is on by default. Commands you type still work and still change
presence; only the automatic restore on login and the dashboard re-apply are
switched off. ``.quiet off`` turns the automatic presence back on.
"""

#: quiet is on when the setting is missing
QUIET_DEFAULT = True


def is_quiet(bot) -> bool:
    """Whether this bot skips automatic presence on login and config sync."""
    data = getattr(getattr(bot, "config", None), "data", None) or {}
    settings = data.get("settings") if isinstance(data, dict) else None
    settings = settings if isinstance(settings, dict) else {}
    return bool(settings.get("quiet", QUIET_DEFAULT))
