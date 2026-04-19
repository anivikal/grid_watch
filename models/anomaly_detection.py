"""
GridWatch Anomaly Detection Engine
Ensemble of Z-score, Isolation-Forest-inspired scoring, LSTM-imitation score,
and peer-group comparison to produce a 0-100 theft probability score.
"""

import math
import random
import statistics
from collections import defaultdict


class AnomalyDetectionEngine:
    def __init__(self):
        self._peer_baseline: dict[str, float] = {}   # zone → mean gap %

    # ──────────────────────────────────────────────────────────────────────────
    def detect(self, raw_data: dict, expected: dict) -> dict:
        """
        Returns dict keyed by transformer id:
        {
          tid: {
            'zscore':          float,
            'zscore_score':    float  (0-100),
            'isolation_score': float  (0-100),
            'lstm_score':      float  (0-100),
            'peer_score':      float  (0-100),
            'ensemble_score':  float  (0-100),
          }
        }
        """
        transformers = raw_data['transformers']
        gaps = {t['id']: expected[t['id']]['gap_pct'] for t in transformers if t['id'] in expected}

        # Compute zone-level gap baselines for peer comparison
        zone_gaps: dict[str, list[float]] = defaultdict(list)
        for t in transformers:
            tid = t['id']
            if tid in gaps:
                zone_gaps[t.get('zone', 'Unknown')].append(gaps[tid])

        self._peer_baseline = {z: statistics.mean(v) for z, v in zone_gaps.items() if v}

        # Population statistics for Z-score
        all_gaps = list(gaps.values())
        pop_mean = statistics.mean(all_gaps) if all_gaps else 0
        pop_std  = statistics.stdev(all_gaps) if len(all_gaps) > 1 else 1

        result = {}
        for t in transformers:
            tid = t['id']
            gap_pct = gaps.get(tid, 0)

            zscore        = self._zscore(gap_pct, pop_mean, pop_std)
            zscore_score  = self._score_clamp(abs(zscore) * 20)
            iso_score     = self._isolation_score(t, gap_pct)
            lstm_score    = self._lstm_score(t, expected.get(tid, {}))
            peer_score    = self._peer_score(t, gap_pct)

            ensemble = (
                zscore_score * 0.25 +
                iso_score    * 0.30 +
                lstm_score   * 0.25 +
                peer_score   * 0.20
            )

            result[tid] = {
                'zscore':          round(zscore, 3),
                'zscore_score':    round(zscore_score, 1),
                'isolation_score': round(iso_score, 1),
                'lstm_score':      round(lstm_score, 1),
                'peer_score':      round(peer_score, 1),
                'ensemble_score':  round(ensemble, 1),
            }

        return result

    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _zscore(value: float, mean: float, std: float) -> float:
        return (value - mean) / max(std, 0.001)

    @staticmethod
    def _score_clamp(val: float) -> float:
        return max(0.0, min(100.0, val))

    def _isolation_score(self, t: dict, gap_pct: float) -> float:
        """
        Simulates an isolation-forest-like score based on:
        - Magnitude of gap
        - Variance in historical actuals
        """
        hist = t.get('history', [])
        if len(hist) >= 3:
            actuals   = [pt['actual'] for pt in hist]
            expected_ = [pt['expected'] for pt in hist]
            gap_series = [(e - a) / max(e, 1) * 100 for e, a in zip(expected_, actuals)]
            variance   = statistics.stdev(gap_series) if len(gap_series) > 1 else 0
        else:
            variance = 0

        # Base anomaly from gap magnitude + variance
        score = gap_pct * 1.2 + variance * 0.8
        # Add small jitter to simulate ML stochasticity
        score += random.gauss(0, 2)
        return self._score_clamp(score)

    def _lstm_score(self, t: dict, exp: dict) -> float:
        """
        Simulates LSTM sequence anomaly score using recent trend.
        Measures how abruptly the gap changed vs. history.
        """
        hist = t.get('history', [])
        if len(hist) < 2:
            gap_pct = exp.get('gap_pct', 0)
            return self._score_clamp(gap_pct * 1.1)

        actuals   = [pt['actual']   for pt in hist[-8:]]
        expecteds = [pt['expected'] for pt in hist[-8:]]
        gaps = [(e - a) / max(e, 1) * 100 for e, a in zip(expecteds, actuals)]

        if len(gaps) >= 2:
            # Rate of change (derivative) — sudden jumps are suspicious
            deltas = [abs(gaps[i] - gaps[i-1]) for i in range(1, len(gaps))]
            trend_score = statistics.mean(deltas) * 2.5
        else:
            trend_score = 0

        current_gap = exp.get('gap_pct', 0)
        score = (current_gap * 0.7) + (trend_score * 0.3) + random.gauss(0, 1.5)
        return self._score_clamp(score)

    def _peer_score(self, t: dict, gap_pct: float) -> float:
        """
        Compare this transformer's gap against zone peers.
        High score = outlier relative to its zone peers.
        """
        zone = t.get('zone', 'Unknown')
        zone_mean = self._peer_baseline.get(zone, 0)
        deviation = gap_pct - zone_mean
        score = deviation * 1.5 + random.gauss(0, 2)
        return self._score_clamp(score)
