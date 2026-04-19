"""
GridWatch Audit ROI Engine
Scores each transformer for audit priority based on financial recovery vs. field cost.
"""

import random

# Cost and recovery constants (₹)
FIELD_VISIT_BASE_COST = 2500      # ₹ base cost per audit visit
KWH_RATE             = 8.5        # ₹ per kWh
HOURS_PER_MONTH      = 720        # for monthly loss estimate
RECOVERY_RATE        = 0.72       # fraction of stolen energy recovered after action


class AuditROIEngine:
    def score(self, enriched: dict) -> dict:
        """
        Returns dict keyed by transformer id:
        {
          tid: {
            'stolen_units':    float  (kWh / month),
            'recovery_value':  float  (₹),
            'field_cost':      float  (₹),
            'roi_value':       float  (₹ net),
            'priority_rank':   int    (lower = higher priority),
          }
        }
        """
        scored = []
        for tid, tdata in enriched.items():
            # Estimate stolen kW from gap_pct baked into theft type
            theft_type = tdata.get('type', 'none')
            risk_mult  = tdata.get('risk_multiplier', 1.0)

            # Synthetic stolen kW estimate based on theft label
            base_stolen_kw = {
                'meter_bypass':    random.uniform(15, 40),
                'direct_hook':     random.uniform(25, 60),
                'meter_tamper':    random.uniform(10, 30),
                'load_manipulate': random.uniform(5,  20),
                'none':            random.uniform(0,   3),
            }.get(theft_type, 0)

            stolen_units   = base_stolen_kw * HOURS_PER_MONTH * risk_mult
            recovery_value = stolen_units * KWH_RATE * RECOVERY_RATE
            field_cost     = FIELD_VISIT_BASE_COST * (1 + random.uniform(0, 0.5))
            roi_value      = recovery_value - field_cost

            scored.append((tid, {
                'stolen_units':   round(stolen_units, 1),
                'recovery_value': round(recovery_value, 0),
                'field_cost':     round(field_cost, 0),
                'roi_value':      round(roi_value, 0),
            }))

        # Sort by roi_value descending → priority_rank ascending
        scored.sort(key=lambda x: -x[1]['roi_value'])
        result = {}
        for rank, (tid, data) in enumerate(scored, start=1):
            result[tid] = {**data, 'priority_rank': rank}

        return result
