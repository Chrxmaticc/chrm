"""Argument parsing for ``.presence``: fields, ``key=value`` tokens, artwork."""
import re

from .helpers import format_image_url
from .rpcdata import PREFIXED

#: every ``key=value`` token we accept; anything else stays a positional field
FIELDS = {
    "name", "type", "details", "state", "app", "large", "largetext", "large_text",
    "small", "smalltext", "small_text", "start", "end", "duration", "elapsed",
    "party", "partyid", "party_id", "button", "button2", "buttons", "url",
    "status", "track",
}

#: key=value anywhere in a field, so several options can share one `|` chunk
TOKEN_RE = re.compile(r"(?:^|\s)([A-Za-z_]+)=(\S+)")

USAGE = (
    "`.presence playing name | details | state | large | small` then "
    "`app=<id> largetext= smalltext= duration=3:45 elapsed start=+30m "
    "party=1/5 button=Join>https://… url=https://twitch.tv/you status=idle`"
)


def split_fields(raw):
    """Positional ``|`` fields and ``key=value`` tokens from one argument string."""
    parts, options = [], {}
    for chunk in (piece.strip() for piece in (raw or "").split("|")):
        def take(match):
            key = match.group(1).lower()
            if key not in FIELDS:
                return match.group(0)  # part of the text, e.g. "K/D=3"
            options[key] = match.group(2).strip()
            return " "

        kept = TOKEN_RE.sub(take, chunk).strip()
        if re.search(r"(?:^|\s)elapsed(?=\s|$)", kept, re.I):
            options["elapsed"] = "1"  # a bare `elapsed`, like .rpc takes
            kept = re.sub(r"(?:^|\s)elapsed(?=\s|$)", " ", kept, flags=re.I).strip()
        # A blank `|` line keeps its slot, so "name |  | Day 3" still means
        # details empty and state "Day 3". Trailing blanks are dropped.
        parts.append(kept)
    while parts and not parts[-1]:
        parts.pop()
    return parts, options


def buttons_from(options):
    """``button=Label>url`` (two of them, or a comma list) -> payload buttons."""
    found = []
    for key in ("button", "button2", "buttons"):
        value = options.get(key)
        if not value:
            continue
        for pair in [value] if key != "buttons" else value.split(","):
            label, sep, url = pair.replace(">", "|", 1).partition("|")
            if sep and label.strip() and url.strip().startswith("http"):
                found.append({"label": label.strip()[:32], "url": url.strip()})
    return found


def art_error(value, app_id, catalog):
    """Why an art field cannot draw, or "" when it can.

    A client draws a link, an ``mp:``/``spotify:`` id, or an art key that exists in
    the application. A bare file name is none of those: it used to be sent as an
    asset key, and an asset key that does not exist draws nothing at all.
    """
    text = (value or "").strip()
    if not text or text.startswith(PREFIXED) or text.startswith(("http://", "https://")):
        return ""
    if text.lower() in catalog:
        return ""
    if not app_id:
        return (
            f"`{text}` is a file name, not a link, so nothing can draw it. use an image "
            "link (`https://...`) or `app=<id>` with an art key"
        )
    if not catalog:
        return ""  # the app's asset list did not load, so a key cannot be checked
    return f"`{text}` is not an art key of app {app_id}. see Rich Presence -> Art Assets there."


async def resolve_art(bot, value, app_id, catalog):
    """One image field -> something a client can draw (key, mp: id or url)."""
    value = format_image_url(value)
    if not value:
        return None
    if value.startswith(PREFIXED):
        return value
    if value.lower() in catalog:
        return catalog[value.lower()]
    if app_id:
        try:
            return (await bot.proxy_external_application_assets(int(app_id), value))[0]
        except Exception:
            return value
    return catalog.get(value.lower(), value)
