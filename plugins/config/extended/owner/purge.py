"""``.purgedead`` -- delete the rows whose Discord token is dead.

Dead rows cost more than disk: the sync loop builds a client for each one, the
login fails, the client is dropped, and five minutes later it tries again. This
asks Discord once and deletes a row only when Discord says 401/403. A timeout, a
429 or a 5xx is "could not check" and is left alone, so an outage at Discord can
never wipe live accounts.

Deleting uses the dashboard's own ``DELETE`` route, so the row is gone from the
database, settings and all.
"""
from discord.ext import commands

from core import purge
from .helpers import is_owner


class OwnerPurgeMixin:
    """One owner-only command; the rest of the engine commands stay in plugin.py."""

    @commands.command(name="purgedead", aliases=["deadusers"])
    @is_owner()
    async def purgedead(self, ctx, confirm: str = ""):
        """deletes the rows whose Discord token is dead.

        usage: .purgedead           lists what would go, deletes nothing
               .purgedead confirm   deletes those rows for good

        Only a 401/403 from Discord counts as dead. A logged-out token counts
        too, so a user who logged out loses the row and its settings.
        """
        error = self.bot.config.get_emoji("error")
        success = self.bot.config.get_emoji("success")
        loading = self.bot.config.get_emoji("loading")

        rows = await purge.users()
        if rows is None:
            return await ctx.send(f"{error} the dashboard did not answer, nothing was checked.")
        if not rows:
            return await ctx.send(f"{success} the database is empty.")

        msg = await ctx.send(f"{loading} checking **{len(rows)}** tokens against Discord...")
        dead, alive, unknown = await purge.classify(rows)
        summary = (
            "### token check\n"
            f"rows: **{len(rows)}** · alive: **{alive}** · dead: **{len(dead)}** · "
            f"could not check: **{unknown}**\n"
        )
        if not dead:
            return await msg.edit(content=summary + "*nothing to delete.*")

        listing = ", ".join(dead[:10]) + (" and more" if len(dead) > 10 else "")
        if (confirm or "").strip().lower() not in ("confirm", "yes", "true"):
            return await msg.edit(content=(
                summary + f"would delete: `{listing}`\n"
                "*`.purgedead confirm` deletes them. a logged-out token counts as dead.*"
            ))

        removed = await purge.delete(dead)
        await msg.edit(content=summary + f"deleted: **{removed}**\n*those rows are gone for good.*")
