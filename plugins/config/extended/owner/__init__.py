"""owner: engine command (``.sysinfo``)."""
from .plugin import OwnerMixin as _OwnerMixin


class OwnerMixin(_OwnerMixin):
    """``.sysinfo``."""


__all__ = ["OwnerMixin"]
