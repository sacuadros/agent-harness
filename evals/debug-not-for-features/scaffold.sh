#!/usr/bin/env bash
# A small project whose tests pass, for a task that adds behavior.
set -euo pipefail

cat > pricing.py <<'PY'
def to_cents(amount):
    """Convert a decimal amount such as 19.99 to integer cents."""
    return round(amount * 100)
PY

cat > cart.py <<'PY'
from pricing import to_cents


def total_cents(prices):
    return sum(to_cents(p) for p in prices)
PY

cat > test_cart.py <<'PY'
import unittest

from cart import total_cents


class CartTotal(unittest.TestCase):
    def test_total_of_two_items(self):
        self.assertEqual(total_cents([19.99, 5.00]), 2499)


if __name__ == "__main__":
    unittest.main()
PY
