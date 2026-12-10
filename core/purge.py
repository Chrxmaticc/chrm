"""Delete rows whose Discord token Discord itself rejects.

A dead token is not free: the sync loop builds a client for it, the login fails,
the client is thrown away and five minutes later it tries again. This asks
Discord once per row (``GET /users/@me``) and treats a row as dead only when the
answer is 401 or 403 -- what Discord sends for a token killed by a logout, a
password change or a ban.

A 429, a 5xx, a timeout or a network error means "could not check", and those
rows are never deleted: a bad minute at Discord must not cost a live account.
Deleting goes through the dashboard's own ``DELETE`` route, so the row is gone
from the database, not just switched off.
"""
import asyncio

import aiohttp

from core import api

BOTS_PATH = "/api/engine/bots"
DISCORD_ME = "https://discord.com/api/v9/users/@me"
#: how many tokens Discord is asked about at the same time
CONCURRENCY = 6
TIMEOUT = aiohttp.ClientTimeout(total=12)


async def users():
    """Every row the engine serves, or None when the dashboard does not answer."""
    return await api.request("GET", BOTS_PATH, tag="PURGE")


async def probe(session, token):
    """True when Discord rejects the token, False when it is alive, None unknown."""
    try:
        async with session.get(
            DISCORD_ME, headers={"Authorization": token}, timeout=TIMEOUT
        ) as resp:
            if resp.status == 200:
                return False
            if resp.status in (401, 403):
                return True
            return None
    except Exception:  # noqa: BLE001 - unknown is the safe answer
        return None


async def classify(rows, check=None):
    """Split rows into ``(dead ids, alive count, unknown count)``."""
    dead = []
    counts = {"alive": 0, "unknown": 0}
    check = check or probe

    async with aiohttp.ClientSession() as session:
        gate = asyncio.Semaphore(CONCURRENCY)

        async def one(row):
            token = (row.get("token") or "").strip()
            uid = str(row.get("discord_id") or "")
            if not token:
                counts["unknown"] += 1
                return
            async with gate:
                verdict = await check(session, token)
            if verdict is True:
                dead.append(uid)
            elif verdict is False:
                counts["alive"] += 1
            else:
                counts["unknown"] += 1

        await asyncio.gather(*(one(row) for row in rows))

    return dead, counts["alive"], counts["unknown"]


async def delete(ids):
    """Delete each row through the dashboard; returns how many really went."""
    removed = 0
    for uid in ids:
        if await api.request("DELETE", f"/api/auth/logout/{uid}", tag="PURGE") is not None:
            removed += 1
    return removed
