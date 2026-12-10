"""The questions behind ``.rpcmenu``: a conversation, turned into one argument line.

``collect`` asks, gets answers, and returns the exact string ``.presence`` takes,
so the menu and the command share one builder. ``Closed`` means the user stopped:
cancelled, timed out, or typed a type that does not exist.

The kinds do not ask the same number of questions -- ``custom`` has no second
line, ``streaming`` adds the link -- so :func:`total_steps` gives the real total
and the banner's ``step/total`` always agrees with itself.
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
KINDS = "playing · listening · watching · streaming · competing · custom · spotify"
SKIP = {"skip", "-", "none", "no", "nothing"}
CANCEL = {"cancel", "stop", "quit", "exit", "x"}

#: type, name, two lines, image, duration, buttons, status
STEPS = 8


class Closed(Exception):
    """The menu ended before a presence was built."""


def total_steps(kind):
    """How many questions this kind asks, so the counter can never say 9/8."""
    if kind == "custom":
        return 6  # the lines and the link are skipped
    if kind == "streaming":
        return STEPS + 1  # the stream link
    return STEPS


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
    answer = _text(await ask(1, 0, "**activity type?**", KINDS), required=True)
    kind = TYPE_WORDS.get(answer.lower())
    if not kind:
        raise Closed("that is not an activity type. run `.rpcmenu` again.")

    total = total_steps(kind)
    step = 2
    name = _text(await ask(step, total, "**name?** (custom: the status text)", "any text"), required=True)
    details = state = url = ""
    if kind == "spotify":
        step += 1
        details = _text(await ask(step, total, "**artist?**", "any text"))
        step += 1
        state = _text(await ask(step, total, "**album?**", "any text"))
    elif kind != "custom":
        step += 1
        details = _text(await ask(step, total, "**first line?**", "`skip` for none"))
        step += 1
        state = _text(await ask(step, total, "**second line?**", "`skip` for none"))

    if kind == "streaming":
        step += 1
        url = _text(await ask(step, total, "**stream link?**", "https://twitch.tv/you"), required=True)
        if not url.startswith("http"):
            raise Closed("streaming needs a link that starts with http.")

    step += 1
    image = _text(await ask(step, total, "**image?**", "`skip` · a link · `spotify:<hash>` · `app:<id>:<key>`"))
    app = ""
    if image.lower().startswith("app:"):
        _, _, rest = image.partition(":")
        app, _, image = rest.partition(":")

    step += 1
    duration = _text(await ask(step, total, "**duration?**", "`3:45` draws a bar, `elapsed` counts up, `skip`"))
    step += 1
    buttons = _text(await ask(step, total, "**buttons?**", "`label>url`, two with a comma, `skip`"))
    step += 1
    status = _text(await ask(step, total, "**status?**", "online · idle · dnd · invisible · `skip`"))
    if step != total:  # a drifted count would show a wrong counter again
        raise Closed(f"the menu counted {step} steps but promised {total}. run `.rpcmenu` again.")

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
