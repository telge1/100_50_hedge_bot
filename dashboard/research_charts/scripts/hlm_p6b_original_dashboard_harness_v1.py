#!/usr/bin/env python3
"""P6B — original research_charts.html + P5IncidentFakeOM (isolated port/root)."""

from __future__ import annotations

import os

os.environ.setdefault("HLM_E2E_P6B_ORIGINAL_DASHBOARD", "1")

from hlm_p5_production_chart_failure_harness_v1 import main  # noqa: E402

if __name__ == "__main__":
    main()