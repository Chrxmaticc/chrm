"""Engine core: the framework the plugins are built on (local branch).

    core/chrm.py        the engine: ChrmInstance and the local control loop
    core/local.py       local.json storage and the Discord token from .env
    core/config.py      config.json as classes: ``EMOJIS.DENY``, ``SETTINGS.DELAY_MIN``
    core/context.py     everything on ``commands.Context``: approve/deny/warn +
                        ``send_bot_help`` (the ``.help`` surface lives here too)
    core/api.py         one shared aiohttp session + local save helpers
    core/client/        loader.py (extension discovery)
    core/ui/            cv2.py -- Components V2 payloads and discord.builders links

There is no dashboard server and no remote API in this branch. Saves go to
``local.json`` through :mod:`core.api`; the token comes from ``.env``.
"""

from core import api  # noqa: F401
from core import context  # noqa: F401  installs the ``commands.Context`` helpers

__all__ = ["api", "context"]
