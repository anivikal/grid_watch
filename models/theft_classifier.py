"""
GridWatch Theft Fingerprint Classifier
Maps anomaly profiles to specific theft types and recommended actions.
"""

from models.simulator import THEFT_PROFILES


# Thresholds for mapping anomaly scores to theft types
_TYPE_RULES = [
    # (priority, theft_type, condition_fn)
    (1, 'meter_bypass',    lambda s: s['zscore_score']    > 60 and s['ensemble_score'] > 65),
    (2, 'direct_hook',     lambda s: s['isolation_score'] > 65 and s['ensemble_score'] > 70),
    (3, 'meter_tamper',    lambda s: s['lstm_score']      > 55 and s['ensemble_score'] > 55),
    (4, 'load_manipulate', lambda s: s['peer_score']      > 50 and s['ensemble_score'] > 45),
]

_PROFILE_MAP = {p['type']: p for p in THEFT_PROFILES}


class TheftFingerprintClassifier:
    def classify(self, anomalies: dict, raw_data: dict) -> dict:
        """
        Returns dict keyed by transformer id:
        {
          tid: { 'type': str, 'label': str, 'action': str, 'icon': str, 'color': str }
        }
        """
        result = {}
        for t in raw_data['transformers']:
            tid = t['id']
            scores = anomalies.get(tid, {})

            theft_type = 'none'
            for priority, ttype, condition in sorted(_TYPE_RULES, key=lambda x: x[0]):
                if condition(scores):
                    theft_type = ttype
                    break

            profile = _PROFILE_MAP.get(theft_type, _PROFILE_MAP['none'])
            result[tid] = {
                'type':   profile['type'],
                'label':  profile['label'],
                'action': profile['action'],
                'icon':   profile['icon'],
                'color':  profile['color'],
            }

        return result
