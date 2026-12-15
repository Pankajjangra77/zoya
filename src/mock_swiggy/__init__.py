"""A local, faithful fake of Swiggy's Food MCP server, for evals and development.

It serves Swiggy's exact live ``tools/list`` (from ``contracts/swiggy/food.tools.json``) and
returns responses shaped like real ones (``contracts/swiggy/shapes/food``) from a synthetic,
seeded world. Scenarios inject faults: HTTP errors, out-of-stock items, price changes, payment
outcomes, lost responses and prompt-injection text. It never imports the agent
(import-linter), so the agent can only reach it over MCP, exactly as it reaches Swiggy.

All data is synthetic (DataClass SYNTHETIC). Restaurant names are fictional.
"""
