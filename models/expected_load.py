"""
GridWatch Expected Load Calculator
Uses historical rolling average + time-of-day correction to compute expected kW.
"""

import math
import time
from collections import defaultdict


class ExpectedLoadCalculator:
    def __init__(self, window: int = 12):
        """
        Args:
            window: Number of historic data points to use for rolling mean.
        """
        self.window = window
        self._history: dict[str, list[float]] = defaultdict(list)

    def calculate(self, raw_data: dict) -> dict:
        """
        Returns a dict keyed by transformer id:
            { tid: { 'expected_kw': float, 'gap_pct': float } }
        """
        hour = int(time.strftime('%H'))
        # Sinusoidal demand factor (matches simulator)
        demand_factor = 0.5 + 0.5 * math.sin(math.pi * (hour - 3) / 18)

        result = {}
        for t in raw_data['transformers']:
            tid = t['id']
            base = t.get('base_load', t.get('expected_kw', t['actual_kw']))

            # Rolling history of actuals for baseline
            hist = t.get('history', [])
            if hist:
                recent_actuals = [pt['actual'] for pt in hist[-self.window:]]
                rolling_mean = sum(recent_actuals) / len(recent_actuals)
                # Blend simulator base + rolling mean
                expected_kw = (base * demand_factor * 0.6 + rolling_mean * 0.4)
            else:
                expected_kw = base * demand_factor

            actual_kw = t['actual_kw']
            gap_kw  = expected_kw - actual_kw
            gap_pct = (gap_kw / max(expected_kw, 1)) * 100

            result[tid] = {
                'expected_kw': round(expected_kw, 2),
                'gap_kw':      round(gap_kw, 2),
                'gap_pct':     round(gap_pct, 1),
            }

        return result
