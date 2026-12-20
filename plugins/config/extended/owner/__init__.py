"""owner: engine commands (``.restart`` / ``.reload`` / ``.sysinfo``)."""
from .plugin import OwnerMixin as _OwnerMixin


class OwnerMixin(_OwnerMixin):
    """``.restart`` / ``.reload`` / ``.sysinfo``."""


__all__ = ["OwnerMixin"]
