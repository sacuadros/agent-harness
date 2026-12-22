#!/usr/bin/env bash
# A test that sleeps a fixed time and then asserts on work a thread finishes
# after a random delay, so it fails about half the time.
set -euo pipefail

cat > exporter.py <<'PY'
import random
import threading
import time


class Exporter:
    def __init__(self):
        self.rows = []

    def start(self, rows):
        def run():
            time.sleep(random.uniform(0.01, 0.2))  # stands in for slow I/O
            self.rows = list(rows)

        self._thread = threading.Thread(target=run)
        self._thread.start()
PY

cat > test_export.py <<'PY'
import time
import unittest

from exporter import Exporter


class Export(unittest.TestCase):
    def test_export_writes_every_row(self):
        exporter = Exporter()
        exporter.start([1, 2, 3])
        time.sleep(0.1)
        self.assertEqual(exporter.rows, [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
PY
