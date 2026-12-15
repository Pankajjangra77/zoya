# ADR 0005: Develop against a mock Swiggy MCP server, not prod

- Status: accepted (2026-12-07)

## Context
Swiggy offers two environments. Prod works from localhost without approval, but it is our real account: any write can change a real cart, address or order. Staging needs our redirect URI allowlisted by Swiggy, and we do not have that yet. Tests, evals and demos of failure paths (payment declined, item out of stock, a 429, a timeout during placement) need a server we can drive into those states on demand, deterministically and for free.

## Options considered
| Option | For | Against |
|---|---|---|
| A. Mock the `McpToolClient` port in Python | Fastest; no network | Skips the MCP SDK, HTTP, auth headers, retries and session handling, which is where Day 1's bugs were |
| B. Record and replay real responses (VCR style) | Real data | Recordings contain personal data; cannot produce faults or states we never saw; replays go stale |
| C. **A real MCP server that imitates Swiggy Food** | Exercises the whole adapter stack; scripted faults; synthetic data only | We must keep it faithful to Swiggy |

## Decision
Option C. `src/mock_swiggy` is a standalone MCP server (Streamable HTTP, stateless JSON, bearer required) that serves Swiggy Food's **exact** `tools/list` from `contracts/swiggy/food.tools.json` and a stateful, seeded, fictional world behind it.

- **One adapter for every environment.** The agent uses the same `McpSessionPool` and Food adapter against mock, staging and prod. Only the base URL and token provider differ (`SWIGGY_AGENT_SWIGGY_ENV`, default `mock`).
- **Independence.** import-linter enforces that the mock never imports the agent and the agent never imports the mock. They meet only over MCP, as with the real Swiggy.
- **Fidelity is tested, not assumed.** Tests check that the mock's `tools/list` has no drift from the snapshot, every tool has a handler, schema validation rejects bad input the way Swiggy does, and the mock's responses cover every shape recorded from real Swiggy (`contracts/swiggy/shapes/food`). Shapes are value-free (types and keys only) and safe to commit.
- **Faults are data.** A YAML scenario lists faults (HTTP status, latency, tool error, "apply then fail", out of stock, price change), scripted payment outcomes and prompt-injection text. Eval cases reuse the same scenarios.
- **Prod is read-only by default.** With `SWIGGY_AGENT_SWIGGY_ENV=prod`, a `ReadOnlyGuard` decorator refuses any tool not annotated read-only before a request is sent, unless `SWIGGY_AGENT_ALLOW_PROD_WRITES=true` is set for the manual demo.

## Consequences
- The mock covers Food only. Instamart, Dineout and Scenes get mocks when we build those flows.
- If Swiggy changes a shape, the recorded shapes and the mock drift apart. `record-shapes` plus the fidelity test catch that; the mock is then updated by hand.
- Where real Swiggy and its docs disagree, the mock copies real Swiggy (see `docs/notes/swiggy-responses.md`).
