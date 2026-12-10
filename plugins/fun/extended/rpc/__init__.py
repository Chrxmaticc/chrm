"""rpc: plugin.py assembles the commands, presence*.py the full presence surface."""
from .plugin import RPCMixin as _RPCMixin
from .menu import RPCMenuMixin
from .presence import PresenceMixin
from .presence_cmds import PresenceCmdsMixin
from .presence_state import PresenceStateMixin


class RPCMixin(PresenceCmdsMixin, PresenceStateMixin, RPCMenuMixin, PresenceMixin, _RPCMixin):
    """Every rpc command, plus `.presence`, its saved default and the text menu."""


__all__ = ["RPCMixin"]
