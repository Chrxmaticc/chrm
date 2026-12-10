"""The JS spotify mode: manual song fields, no lookup, real Spotify payload.

``spotify.js`` in mewzax/Discord-RPC-Selfbot sets name/details/state, a cover key
and start/end from its config, with no API search at all. ``.spotify`` already
looks a song up; this branch covers the manual case, and it builds a real
``discord.Spotify`` (``sync_id`` + flags 48 + ``spotify:<hash>`` art), so the bar
and Listen Along work exactly as they do for a real session.
"""
from datetime import timedelta

import discord

from .helpers import format_image_url, parse_duration
from .presence_fields import split_fields
from .rpcdata import moment


def spotify_activity(bot, raw, error):
    """``.presence spotify song | artist | album | spotify:<hash> | 3:45``."""
    parts, options = split_fields(raw)
    title = options.get("name") or (parts[0] if parts else "")
    if not title:
        return None, None, f"{error} usage: `.presence spotify song | artist | album | 3:45`"
    rest = parts[1:] + ["", "", "", ""]
    artist = options.get("details") or rest[0] or "unknown"
    album = options.get("state") or rest[1] or title
    cover = format_image_url(options.get("large") or rest[2])
    seconds = parse_duration(options.get("duration")) or parse_duration(rest[3]) or 240
    start = moment(options.get("start"), discord.utils.utcnow()) or discord.utils.utcnow()
    activity = discord.Spotify(
        title=title,
        artists=[artist],
        album=album,
        album_cover_url=cover,
        track_id=options.get("track") or None,
        start_time=start,
        duration=timedelta(seconds=seconds),
        party_owner_id=bot.user_id,
    )
    note = (
        f"{bot.config.get_emoji('success')} listening to **{title}** — {artist} · "
        f"{seconds // 60}:{seconds % 60:02d}"
    )
    if not cover:
        note += " · no cover (add `spotify:<hash>`)"
    return activity, (options.get("status") or "").lower() or None, note
