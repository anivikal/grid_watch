"""
GridWatch Socioeconomic Overlay
Enriches transformer data with income-band context and field-response flags.
"""


# Socioeconomic response matrix
_RESPONSE_FLAGS = {
    'High':   {'response_flag': 'Priority Commercial',  'risk_multiplier': 1.2},
    'Medium': {'response_flag': 'Standard Residential', 'risk_multiplier': 1.0},
    'Low':    {'response_flag': 'Sensitive — Community First', 'risk_multiplier': 0.8},
}

_ZONE_INCOME = {
    'Industrial North':   'High',
    'Commercial Central': 'High',
    'Residential East':   'Medium',
    'Residential West':   'Medium',
    'Urban Slum South':   'Low',
    'Mixed Use NW':       'Medium',
}


class SocioeconomicOverlay:
    def enrich(self, theft_types: dict) -> dict:
        """
        Returns dict keyed by transformer id with socioeconomic metadata added.
        Input theft_types comes from TheftFingerprintClassifier.classify().
        """
        result = {}
        for tid, tdata in theft_types.items():
            # Zone / income band might be embedded in the transformer dict — extract if present
            zone        = tdata.get('zone', 'Unknown')
            income_band = tdata.get('income_band', _ZONE_INCOME.get(zone, 'Medium'))
            flags       = _RESPONSE_FLAGS.get(income_band, _RESPONSE_FLAGS['Medium'])

            result[tid] = {
                **tdata,
                'zone':             zone,
                'income_band':      income_band,
                'response_flag':    flags['response_flag'],
                'risk_multiplier':  flags['risk_multiplier'],
            }

        return result
