"""owner: plugin.py has the engine commands, purge.py the dead-token cleanup."""
from .plugin import OwnerMixin as _OwnerMixin
from .purge import OwnerPurgeMixin


class OwnerMixin(OwnerPurgeMixin, _OwnerMixin):
    """``.restart`` / ``.reload`` / ``.sysinfo`` / ``.purgedead``."""


__all__ = ["OwnerMixin"]
