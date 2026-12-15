"""Run the mock:  uv run python -m mock_swiggy --port 8787 [--seed 7] [--scenario faults.yaml]

Then set SWIGGY_AGENT_SWIGGY_ENV=mock (the default) and the agent talks to it like Swiggy.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from mock_swiggy.scenario import Scenario
from mock_swiggy.server import build_app


def main() -> None:
    parser = argparse.ArgumentParser(prog="mock_swiggy")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--scenario", type=Path, help="YAML fault scenario")
    args = parser.parse_args()
    scenario = Scenario.from_file(args.scenario) if args.scenario else None
    app, world = build_app(seed=args.seed, scenario=scenario)
    print(
        f"mock Swiggy Food on http://{args.host}:{args.port}/food (scenario: {world.scenario.name})"
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
