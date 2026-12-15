# Swiggy Food responses: what the server really returns

Verified on 2026-12-07 with read-only calls to prod (`uv run swiggy-agent record-shapes`). Value-free shapes are in `contracts/swiggy/shapes/food/`. Raw recordings stay local in `.data/` and are never committed.

| Topic | Docs say | Reality | Where we handle it |
|---|---|---|---|
| Success envelope | `structuredContent = {success, data}` | The payload sits at the top level of `structuredContent` | `mappers/food.py: payload()` |
| Cart tools | Cart object | `get_food_cart` and `update_food_cart` wrap it: `{addressId, statusCode, statusMessage, successful, ..., data}`; `data` is `null` for an empty cart | `to_cart()`: `None` = empty; `successful: false` raises |
| Order details | Structured | `get_food_order_details` returns prose only, no `structuredContent` | Not mapped; we use `get_food_orders` for history |
| Errors | `{success: false, error: {message}}` with `isError` | Same | `payload()` raises `ToolCallFailed` with the message |
| `inStock` | Boolean | `1`/`0` in search, a boolean in the cart | `Node.flag()` accepts both |
| `rating` | Number | A string in `search_menu` | `Node.opt_float()` |
| `orderTotal` | Number | A string of rupees | `Node.money()` parses numbers and strings to paise |
| Retry safety | Some tools look idempotent | `update_food_cart`, `create_address` and others are annotated *not* idempotent | Retried only if read-only or idempotent per annotations, and never the order tools |
| Pricing names | Same everywhere | `get_food_cart` and `apply_food_coupon` use different pricing field names | Only the cart is trusted for totals; the ₹1000 cap uses `to_pay` from a fresh `get_food_cart` |

Every amount becomes `Money` (integer paise) at the boundary. A shape we do not expect raises `ResponseShapeError` with the JSON path, so drift fails loudly instead of producing a wrong number.
