"""automation: triggers, conditions and actions.

``plugin.py`` holds the engine (parsing, matching, listeners, execution). The
command surface is split over small modules because the self-bot registers
`.auto` and `.flows` as single commands and dispatches on the first word --
there is no group of thirty decorated subcommands to keep in one file.

    commands.py        the `.auto` dispatcher
    index.py           `.auto` (index), list, info, create, delete
    toggles.py         enable, disable, cooldown, mode
    trigger.py         what fires a flow, and its parser
    conditions.py      narrowing a flow
    actions.py         `action add`
    action_build.py    the action argument parser
    action_edit.py     `action remove|clear|list`
    runner.py          run, react, respond
    stats.py           stats, recent
    flows.py           the `.flows` dispatcher
    flows_file.py      export, import, rename, duplicate
    flows_legacy.py    migrate old autorespond/autoreact entries
    flows_templates.py starter flows
"""
from .action_build import AutoActionBuildMixin  # noqa: F401
from .action_edit import AutoActionEditMixin  # noqa: F401
from .actions import AutoActionsMixin  # noqa: F401
from .commands import AutoCommandsMixin  # noqa: F401
from .conditions import AutoConditionsMixin  # noqa: F401
from .flows import FlowsMixin  # noqa: F401
from .flows_file import FlowsFileMixin  # noqa: F401
from .flows_legacy import FlowsLegacyMixin  # noqa: F401
from .flows_templates import FlowsTemplatesMixin  # noqa: F401
from .index import AutoIndexMixin  # noqa: F401
from .plugin import AutomationMixin as AutomationEngine  # noqa: F401
from .plugin import parse_condition, resolve_vars  # noqa: F401
from .runner import AutoRunnerMixin  # noqa: F401
from .stats import AutoStatsMixin  # noqa: F401
from .toggles import AutoTogglesMixin  # noqa: F401
from .trigger import AutoTriggerMixin  # noqa: F401


class AutomationMixin(
    AutoCommandsMixin,
    AutoIndexMixin,
    AutoTogglesMixin,
    AutoTriggerMixin,
    AutoConditionsMixin,
    AutoActionsMixin,
    AutoActionBuildMixin,
    AutoActionEditMixin,
    AutoRunnerMixin,
    AutoStatsMixin,
    FlowsMixin,
    FlowsFileMixin,
    FlowsLegacyMixin,
    FlowsTemplatesMixin,
    AutomationEngine,
):
    """The `.auto` and `.flows` surfaces plus the engine, as one mixin."""


__all__ = [
    "AutomationMixin",
    "AutoCommandsMixin",
    "FlowsMixin",
    "parse_condition",
    "resolve_vars",
]
