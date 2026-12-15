# Zoya: architecture

The one file to read to understand how Zoya works. It covers the system design, how a request flows through it, and what is built so far. Details live in the linked documents.

**Last updated:** 2026-12-16, after Day 2 of 10.

## 1. What Zoya is

Zoya is a personal agent, by chat and Hinglish voice. Her first capability is ordering through Swiggy's official MCP servers: group ordering on Food, plus a thin voice-reorder slice.

The design rests on one idea: **the model proposes, code decides.** The LLM understands language, chooses which read tools to call, and phrases replies. Everything with consequences is ordinary, testable code around the model: approval, the ₹1000 cap, placement, bill splitting, and checking every number. That surrounding code is the **agent harness**, and it is most of this project.

## 2. Status

| Part | Status | Planned for |
|---|---|---|
| OAuth, token vault, MCP session pool, retries, CI | ✅ Built | Day 1 |
| Mock Swiggy Food server, prod read-only guard, Food domain types and mappers | ✅ Built | Day 2 |
| Model factory, eval runner, simulated users, naive baseline agent, Langfuse | ⬜ Planned | Day 3 |
| LangGraph agent, tool gateway, order state machine, number verifier | ⬜ Planned | Day 4 |
| Placement, payment, reconciliation, encrypted checkpoints | ⬜ Planned | Day 5 |
| Group ordering | ⬜ Planned | Day 6 |
| Web app and approval card | ⬜ Planned | Day 7 |
| Rate limiting, caching, audit log, threat model | ⬜ Planned | Day 8 |
| Voice reorder | ⬜ Planned | Day 9 |
| Full eval report and demo | ⬜ Planned | Day 10 |

**There is no conversational agent yet.** What exists today is a safe, tested connection to Swiggy and a realistic fake Swiggy to build the agent against.

## 3. System overview

Solid green boxes are built. Dashed grey boxes are planned.

```mermaid
flowchart TB
  CLI["CLI"]:::built
  WEB["Web app: chat, group room,<br/>approval card"]:::planned
  VOICE["LiveKit voice worker"]:::planned

  subgraph Harness["Agent harness (application + domain)"]
    GRAPH["LangGraph session graph<br/>food, group, reorder"]:::planned
    CTX["Context builder"]:::planned
    VERIFY["Renderer +<br/>number verifier"]:::planned
    GW["Tool gateway<br/>policy pipeline"]:::planned
    ORDER["Approval, placement,<br/>reconciler"]:::planned
    AUTHS["Login and<br/>token manager"]:::built
    DOMAIN["Domain: Money, Cart,<br/>Order, errors"]:::built
  end

  subgraph Adapters["Adapters (infrastructure)"]
    LLM["Model factory"]:::planned
    FOOD["Food adapter + mappers"]:::built
    GUARD["Read-only guard<br/>(prod only)"]:::built
    POOL["MCP session pool"]:::built
    VAULT["Encrypted token vault"]:::built
    DB["Postgres + Redis"]:::planned
    OBS["Langfuse tracing"]:::planned
  end

  GEMINI["Gemini, or another provider"]:::planned
  MOCK["Mock Swiggy Food (local)"]:::built
  SWIGGY["Swiggy MCP<br/>food, im, dineout, scenes"]:::built

  WEB --> GRAPH
  VOICE --> GRAPH
  WEB -- "human tap" --> ORDER
  GRAPH --> CTX --> LLM --> GEMINI
  GRAPH --> VERIFY
  GRAPH --> GW
  GRAPH --> ORDER
  ORDER --> GW
  ORDER --> DB
  GRAPH --> OBS
  GW --> FOOD
  FOOD --> DOMAIN
  FOOD --> GUARD --> POOL
  CLI --> AUTHS --> VAULT
  CLI --> GUARD
  POOL -- "access token" --> AUTHS
  POOL --> MOCK
  POOL --> SWIGGY

  classDef built fill:#d7f0dc,stroke:#2e7d4f,color:#12351f
  classDef planned fill:#f2f2f2,stroke:#8a8a8a,color:#444444,stroke-dasharray:5 4
```

The guard is shown in the adapter group because it wraps the session pool. Its code is in `application/services/write_guard.py`, since it depends only on ports. The Food adapter is built and tested, but not yet wired into `bootstrap.py`, because nothing uses it until the gateway exists.

## 4. Code layers

The code is hexagonal (ports and adapters). Dependencies point inward only.

```text
interfaces      CLI today; web, voice and channels later
   ↓
bootstrap.py    composition root: the only place that picks concrete adapters
   ↓
infrastructure  adapters: MCP, OAuth, vault, retries; later LLM, database, Langfuse
   ↓
application     use cases and ports (Protocols); later the graphs and gateway
   ↓
domain          pure values and rules; no I/O and no frameworks
```

- import-linter enforces this in CI. The domain can't import frameworks, the application can't import the MCP SDK, HTTP clients or databases, and the agent and the mock can't import each other.
- LangGraph is allowed in the application layer, because the graphs are the use cases.
- Swapping an implementation, such as the file token store for Postgres, means a new adapter and a change in `bootstrap.py`.
- Reminders, calendar and other future capabilities will plug into the same harness ([ADR 0004](adr/0004-zoya-capability-architecture.md)).

The design patterns, and the reason for each, are in [PLAN.md §2.2](../PLAN.md#22-pattern-map).

## 5. How a tool call works today

```mermaid
sequenceDiagram
  participant C as Caller
  participant F as Food adapter
  participant G as Read-only guard (prod)
  participant P as Session pool
  participant T as Token manager
  participant S as Swiggy or mock

  C->>F: cart(address_id)
  F->>G: call_tool("get_food_cart")
  G->>G: Refuse unless the tool is read-only
  G->>P: call_tool
  P->>T: access token (refreshed if about to expire)
  P->>S: tools/call over HTTP
  S-->>P: result, or an error
  P->>P: Retry only if the tool is safe to repeat
  P-->>F: ToolResult
  F->>F: Map to domain types, amounts to paise
  F-->>C: Cart
```

**Sessions.** The pool keeps one MCP session per user and server, each owned by a single task ([ADR 0003](adr/0003-mcp-session-owner-task.md)).

**Retries.** Up to 4 attempts within 30 seconds, with backoff and jitter. Only tools that Swiggy annotates as read-only or idempotent are retried. Order tools never are.

**Failures are typed**, so callers can react correctly:

| Error | Meaning | What to do |
|---|---|---|
| `TransientUpstreamError`, `RateLimited` | A temporary failure | Safe calls have already been retried |
| `ReauthRequired` | The login is no longer valid | Ask the user to log in again |
| `ToolCallFailed` | Swiggy refused the request | Explain or adjust |
| `OutcomeUnknown` | A write failed in flight and may have taken effect | **Never retry.** Check the order status |
| `ResponseShapeError` | Swiggy's response format changed | Fix the mapper; never guess a value |
| `WriteBlocked` | The read-only guard refused a write in prod | Use the mock |

**Mappers.** Raw Swiggy data never leaves the adapter. The mappers absorb the places where Swiggy differs from its own docs ([swiggy-responses.md](notes/swiggy-responses.md)), and drop fields we don't need, such as phone numbers.

## 6. How an order will work (planned)

```mermaid
sequenceDiagram
  actor U as User
  participant A as Agent graph
  participant G as Tool gateway
  participant O as Approval and placement
  participant S as Swiggy

  U->>A: "Biryani for four, two veg"
  A->>G: search, build cart
  G->>S: read and cart tools only
  A->>G: fetch a fresh cart
  G->>S: get_food_cart
  A->>A: Check the ₹1000 cap on to_pay
  A-->>U: Approval card (the graph pauses)
  U->>O: Tap approve
  O->>O: Mint a single-use token bound to the cart hash
  O->>A: Resume
  A->>O: Place the order
  O->>G: Re-fetch the cart and compare the hash
  O->>O: Write the intent to the ledger
  O->>G: place_food_order, at most once
  G->>S: place_food_order
  O-->>U: Placed, or payment pending
```

The order lifecycle is an explicit state machine. A transition that isn't in the table is an error.

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> CART_BUILT
  CART_BUILT --> AWAITING_APPROVAL
  AWAITING_APPROVAL --> APPROVED: human tap
  APPROVED --> PLACING
  PLACING --> PLACED: COD
  PLACING --> PENDING_PAYMENT: UPI
  PLACING --> PLACE_UNKNOWN: no reply
  PLACE_UNKNOWN --> PLACED: found in order history
  PLACE_UNKNOWN --> NOT_PLACED: not found
  PENDING_PAYMENT --> PAID
  PAID --> CONFIRMED
  PENDING_PAYMENT --> CART_CHANGED
  CART_CHANGED --> AWAITING_APPROVAL: new approval
  PENDING_PAYMENT --> PAYMENT_ENDED: failed, cancelled, refunded or expired
  CONFIRMED --> TRACKING
```

`PAYMENT_ENDED` stands for four separate states, listed in [PLAN.md §3.3](../PLAN.md#33-order-and-payment-state-machine-food).

## 7. The harness, part by part

All of these are planned unless marked built.

| Part | Job | Why it isn't left to the model |
|---|---|---|
| **Session graph** (LangGraph) | Routes each message to the food, group or reorder flow. Pauses for approval and resumes later. | The order of steps is fixed, so a safety step can't be skipped |
| **Context builder** | Gives the model only the tools and data the current step needs, usually 6 to 10 tools instead of all 63 | Less confusion, lower cost, smaller attack surface |
| **Tool gateway** | Runs every call through a chain: allowed here? valid? under the cap? approved? already done? | One checkpoint for every tool call |
| **Approval service** | Turns a human tap into a single-use token tied to that exact cart | The model can't approve its own order |
| **Placement and reconciler** | Records the intent, places at most once, and checks order history if the reply is lost | Swiggy has no cancel tool, so a double order can't be undone |
| **Number verifier** | Blocks any figure in a reply that didn't come from a tool result | Models can invent prices |
| **Quarantine extractor** | Reads untrusted free text with a model that has no tools | Text in a menu or coupon could try to instruct the agent |
| **Group solver and splitter** | Picks dishes within diet, allergy and budget limits, then splits the bill to the paisa | It must be exact and repeatable |
| **Read-only guard** (built) | Refuses writes to real Swiggy during development | A mistake could change a real cart or order |

## 8. Safety rules

| Rule | Enforced by | Status |
|---|---|---|
| No order without a human tap | Approval token, gateway | ⬜ Planned. No agent or ordering flow exists yet |
| Order total stays within ₹1000 | Cap check on a fresh cart's `to_pay` | ⬜ Planned. The mock already rejects orders over the cap |
| Every number comes from a tool | Number verifier | ⬜ Planned. Amounts are already exact `Money` values |
| Tool output is untrusted | Structured fields only, quarantine extractor | 🟡 Partly. Mappers pass on selected fields only, but names are still free text |
| Orders are placed at most once | Intent ledger, reconciler | 🟡 Partly. Order tools are never retried, and lost replies raise `OutcomeUnknown` |
| Real Swiggy is read-only in development | Read-only guard | ✅ Built |
| Tokens never reach logs, the model or git | Encrypted vault, secret types, `.gitignore` | ✅ Built |

The full list of rules is in the [engineering guidelines](engineering-guidelines.md).

## 9. Swiggy environments and login

The same adapter code runs against every environment. `SWIGGY_AGENT_SWIGGY_ENV` selects one:

| Environment | What it is | Writes |
|---|---|---|
| `mock` (default) | Our local fake: synthetic data, scripted faults, Food only | Allowed |
| `staging` | Swiggy's test system. We don't have access yet | Allowed |
| `prod` | Your real Swiggy account | Blocked unless `SWIGGY_AGENT_ALLOW_PROD_WRITES=true` |

- **Login** is OAuth 2.1 with PKCE, through a client we wrote ourselves ([ADR 0002](adr/0002-own-oauth-client.md)). Swiggy changes the token on every refresh, so only one refresh runs at a time and the new token is saved immediately. See [auth-quirks.md](notes/auth-quirks.md).
- **The mock is a real MCP server**, so tests also exercise HTTP, auth and retries. Its tool list comes from a snapshot of Swiggy's, and tests compare its responses with recorded shapes ([ADR 0005](adr/0005-mock-swiggy-server.md)).

## 10. Data and privacy

| Data class | Example | Rule |
|---|---|---|
| `SYNTHETIC` | Mock data, eval runs | Store and commit freely |
| `STAGING` | Swiggy test responses | Local only |
| `PERSONAL` | Your addresses and orders | Minimal, consented, deletable, never committed |

- Today, tokens are stored in encrypted files under `.data/`, which git ignores. Postgres and Redis come later.
- Users are identified by a keyed hash, not by phone number or email.
- Order history will be read live from Swiggy, not copied.

## 11. Models, voice, tracing and evals (planned)

- **Models:** code asks for a role, such as planner or extractor, and `config/models.yaml` maps it to a model. Gemini is the default. A replacement must pass the evals first.
- **Voice:** LiveKit handles audio and runs the same graph as chat. Only verified sentences are spoken, and approval stays a tap on the screen.
- **Tracing:** Langfuse records each step, its cost and its eval scores, with personal data masked before export.
- **Evals:** simulated users run scenarios against the mock, including faults and prompt injection. Graders check the final state and the safety rules. The headline result compares a naive agent with the full harness.

## 12. Where to find things

| Path | Contents |
|---|---|
| `src/swiggy_agent/domain/` | `Money`, Food types, errors, tool safety traits |
| `src/swiggy_agent/application/` | Ports, login, token manager, read-only guard, shape recorder |
| `src/swiggy_agent/infrastructure/` | Session pool, OAuth client, Food adapter and mappers, vault, retries |
| `src/swiggy_agent/bootstrap.py` | All wiring |
| `src/swiggy_agent/interfaces/cli/` | The `swiggy-agent` command |
| `src/mock_swiggy/` | The mock server: tools, world state, faults |
| `contracts/swiggy/` | Tool schemas for all 4 servers and recorded Food response shapes |
| `tests/` | Unit, integration and mock tests, plus opt-in live read-only checks |

| To learn about | Read |
|---|---|
| Why a decision was made | [docs/adr/](adr/) |
| The full target design and daily plan | [PLAN.md](../PLAN.md) |
| Coding and safety rules | [engineering-guidelines.md](engineering-guidelines.md) |
| How to run it | [README.md](../README.md) |

If this file and PLAN.md disagree about what exists, trust this file. PLAN.md describes the goal.
