"""Turn MCP tool annotations into domain ``ToolTraits``.

Annotations arrive as camelCase on the wire (``readOnlyHint``) and as snake_case once the SDK
model is dumped (``read_only_hint``). Both spellings are accepted. When an annotation is
missing we take the conservative default from the MCP spec (not read-only, not idempotent,
destructive).
"""

from __future__ import annotations

from collections.abc import Mapping

from swiggy_agent.application.ports.mcp import ToolDescriptor
from swiggy_agent.domain.servers import ToolTraits


def _flag(annotations: Mapping[str, object], snake: str, camel: str, default: bool) -> bool:
    value = annotations.get(snake, annotations.get(camel))
    return value if isinstance(value, bool) else default


def traits_from_descriptor(tool: ToolDescriptor) -> ToolTraits:
    ann: Mapping[str, object] = tool.annotations or {}
    return ToolTraits(
        name=tool.name,
        read_only=_flag(ann, "read_only_hint", "readOnlyHint", False),
        idempotent=_flag(ann, "idempotent_hint", "idempotentHint", False),
        destructive=_flag(ann, "destructive_hint", "destructiveHint", True),
    )
