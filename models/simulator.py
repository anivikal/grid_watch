"""
GridWatch Simulator
Generates realistic synthetic grid data for a city (transformers + smart meters).
"""

import random
import math
import time

ZONES = [
    {'zone': 'Industrial North',   'lat': 12.978, 'lon': 77.608, 'income_band': 'High',   'base_load': 420},
    {'zone': 'Commercial Central', 'lat': 12.971, 'lon': 77.594, 'income_band': 'High',   'base_load': 320},
    {'zone': 'Residential East',   'lat': 12.965, 'lon': 77.620, 'income_band': 'Medium', 'base_load': 180},
    {'zone': 'Residential West',   'lat': 12.968, 'lon': 77.572, 'income_band': 'Medium', 'base_load': 160},
    {'zone': 'Urban Slum South',   'lat': 12.950, 'lon': 77.598, 'income_band': 'Low',    'base_load': 90},
    {'zone': 'Mixed Use NW',       'lat': 12.980, 'lon': 77.578, 'income_band': 'Medium', 'base_load': 200},
]

THEFT_PROFILES = [
    {'type': 'meter_bypass',    'label': 'Meter Bypass',        'action': 'Field inspection + meter seal', 'icon': '⚡', 'color': '#ef4444', 'rate': 0.15},
    {'type': 'direct_hook',     'label': 'Direct Line Hook',    'action': 'Emergency field disconnect',    'icon': '🪝', 'color': '#f97316', 'rate': 0.10},
    {'type': 'meter_tamper',    'label': 'Meter Tampering',     'action': 'Forensic meter analysis',       'icon': '🔧', 'color': '#eab308', 'rate': 0.12},
    {'type': 'load_manipulate', 'label': 'Load Manipulation',   'action': 'Smart meter firmware audit',    'icon': '📊', 'color': '#a855f7', 'rate': 0.08},
    {'type': 'none',            'label': 'Normal',               'action': 'Monitor',                       'icon': '✅', 'color': '#22c55e', 'rate': 0.55},
]


def _pick_theft_profile():
    r = random.random()
    cum = 0
    for p in THEFT_PROFILES:
        cum += p['rate']
        if r < cum:
            return p
    return THEFT_PROFILES[-1]


class GridSimulator:
    def __init__(self, n_transformers: int = 20):
        self.transformers = []
        self.n_transformers = n_transformers
        self._init_transformers()

    def _init_transformers(self):
        for i in range(self.n_transformers):
            zone_def = ZONES[i % len(ZONES)]
            theft = _pick_theft_profile()
            lat_jitter = random.uniform(-0.015, 0.015)
            lon_jitter = random.uniform(-0.015, 0.015)
            self.transformers.append({
                'id':           f'T{i+1:03d}',
                'name':         f'TRF-{zone_def["zone"][:3].upper()}-{i+1:03d}',
                'lat':          round(zone_def['lat'] + lat_jitter, 5),
                'lon':          round(zone_def['lon'] + lon_jitter, 5),
                'zone':         zone_def['zone'],
                'income_band':  zone_def['income_band'],
                'base_load':    zone_def['base_load'] + random.randint(-30, 30),
                'theft_profile': theft,
                'history':      [],
            })

    def tick(self) -> list:
        """Advance simulation by one tick; return updated transformer list."""
        hour = int(time.strftime('%H'))
        # Demand curve multiplier (peak at 19h, trough at 3h)
        demand_factor = 0.5 + 0.5 * math.sin(math.pi * (hour - 3) / 18)

        for t in self.transformers:
            profile = t['theft_profile']
            expected_kw = t['base_load'] * demand_factor

            if profile['type'] == 'none':
                noise = random.gauss(0, 0.04) * expected_kw
                actual_kw = max(expected_kw + noise, 5)
            else:
                # Stolen amount: 15-45 % depending on profile
                steal_pct = random.uniform(0.15, 0.45)
                noise = random.gauss(0, 0.05) * expected_kw
                actual_kw = max(expected_kw * (1 - steal_pct) + noise, 5)

            t['expected_kw'] = round(expected_kw, 2)
            t['actual_kw']   = round(actual_kw, 2)
            t['meters']      = self._gen_meters(t, expected_kw, profile)

            # Rolling 24-point history
            t['history'].append({
                'time':     time.strftime('%H:%M'),
                'expected': round(expected_kw, 2),
                'actual':   round(actual_kw, 2),
            })
            if len(t['history']) > 24:
                t['history'].pop(0)

        return self.transformers

    def _gen_meters(self, transformer, expected_kw, theft_profile):
        """Generate 5-8 smart meter records under this transformer."""
        meters = []
        n = random.randint(5, 8)
        for j in range(n):
            share = expected_kw / n
            if theft_profile['type'] != 'none' and j == 0:
                suspicious = True
                reading = round(share * random.uniform(0.3, 0.6), 2)
            else:
                suspicious = False
                reading = round(share * random.uniform(0.85, 1.15), 2)
            meters.append({
                'id':         f'{transformer["id"]}-M{j+1:02d}',
                'reading_kw': reading,
                'suspicious': suspicious,
                'status':     'alert' if suspicious else 'normal',
            })
        return meters
