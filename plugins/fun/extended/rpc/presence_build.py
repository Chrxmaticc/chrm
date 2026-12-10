"""Turn ``.presence`` arguments into an activity, a status word and a note."""
from datetime import timedelta

import discord

from .helpers import parse_duration
from .presence_fields import USAGE, art_error, buttons_from, resolve_art, split_fields
from .presence_spotify import spotify_activity
from .rpcdata import application_assets, moment
from .rpcgen import STATUSES, TYPES, Rpc


async def build(bot, raw):
    """Arguments -> ``(activity, status_word, note)``; activity None means error."""
    error = bot.config.get_emoji("error")
    text = (raw or "").strip()
    if not text:
        return None, None, f"{error} usage: {USAGE}"

    head, _, rest = text.partition(" ")
    mode = head.lower()
    if mode == "spotify":  # the JS spotify mode: song, artist, cover, length
        return spotify_activity(bot, rest.strip(), error)
    kind = mode if mode in TYPES else "playing"
    body = rest.strip() if mode in TYPES else text

    parts, options = split_fields(body)
    if options.get("type", "").lower() in TYPES:
        kind = options["type"].lower()
    name = options.get("name") or (parts[0] if parts else "")
    if not name:
        return None, None, f"{error} a name is missing. usage: {USAGE}"
    fields = parts[1:] + ["", "", "", ""]

    rpc = Rpc().setType(kind).setName(name)
    if kind == "custom":
        rpc.setName(options.get("state") or options.get("details") or name)
    else:
        rpc.setDetails(options.get("details") or fields[0])
        rpc.setState(options.get("state") or fields[1])

    # A duration draws a bar (start + end); "elapsed" only counts up.
    now = discord.utils.utcnow()
    seconds = parse_duration(options.get("duration"))
    start = moment(options.get("start"), now)
    end = moment(options.get("end"), now)
    if seconds:
        start, end = now, now + timedelta(seconds=seconds)
    elif options.get("elapsed"):
        start = start or now
    rpc.setStartTimestamp(start)
    rpc.setEndTimestamp(end)
    rpc.setParty(options.get("party"), options.get("partyid") or options.get("party_id"))
    rpc.setButtons(buttons_from(options))
    rpc.setUrl(options.get("url"))
    rpc.setApplicationId(options.get("app"))

    catalog = await application_assets(bot, rpc.application_id)
    large = options.get("large") or fields[2]
    small = options.get("small") or fields[3]
    for value in (large, small):
        problem = art_error(value, rpc.application_id, catalog)
        if problem:  # say why it will not show, instead of sending a dead key
            return None, None, f"{error} {problem}"
    rpc.setAssetsLargeImage(await resolve_art(bot, large, rpc.application_id, catalog))
    rpc.setAssetsSmallImage(await resolve_art(bot, small, rpc.application_id, catalog))
    rpc.setAssetsLargeText(options.get("largetext") or options.get("large_text"))
    rpc.setAssetsSmallText(options.get("smalltext") or options.get("small_text"))

    if kind == "streaming" and not (rpc.url or "").startswith("http"):
        return None, None, f"{error} streaming needs a link: `url=https://twitch.tv/you`"

    status = (options.get("status") or "").lower() or None
    if status and status not in STATUSES:
        return None, None, f"{error} status must be online, idle, dnd or invisible."

    bits = [f"{bot.config.get_emoji('success')} {kind} **{rpc.name}**"]
    if rpc.application_id:
        bits.append(f"app {rpc.application_id}")
    if rpc.large_image or rpc.small_image:
        bits.append("art")
    if start and end:
        bits.append("bar")
    elif start:
        bits.append("counting up")
    if rpc.party_current is not None:
        bits.append(f"party {rpc.party_current}/{rpc.party_max}")
    if rpc.buttons:
        bits.append(f"{len(rpc.buttons)} button{'s' if len(rpc.buttons) > 1 else ''}")
    if status:
        bits.append(status)
    return rpc.to_activity(), status, " · ".join(bits)
