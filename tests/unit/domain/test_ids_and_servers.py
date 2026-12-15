import pytest
from hypothesis import given
from hypothesis import strategies as st

from swiggy_agent.domain.ids import UserHash
from swiggy_agent.domain.servers import UNSAFE_TO_RETRY, SwiggyServer, ToolTraits, is_retry_safe

PEPPER = b"0123456789abcdef-pepper"


@given(st.text(min_size=1))
def test_user_hash_is_deterministic_and_hides_subject(subject: str) -> None:
    a = UserHash.from_subject(subject, PEPPER)
    assert a == UserHash.from_subject(subject, PEPPER)
    assert a.value != subject
    assert len(a.value) == 64


def test_pepper_changes_hash() -> None:
    assert UserHash.from_subject("u", PEPPER) != UserHash.from_subject("u", PEPPER + b"x")


@pytest.mark.parametrize("bad", ["", "XYZ", "A" * 64, "0" * 63])
def test_user_hash_rejects_invalid_values(bad: str) -> None:
    with pytest.raises(ValueError):
        UserHash(bad)


def test_short_pepper_rejected() -> None:
    with pytest.raises(ValueError):
        UserHash.from_subject("u", b"short")


def test_str_does_not_leak_full_hash() -> None:
    h = UserHash.from_subject("u", PEPPER)
    assert str(h) == h.value[:12]


def test_server_paths_match_docs() -> None:
    assert [s.value for s in SwiggyServer] == ["food", "im", "dineout", "scenes"]


def _traits(name: str, *, ro: bool = False, idem: bool = False) -> ToolTraits:
    return ToolTraits(name=name, read_only=ro, idempotent=idem, destructive=not ro)


@pytest.mark.parametrize("tool", sorted(UNSAFE_TO_RETRY))
def test_order_placing_tools_are_never_retry_safe_even_if_annotated_idempotent(tool: str) -> None:
    assert not is_retry_safe(_traits(tool, ro=True, idem=True))


@pytest.mark.parametrize(
    ("traits", "safe"),
    [
        (_traits("get_food_cart", ro=True, idem=True), True),
        (_traits("delete_address", idem=True), True),  # idempotent write: retrying is harmless
        (_traits("update_food_cart"), False),  # server says non-idempotent, docs disagree
        (_traits("create_address"), False),  # retry would duplicate addresses
    ],
)
def test_retry_safety_follows_server_annotations(traits: ToolTraits, safe: bool) -> None:
    assert is_retry_safe(traits) is safe


def test_unknown_tool_is_treated_as_destructive_write() -> None:
    t = ToolTraits.unknown("mystery")
    assert (t.read_only, t.idempotent, t.destructive) == (False, False, True)
    assert not is_retry_safe(t)
