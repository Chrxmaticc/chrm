"""A hard stop on outgoing actions, behind ``.ratelimit``.

A delay only spaces actions out; it never says no. This counts every send and
reaction over a rolling minute and, when the budget is gone, refuses the call:
nothing leaves the account until the window frees up. That is what keeps a
selfbot off Discord's spam radar on a busy day. The default is ten actions a
minute, half of the old twenty, because a low cap is the cheapest way to look
less like a machine.

The hooks that feed this counter live in :mod:`core.ratelimit_hook`.
"""
import time
from collections import deque

#: actions allowed per rolling minute when nothing else is configured
DEFAULT_LIMIT = 10
WINDOW = 60.0
#: how often the "stopped" line may reach the console, in seconds
LOG_EVERY = 30.0
#: commands that must still answer, or the guard could lock itself out
ALWAYS = {"ratelimit", "guard", "help", "sysinfo", "toggledelay"}


class Refused:
    """What a refused send returns: a stand-in that eats every later call.

    Callers do ``msg = await ctx.send(...)`` and then ``msg.edit(...)`` or
    ``msg.add_reaction(...)``. Every attribute here is awaitable and does
    nothing, so one blocked send cannot turn into a command error.
    """

    id = 0
    content = ""
    channel = None

    def __getattr__(self, name):
        async def nothing(*args, **kwargs):
            return self

        return nothing

    def __bool__(self):
        return False


class Guard:
    """Sliding-minute budget for one account."""

    def __init__(self):
        self.stamps = deque()
        self.limit = DEFAULT_LIMIT
        self.enabled = True
        self.blocked = 0
        self.stopped = {}
        self._logged = 0.0

    def configure(self, settings=None):
        """Read ``settings.action_guard``; a missing key means "on, default"."""
        raw = (settings or {}).get("action_guard")
        raw = raw if isinstance(raw, dict) else {}
        self.enabled = bool(raw.get("enabled", True))
        try:
            self.limit = max(1, int(raw.get("limit") or DEFAULT_LIMIT))
        except (TypeError, ValueError):
            self.limit = DEFAULT_LIMIT
        return self

    def _trim(self, now):
        while self.stamps and now - self.stamps[0] > WINDOW:
            self.stamps.popleft()

    def used(self):
        self._trim(time.monotonic())
        return len(self.stamps)

    def allow(self, settings=None, command="", action="send"):
        """Count one action; False means do not send it."""
        self.configure(settings)
        now = time.monotonic()
        self._trim(now)
        if not self.enabled or (command or "").lower() in ALWAYS:
            self.stamps.append(now)
            return True
        if len(self.stamps) < self.limit:
            self.stamps.append(now)
            return True
        self.blocked += 1
        self._note(command, action)
        return False

    def _note(self, command, action):
        """Name the command that was refused, in the console and in the count."""
        name = (command or "no command").lower()
        self.stopped[name] = self.stopped.get(name, 0) + 1
        first = self.stopped[name] == 1
        if first or time.time() - self._logged > LOG_EVERY:
            self._logged = time.time()
            print(
                f"[GUARD] refused `{name}` ({action}): {len(self.stamps)} actions in "
                f"the last minute (limit {self.limit}, {self.blocked} refused). "
                ".`.ratelimit` shows the worst ones."
            )

    def report(self, top=3):
        """Commands the guard refused, worst first."""
        ranked = sorted(self.stopped.items(), key=lambda item: item[1], reverse=True)
        return ranked[:top]
