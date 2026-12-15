import pytest

from swiggy_agent.config import Settings, SwiggyEnvironment


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("SWIGGY_AGENT_SWIGGY_ENV", "SWIGGY_AGENT_ALLOW_PROD_WRITES"):
        monkeypatch.delenv(key, raising=False)


def test_default_environment_is_the_local_mock() -> None:
    s = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert s.swiggy_env is SwiggyEnvironment.MOCK
    assert s.mcp_base_url.startswith("http://127.0.0.1")
    assert not s.writes_blocked


@pytest.mark.parametrize(
    ("env", "allow", "blocked"),
    [
        ("prod", False, True),
        ("prod", True, False),
        ("staging", False, False),
        ("mock", False, False),
    ],
)
def test_writes_blocked_only_on_prod_without_explicit_opt_in(
    env: str, allow: bool, blocked: bool
) -> None:
    s = Settings(_env_file=None, swiggy_env=env, allow_prod_writes=allow)  # pyright: ignore[reportCallIssue]
    assert s.writes_blocked is blocked


def test_prod_and_staging_urls() -> None:
    assert Settings(_env_file=None, swiggy_env="prod").mcp_base_url == "https://mcp.swiggy.com"  # pyright: ignore[reportCallIssue]
