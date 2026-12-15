"""Access tokens for the local mock server, which has no real auth.

The mock checks only that a bearer is present, so the full transport path (auth flow, headers,
401 handling) is still exercised in mock runs.
"""

from __future__ import annotations

from swiggy_agent.domain.ids import UserHash

MOCK_BEARER = "mock-dev-token"


class StaticAccessTokenProvider:
    def __init__(self, token: str = MOCK_BEARER) -> None:
        self._token = token

    async def access_token(self, user: UserHash) -> str:
        return self._token

    async def force_refresh(self, user: UserHash, rejected_access_token: str) -> str:
        return self._token
