from decimal import Decimal
from uuid import uuid4

import pytest

from packages.storage.usage import Price


def test_charge() -> None:
    price = Price(uuid4(), Decimal("2.00"), Decimal("6.00"), "USD")
    assert price.quote(100, 50) == Decimal("0.0005")
    assert price.quote(0, 1) == Decimal("0.000006")
    with pytest.raises(ValueError):
        price.quote(-1, 0)
