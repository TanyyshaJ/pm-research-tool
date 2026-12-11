"""Turn an industry scan into the intake option chips."""

from __future__ import annotations

from typing import Any

from app.tiers import TIERS

ANGLES = [
    {"id": "building_product", "label": "Building a product here"},
    {"id": "evaluating_entry", "label": "Evaluating entry"},
    {"id": "competitive_review", "label": "Competitive review"},
    {"id": "investor_prep", "label": "Investor or board prep"},
]
CUSTOMER_SIZES = ["SMB", "Mid-market", "Enterprise"]
REGIONS = ["Global", "North America", "Europe", "APAC", "India", "LATAM"]


def to_options(scan: dict[str, Any]) -> dict[str, Any]:
    return {
        **scan,
        "angles": ANGLES,
        "customer_sizes": CUSTOMER_SIZES,
        "regions": REGIONS,
        "depths": [
            {"id": t.name, "label": t.label, "hint": f"{t.minutes} min, up to {t.max_competitors} competitors"}
            for t in TIERS.values()
        ],
    }
