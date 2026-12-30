"""Illustrative same-quote costs on verified v1 packets. No orders or fill assumptions."""

from collections import Counter
from fractions import Fraction
import math
from statistics import median


CAPITAL = 2000
ALLOCATION = Fraction(95, 100)
BUFFER = Fraction(2, 10000)
STRESS_RATE = Fraction(2, 10000)


def _positive(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("invalid_quote_cost_input")
    return Fraction(str(value))


def _range(values):
    if not values:
        return None
    return {"min": float(min(values)), "median": float(median(values)), "max": float(max(values))}


def quote_costs(records, config):
    """Size at the buffered ceiling, assuming sufficient cash, then price two scenarios."""
    if (config["symbol"] != "SPY" or config["capital"] != CAPITAL
            or _positive(config["allocation"]) != ALLOCATION
            or _positive(config["entry_limit_buffer_bps"]) != 10000 * BUFFER):
        raise ValueError("unexpected_v1_sizing")

    counts = Counter()
    allocations, spread, overlay, at_ask, at_limit = [], [], [], [], []
    for record in records:
        context = record["context"]
        if record["status"] != "completed" or context["position_qty"] != 0:
            continue
        nav = _positive(context["sleeve_nav"])
        bid, ask = (_positive(context["quote"][key]) for key in ("bp", "ap"))
        if bid > ask:
            raise ValueError("crossed_quote")

        # Exact decimal inputs avoid rounding a cent boundary in the wrong direction.
        limit = Fraction(math.ceil(ask * (1 + BUFFER) * 100), 100)
        budget = max(0, min(CAPITAL, nav) * ALLOCATION - 1)
        qty = budget // limit
        counts[qty] += 1
        if not qty:
            continue

        allocations.append(qty * limit * 100 / CAPITAL)
        commission = max(Fraction(40, 100), Fraction(35, 10000) * qty)
        scale = Fraction(10000, CAPITAL)
        spread.append(qty * (ask - bid) * scale)
        overlay.append((2 * commission + STRESS_RATE * qty * (ask + bid)) * scale)
        at_ask.append(spread[-1] + overlay[-1])
        at_limit.append(at_ask[-1] + qty * (limit - ask) * (1 + STRESS_RATE) * scale)

    return {
        "completed_flat": sum(counts.values()),
        "whole_shares": {str(q): counts[q] for q in sorted(counts)},
        "sized_packets": len(allocations),
        "capital_usd": CAPITAL,
        "allocation_at_limit_pct": _range(allocations),
        "spread_bps": _range(spread),
        "ask_overlay_bps": _range(overlay),
        "ask_to_bid_bps": _range(at_ask),
        "limit_to_bid_bps": _range(at_limit),
        "limits": "Hypothetical same-quote costs per USD 2,000 for positive sizes only. "
                  "Assumes available cash and ignores entry gates. No fills or returns.",
    }
