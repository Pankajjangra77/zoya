"""Swiggy's MCP servers and the per-tool safety rules the rest of the system relies on."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SwiggyServer(StrEnum):
    """The four independent Swiggy MCP servers. Value = URL path segment."""

    FOOD = "food"
    INSTAMART = "im"
    DINEOUT = "dineout"
    SCENES = "scenes"


# Docs: never retry these blindly. There is no idempotency key and the server does not
# de-duplicate. This is a hard floor that applies whatever the annotations say.
UNSAFE_TO_RETRY: frozenset[str] = frozenset(
    {"place_food_order", "checkout", "book_table", "place_event_order"}
)


@dataclass(frozen=True, slots=True)
class ToolTraits:
    """Safety-relevant facts about one tool, taken from the server's MCP annotations."""

    name: str
    read_only: bool
    idempotent: bool
    destructive: bool

    @classmethod
    def unknown(cls, name: str) -> ToolTraits:
        """Most conservative assumption for a tool we have no annotations for."""
        return cls(name=name, read_only=False, idempotent=False, destructive=True)


def is_retry_safe(traits: ToolTraits) -> bool:
    """Auto-retry only reads and server-declared idempotent writes, never order placement.

    The docs call cart updates "safe", but the live annotations mark ``update_food_cart`` and
    ``update_cart`` as non-idempotent. The server's own claim wins: after such a failure we
    re-read state instead of replaying the write (docs/notes/auth-quirks.md).
    """
    if traits.name in UNSAFE_TO_RETRY:
        return False
    return traits.read_only or traits.idempotent
