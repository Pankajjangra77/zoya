# Zoya

Zoya is a personal agent for everyday tasks, by chat and Hinglish voice. Every irreversible action needs your tap.

**First capability: ordering through Swiggy.** Zoya works over Swiggy's official MCP servers. The focus is group ordering on Food, plus Hinglish voice reorder ("wahi jo last Friday mangaya tha, bas extra raita"). Dineout and event tickets come next. Later capabilities (reminders, calendar, email) will plug into the same core: approval gate, tool gateway, consent-based memory, voice and evals. See [ADR 0004](docs/adr/0004-zoya-capability-architecture.md).

Orders are placed through Swiggy. Prices, availability and ETAs always come from Swiggy's own tools.

- Architecture: [docs/architecture.md](docs/architecture.md) (start here)
- Plan: [PLAN.md](PLAN.md)
- Engineering rules: [docs/engineering-guidelines.md](docs/engineering-guidelines.md)

> Status: **Day 2 of 10.** Foundations (OAuth, token vault, MCP client, CI), a faithful mock Swiggy Food server with fault injection, a prod read-only guard, and the Food domain model with its anti-corruption mappers. The conversational agent is not built yet.

## Quick start (mock, no Swiggy account needed)

```bash
uv sync
uv run python -m mock_swiggy --port 8787             # fake Swiggy Food on localhost, synthetic data
uv run python -m mock_swiggy --scenario faults.yaml  # optional: scripted faults (see ADR 0005)
```

The default environment is `mock`, so the agent talks to this server with a throwaway token.

## Against real Swiggy (read-only)

```bash
uv sync
uv run swiggy-agent keygen            # paste both lines into a new .env (see .env.example)
uv run swiggy-agent login             # browser: enter phone + OTP on Swiggy's page
uv run swiggy-agent token-info        # token facts (never prints token values)
uv run swiggy-agent snapshot-tools    # tools/list for all 4 servers -> contracts/swiggy/*.json
uv run swiggy-agent record-shapes     # value-free response shapes -> contracts/swiggy/shapes/food
```

Set `SWIGGY_AGENT_SWIGGY_ENV=prod` for these. In prod, a guard refuses every tool that is not read-only before any request is sent. Nothing here can place an order.

## Checks

```bash
uv run ruff check src tests && uv run pyright && uv run lint-imports && uv run pytest
SWIGGY_CONTRACT=1 uv run pytest -m contract   # live, read-only checks against Swiggy
```

## Architecture
Hexagonal layers, enforced by import-linter: `domain` (pure) ← `application` (use cases, ports) ← `infrastructure` (adapters) ← `bootstrap` (composition root) ← `interfaces`. See [docs/architecture.md](docs/architecture.md) for the system design and [docs/adr](docs/adr) for the decisions.
