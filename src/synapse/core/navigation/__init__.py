"""Deterministic two-call navigation over the symbol index.

The agent supplies literal repository vocabulary and investigation planning;
this package supplies compact, budgeted structural evidence: ranked orientation
(`orient_workspace`) and one-snapshot batch inspection (`inspect_symbols`).
"""

from synapse.core.navigation.budget import (
    INSPECT_DEFAULT_TOKEN_BUDGET,
    ORIENT_DEFAULT_TOKEN_BUDGET,
    PUBLIC_MAX_TOKEN_BUDGET,
    estimate_tokens,
)
from synapse.core.navigation.call_definition import (
    await_call_use,
    definition_languages,
    inspect_call_use,
    inspect_java_call_target,
    inspect_java_use,
    inspect_kotlin_java_call_target,
    inspect_kotlin_use,
    resolve_call_use,
)
from synapse.core.navigation.inspection import (
    MAX_SYMBOLS,
    InspectFocus,
    InspectMode,
    InspectRequest,
    inspect_backend_path,
    inspect_backend_target,
    inspect_symbols,
)
from synapse.core.navigation.orient import MAX_TERMS, OrientRequest, orient_workspace
from synapse.core.navigation.preview import preview_orientation
from synapse.core.navigation.render import render_definition
from synapse.core.navigation.saved import (
    inspect_clang_use,
    inspect_dart_use,
    inspect_lua_use,
    inspect_php_use,
    inspect_swift_definition,
    inspect_swift_use,
)

__all__ = [
    "INSPECT_DEFAULT_TOKEN_BUDGET",
    "ORIENT_DEFAULT_TOKEN_BUDGET",
    "PUBLIC_MAX_TOKEN_BUDGET",
    "MAX_SYMBOLS",
    "MAX_TERMS",
    "InspectFocus",
    "InspectMode",
    "InspectRequest",
    "OrientRequest",
    "estimate_tokens",
    "inspect_symbols",
    "inspect_backend_path",
    "inspect_backend_target",
    "await_call_use",
    "definition_languages",
    "inspect_call_use",
    "resolve_call_use",
    "render_definition",
    "inspect_java_call_target",
    "inspect_java_use",
    "inspect_kotlin_use",
    "inspect_clang_use",
    "inspect_dart_use",
    "inspect_lua_use",
    "inspect_php_use",
    "inspect_swift_definition",
    "inspect_swift_use",
    "inspect_kotlin_java_call_target",
    "orient_workspace",
    "preview_orientation",
]
