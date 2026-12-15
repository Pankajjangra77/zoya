"""Production write guard: a Decorator over any ``McpToolClient``.

Against production, Swiggy calls run on the developer's real account, and real orders cannot be
cancelled by any tool. When the guard is enabled, every tool the server does not declare
read-only is refused *before* any request leaves the process. Only the explicit manual demo
configuration turns it off. It sits at the client level, under the agent, so no bug, test or
prompt can reach a real write by accident.
"""

from __future__ import annotations

from swiggy_agent.application.ports.mcp import JsonObject, McpToolClient, ToolDescriptor, ToolResult
from swiggy_agent.domain.errors import PolicyViolation
from swiggy_agent.domain.ids import UserHash
from swiggy_agent.domain.servers import SwiggyServer, ToolTraits


class WriteBlocked(PolicyViolation):
    def __init__(self, tool: str, environment: str) -> None:
        super().__init__(
            f"refused '{tool}': it is not read-only and {environment} writes are disabled "
            "(this is your real Swiggy account)"
        )
        self.tool = tool


class ReadOnlyGuard:
    """Implements ``McpToolClient`` by delegating reads and refusing every write."""

    def __init__(self, inner: McpToolClient, *, environment: str) -> None:
        self._inner = inner
        self._environment = environment

    async def list_tools(self, user: UserHash, server: SwiggyServer) -> list[ToolDescriptor]:
        return await self._inner.list_tools(user, server)

    async def tool_traits(self, user: UserHash, server: SwiggyServer, name: str) -> ToolTraits:
        return await self._inner.tool_traits(user, server, name)

    async def call_tool(
        self, user: UserHash, server: SwiggyServer, name: str, arguments: JsonObject
    ) -> ToolResult:
        traits = await self._inner.tool_traits(user, server, name)
        if not traits.read_only:
            raise WriteBlocked(name, self._environment)
        return await self._inner.call_tool(user, server, name, arguments)

    async def aclose(self) -> None:
        await self._inner.aclose()
