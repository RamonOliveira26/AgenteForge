"""Monthly planning with explicit quantities, units and missing rates."""

import argparse
import json
import re
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Any

UNITS = {
    "compute": "instance_hour",
    "postgres": "instance_hour",
    "redis": "instance_hour",
    "storage": "GiB_month",
    "backups": "GiB_month",
    "egress": "GiB",
    "monitoring": "month",
    "input": "million_tokens",
    "output": "million_tokens",
    "energy": "kWh",
}


def number(raw: Any) -> Decimal:
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,12})?", raw):
        raise ValueError("Use decimal strings")
    value = Decimal(raw)
    if not value.is_finite() or not Decimal(0) <= value <= Decimal(10) ** 15:
        raise ValueError("Invalid quantity or price")
    return value


def estimate(data: dict[str, Any]) -> dict[str, Any]:
    if set(data) != {"currency", "items"} or data["currency"] not in ("BRL", "USD", "EUR"):
        raise ValueError("One billing currency required")
    items = data["items"]
    if not isinstance(items, dict) or set(items) != set(UNITS):
        raise ValueError("Complete monthly inventory required")
    with localcontext() as ctx:
        ctx.prec = 72
        missing = []
        amounts: dict[str, str | None] = {}
        subtotal = Decimal(0)
        for key, unit in UNITS.items():
            item = items[key]
            if (
                not isinstance(item, dict)
                or set(item) != {"unit", "quantity", "rate"}
                or item["unit"] != unit
            ):
                raise ValueError("Unexpected billing unit")
            quantity = number(item["quantity"])
            if item["rate"] is None and quantity != 0:
                missing.append(key)
                amounts[key] = None
                continue
            amount = quantity * (number(item["rate"]) if item["rate"] is not None else Decimal(0))
            amounts[key] = format(amount, "f")
            subtotal += amount
        return {
            "currency": data["currency"],
            "period": "month",
            "lines": amounts,
            "known_subtotal": format(subtotal, ".2f"),
            "unknown": missing,
            "total": None if missing else format(subtotal, ".2f"),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    try:
        report = estimate(json.loads(parser.parse_args().file.read_bytes()))
    except (ValueError, KeyError, TypeError, InvalidOperation, OSError):
        parser.error("Invalid monthly inventory")
    print(json.dumps(report, indent=2))
