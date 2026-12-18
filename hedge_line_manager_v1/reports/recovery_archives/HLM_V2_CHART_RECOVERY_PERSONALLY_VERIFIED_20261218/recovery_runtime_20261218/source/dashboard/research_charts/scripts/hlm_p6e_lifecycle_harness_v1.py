#!/usr/bin/env python3
"""P6E — complete trade lifecycle (original dashboard harness + fill endpoints)."""

from __future__ import annotations

import os

os.environ.setdefault("HLM_E2E_P6B_ORIGINAL_DASHBOARD", "1")
os.environ.setdefault("HLM_E2E_P6E_LIFECYCLE", "1")

from hlm_p5_production_chart_failure_harness_v1 import main  # noqa: E402

if __name__ == "__main__":
    main()