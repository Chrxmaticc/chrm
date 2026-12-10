"""The rpc command surface, assembled from small sibling modules.

The button menu that used to live here is gone, with its ``rpc_btn_*`` click
listener: a user account cannot receive component interactions, so those buttons
drew nothing and answered "This interaction failed". ``.rpcmenu`` is now the text
wizard in :mod:`plugins.fun.extended.rpc.menu`.
"""
from .commands import RpcCommandMixin
from .rotator import RotatorMixin
from .status_cmds import StatusCmdsMixin


class RPCMixin(RotatorMixin, StatusCmdsMixin, RpcCommandMixin):
    """Every rpc command except ``.presence`` and the text menu."""


__all__ = ["RPCMixin"]
