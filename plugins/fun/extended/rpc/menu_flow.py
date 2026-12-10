"""The questions behind ``.rpcmenu``: a conversation, turned into one argument line.

``collect`` asks, gets answers, and returns the exact string ``.presence`` takes,
so the menu and the command share one builder. ``Closed`` means the user stopped:
cancelled, timed out, or typed a type that does not exist.
"""
TYPE_WORDS = {
    "play": "playing", "playing": "playing", "game": "playing", "gaming": "playing",
    "listen": "listening", "listening": "listening", "music": "listening",
    "watch": "watching", "watching": "watching", "show": "watching",
    "stream": "streaming", "streaming": "streaming", "twitch": "streaming", "live": "streaming",
    "compete": "competing", "competing": "competing", "comp": "competing",
    "custom": "custom", "text": "custom", "status": "custom",
    "spotify": "spotify", "song": "spotify",
}
SKIP = {"skip", "-", "none", "no", "nothing"}
CANCEL = {"cancel", "stop", "quit", "exit", "x"}
STEPS = 8


class Closed(Exception):
    """The menu ended before a presence was built."""


def _text(answer, required=False):
    """A free-text answer, with ``skip`` and ``cancel`` handled."""
    if answer is None:
        raise Closed("no answer, menu closed.")
    answer = answer.strip()
    if answer.lower() in CANCEL:
        raise Closed("menu closed.")
    if not answer and required:
        raise Closed("that one is required. run `.rpcmenu` again.")
    return "" if answer.lower() in SKIP else answer


async def collect(ask):
    """Ask the questions, in order, and return the ``.presence`` argument line."""
    kind = TYPE_WORDS.get(_text(await ask(
        1, "**activity type?**",
        "playing · listening · watching · streaming · competing · custom · spotify",
    ), required=True).lower())
    if not kind:
        raise Closed("that is not an activity type. run `.rpcmenu` again.")

    name = _text(await ask(2, "**name?** (custom: the status text)", "any text"), required=True)
    details = state = url = ""
    if kind == "spotify":
        details = _text(await ask(3, "**artist?**", "any text"))
        state = _text(await ask(4, "**album?**", "any text"))
    elif kind != "custom":
        details = _text(await ask(3, "**first line?**", "`skip` for none"))
        state = _text(await ask(4, "**second line?**", "`skip` for none"))

    if kind == "streaming":
        url = _text(await ask(5, "**stream link?**", "https://twitch.tv/you"), required=True)
        if not url.startswith("http"):
            raise Closed("streaming needs a link that starts with http.")

    step = 6 if kind == "streaming" else 5
    image = _text(await ask(step, "**image?**", "`skip` · a link · `spotify:<hash>` · `app:<id>:<key>`"))
    app = ""
    if image.lower().startswith("app:"):
        _, _, rest = image.partition(":")
        app, _, image = rest.partition(":")

    step += 1
    duration = _text(await ask(step, "**duration?**", "`3:45` draws a bar, `elapsed` counts up, `skip`"))
    step += 1
    buttons = _text(await ask(step, "**buttons?**", "`label>url`, two with a comma, `skip`"))
    status = _text(await ask(max(step + 1, STEPS), "**status?**", "online · idle · dnd · invisible · `skip`"))

    fields = [name, details, state, image]
    options = []
    if app:
        options.append(f"app={app}")
    if duration:
        options.append("elapsed" if duration.lower() == "elapsed" else f"duration={duration}")
    if buttons:
        options.append(f"buttons={buttons}")
    if url:
        options.append(f"url={url}")
    if status.lower() in ("online", "idle", "dnd", "invisible", "offline"):
        options.append(f"status={status.lower()}")

    raw = f"{kind} " + " | ".join(part.replace("|", "/") for part in fields)
    return raw + (" " + " ".join(options) if options else "")
