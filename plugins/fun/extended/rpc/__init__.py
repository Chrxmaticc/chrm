"""rpc: plugin.py holds the commands, presence*.py the full presence surface."""
from .plugin import RPCMixin as _RPCMixin
from .presence import PresenceMixin
from .presence_cmds import PresenceCmdsMixin
from .presence_state import PresenceStateMixin


class RPCMixin(PresenceCmdsMixin, PresenceStateMixin, PresenceMixin, _RPCMixin):
    """Every rpc command, plus `.presence` and its saved default."""


__all__ = ["RPCMixin"]
