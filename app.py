"""
GRIDWATCH: Real-Time Electricity Theft Detection
Flask Application — SSE streaming, REST API, anomaly injection
Render free tier compatible (gthread + pull-based SSE)
"""

import threading, time, statistics, logging, json, random, math, os
from flask import Flask, render_template, jsonify, Response, stream_with_context

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'gridwatch-secret-2024'

from models.simulator         import GridSimulator
from models.data_ingestion    import DataIngestionLayer
from models.expected_load     import ExpectedLoadCalculator
from models.anomaly_detection import AnomalyDetectionEngine
from models.theft_classifier  import TheftFingerprintClassifier
from models.socioeconomic     import SocioeconomicOverlay
from models.audit_roi         import AuditROIEngine

simulator        = GridSimulator()
ingestion        = DataIngestionLayer(simulator)
expected_load    = ExpectedLoadCalculator()
anomaly_engine   = AnomalyDetectionEngine()
theft_classifier = TheftFingerprintClassifier()
socioeconomic    = SocioeconomicOverlay()
audit_roi        = AuditROIEngine()

injected_flags = {}   # {tid: bool}
tick_counter   = 0
latest_payload = {}


# ── Forensic 24h synthetic profile ───────────────────────────────────────────

def _gen_forensic_24h(tf, theft_type):
    """Generate a characteristic 24-hour demand + theft profile per theft type."""
    base  = tf.get('base_load', 180)
    hours = list(range(24))
    times = [f"{h:02d}:00" for h in hours]
    demand = [base * (0.45 + 0.55 * math.sin(math.pi * max(0, h - 3) / 18))
              for h in hours]

    if theft_type == 'meter_bypass':
        # Suspicious flat consumption at 2–5am while meter is bypassed
        actual = []
        for h, e in zip(hours, demand):
            if 2 <= h <= 5:
                actual.append(round(e * random.uniform(0.60, 0.80), 1))
            else:
                actual.append(round(e * random.uniform(0.52, 0.70), 1))

    elif theft_type == 'direct_hook':
        # Constant large gap all day — direct wire tapped
        actual = [round(e * random.uniform(0.38, 0.52), 1) for e in demand]

    elif theft_type == 'meter_tamper':
        # Unnaturally smooth curve — tampered meter reports smooth low value
        factor = 0.70
        actual = [max(0, round(e * factor + random.gauss(0, 0.8), 1)) for e in demand]

    elif theft_type == 'load_manipulate':
        # Gap wider during peak commercial hours
        actual = []
        for h, e in zip(hours, demand):
            if 9 <= h <= 21:
                actual.append(round(e * random.uniform(0.48, 0.62), 1))
            else:
                actual.append(round(e * random.uniform(0.82, 0.96), 1))

    else:
        # Normal — minor noise only
        actual = [round(e * random.uniform(0.92, 1.08), 1) for e in demand]

    return times, [round(e, 1) for e in demand], actual


# ── Build SSE payload ─────────────────────────────────────────────────────────

def _build_payload() -> dict:
    global tick_counter
    tick_counter += 1

    raw_data    = ingestion.ingest()
    expected    = expected_load.calculate(raw_data)
    anomalies   = anomaly_engine.detect(raw_data, expected)
    theft_types = theft_classifier.classify(anomalies, raw_data)
    enriched    = socioeconomic.enrich(theft_types)
    audit_queue = audit_roi.score(enriched)

    transformers_out = []
    households_out   = []

    for t in raw_data['transformers']:
        tid   = t['id']
        exp   = expected.get(tid, {})
        anom  = anomalies.get(tid, {})
        theft = theft_types.get(tid, {})
        enr   = enriched.get(tid, {})
        roi   = audit_queue.get(tid, {})

        injected    = injected_flags.get(tid, False)
        actual_kw   = t['actual_kw']
        expected_kw = exp.get('expected_kw', actual_kw)
        hh_sum      = round(sum(m['reading_kw'] for m in t.get('meters', [])), 2)

        if injected:
            actual_kw   = round(actual_kw * 0.55, 2)

        tf_reading = round(actual_kw, 2)
        diff_kw    = expected_kw - actual_kw
        diff_pct   = round((diff_kw / max(expected_kw, 1)) * 100, 1)
        capacity   = round(t['base_load'] * 1.4, 1)
        load_pct   = round((actual_kw / max(capacity, 1)) * 100, 1)

        prob = anom.get('ensemble_score', 0)
        if injected:
            prob     = max(prob, 85)
            diff_pct = max(diff_pct, 35.0)

        status = 'critical' if prob > 70 else 'warning' if prob > 40 else 'normal'

        transformers_out.append({
            'id':               tid,
            'name':             t['name'],
            'lat':              t['lat'],
            'lng':              t['lon'],
            'zone':             enr.get('zone', t.get('zone', 'Unknown')),
            'income_band':      enr.get('income_band', '—'),
            'response_flag':    enr.get('response_flag', '—'),
            'status':           status,
            'capacity':         capacity,
            'tf_reading':       tf_reading,
            'hh_sum':           hh_sum,
            'diff_pct':         diff_pct,
            'load_pct':         load_pct,
            'household_count':  len(t.get('meters', [])),
            'anomaly_injected': injected,
            'theft_probability': round(prob, 1),
            'theft_type':       theft.get('type',   'none'),
            'theft_label':      theft.get('label',  '—'),
            'theft_action':     theft.get('action', '—'),
            'theft_icon':       theft.get('icon',   '—'),
            'theft_color':      theft.get('color',  '#888'),
            'roi_value':        round(roi.get('roi_value',      0), 0),
            'stolen_units':     round(roi.get('stolen_units',   0), 1),
            'recovery_value':   round(roi.get('recovery_value', 0), 0),
            'field_cost':       round(roi.get('field_cost',     0), 0),
            'priority_rank':    roi.get('priority_rank', 99),
            'isolation_score':  round(anom.get('isolation_score', 0), 1),
            'lstm_score':       round(anom.get('lstm_score',       0), 1),
            'zscore':           round(anom.get('zscore',           0), 2),
            'zscore_score':     round(anom.get('zscore_score',     0), 1),
            'peer_score':       round(anom.get('peer_score',       0), 1),
        })

        # Meter (household) records with synthesised lat/lng
        for i, m in enumerate(t.get('meters', [])):
            angle  = (i / max(len(t.get('meters', [])), 1)) * 2 * math.pi
            radius = 0.003 + random.uniform(0, 0.002)
            hlat   = round(t['lat'] + radius * math.sin(angle), 6)
            hlng   = round(t['lon'] + radius * math.cos(angle), 6)
            load   = m['reading_kw']
            if injected and i == 0:
                load = round(load * 0.35, 2)
            households_out.append({
                'id':             m['id'],
                'name':           f"HH-{m['id']}",
                'lat':            hlat,
                'lng':            hlng,
                'transformer_id': tid,
                'current_load':   round(load, 2),
                'suspicious':     m.get('suspicious', False),
                'status':         m.get('status', 'normal'),
                'history':        [round(load * random.uniform(0.7, 1.3), 2) for _ in range(12)],
            })

    return {
        'tick':              tick_counter,
        'timestamp':         time.strftime('%H:%M:%S'),
        'transformers':      transformers_out,
        'households':        households_out,
        'total_consumption': round(sum(h['current_load'] for h in households_out), 2),
    }


# ── Background broadcaster ────────────────────────────────────────────────────

def _background_updater():
    global latest_payload
    while True:
        try:
            latest_payload = _build_payload()
            logger.info(f"[GW] tick #{latest_payload['tick']}")
        except Exception as e:
            logger.error(f"Updater error: {e}")
        time.sleep(3)


# Warm-up: build first payload synchronously so no client ever sees empty state
latest_payload = _build_payload()

# Start background thread at module level — works with both gunicorn and python app.py
_bg_thread = threading.Thread(target=_background_updater, daemon=True)
_bg_thread.start()


# ── Page routes ───────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return render_template('map.html')

@app.route('/map')
def map_dashboard():
    return render_template('map.html')

@app.route('/meters')
def meters_dashboard():
    return render_template('meters.html')

@app.route('/transformers')
def transformers_dashboard():
    return render_template('transformers.html')

@app.route('/audit')
def audit_dashboard():
    return render_template('audit.html')

@app.route('/forensic/<tid>')
def forensic_page(tid):
    return render_template('forensic.html', tid=tid)


# ── SSE — pull-based, gthread-compatible ──────────────────────────────────────

@app.route('/api/stream')
def api_stream():
    def generate():
        last_tick = -1
        while True:
            current_tick = latest_payload.get('tick', 0)
            if current_tick != last_tick and current_tick > 0:
                last_tick = current_tick
                yield f"data: {json.dumps(latest_payload)}\n\n"
            else:
                yield ": heartbeat\n\n"
            time.sleep(1)

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control':     'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection':        'keep-alive',
        }
    )


# ── Anomaly injection ─────────────────────────────────────────────────────────

@app.route('/api/inject_anomaly/<tid>', methods=['POST'])
def inject_anomaly(tid):
    injected_flags[tid] = not injected_flags.get(tid, False)
    return jsonify({'tid': tid, 'anomaly': injected_flags[tid]})


# ── Forensic API ──────────────────────────────────────────────────────────────

@app.route('/api/forensic/<tid>')
def api_forensic(tid):
    tf_live = next(
        (t for t in latest_payload.get('transformers', []) if t['id'] == tid), None
    )
    if not tf_live:
        return jsonify({'error': 'Not found'}), 404

    tf_raw     = next((t for t in simulator.transformers if t['id'] == tid), None)
    theft_type = tf_live.get('theft_type', 'none')

    # Use real sim history once mature enough; else synthesise a full 24-hour profile
    if tf_raw and len(tf_raw.get('history', [])) >= 12:
        hist         = tf_raw['history'][-24:]
        times        = [h['time']     for h in hist]
        expected_ser = [h['expected'] for h in hist]
        actual_ser   = [h['actual']   for h in hist]
    else:
        times, expected_ser, actual_ser = _gen_forensic_24h(tf_raw or {}, theft_type)

    gap_ser     = [round(e - a, 1) for e, a in zip(expected_ser, actual_ser)]
    gap_pct_ser = [round((g / max(e, 1)) * 100, 1) for g, e in zip(gap_ser, expected_ser)]

    try:
        night_gaps = [g for lbl, g in zip(times, gap_pct_ser)
                      if 0 <= int(lbl.split(':')[0]) <= 5]
        day_gaps   = [g for lbl, g in zip(times, gap_pct_ser)
                      if 8 <= int(lbl.split(':')[0]) <= 21]
    except Exception:
        night_gaps, day_gaps = [], []

    meters = []
    if tf_raw:
        for m in tf_raw.get('meters', []):
            meters.append({
                'id':         m['id'],
                'reading_kw': m['reading_kw'],
                'suspicious': m['suspicious'],
                'status':     m['status'],
            })

    return jsonify({
        **tf_live,
        'times':           times,
        'expected_series': expected_ser,
        'actual_series':   actual_ser,
        'gap_series':      gap_ser,
        'gap_pct_series':  gap_pct_ser,
        'night_mean_gap':  round(statistics.mean(night_gaps), 1) if night_gaps else 0,
        'day_mean_gap':    round(statistics.mean(day_gaps),   1) if day_gaps   else 0,
        'peak_gap':        round(max(gap_pct_ser, key=abs),   1) if gap_pct_ser else 0,
        'meters':          meters,
    })


# ── REST API ──────────────────────────────────────────────────────────────────

@app.route('/api/state')
def api_state():
    return jsonify(latest_payload)

@app.route('/api/stats')
def api_stats():
    tfs   = latest_payload.get('transformers', [])
    red_c = sum(1 for t in tfs if t['status'] == 'critical')
    yel_c = sum(1 for t in tfs if t['status'] == 'warning')
    return jsonify({
        'total_transformers':   len(tfs),
        'critical':             red_c,
        'warning':              yel_c,
        'normal':               len(tfs) - red_c - yel_c,
        'total_stolen_units':   round(sum(t['stolen_units']   for t in tfs), 1),
        'total_recovery_value': round(sum(t['recovery_value'] for t in tfs), 0),
        'timestamp':            latest_payload.get('timestamp', '--:--:--'),
    })

@app.route('/api/transformers')
def api_transformers():
    return jsonify(latest_payload.get('transformers', []))

@app.route('/api/meters')
def api_meters():
    return jsonify(latest_payload.get('households', []))

@app.route('/api/alerts')
def api_alerts():
    tfs    = latest_payload.get('transformers', [])
    alerts = sorted(
        [t for t in tfs if t.get('theft_probability', 0) > 35],
        key=lambda x: -x['theft_probability']
    )
    return jsonify(alerts[:15])

@app.route('/api/audit')
def api_audit():
    tfs = latest_payload.get('transformers', [])
    return jsonify(sorted(tfs, key=lambda x: x['priority_rank'])[:20])


# ── Entry point (local dev) ───────────────────────────────────────────────────

if __name__ == '__main__':
    PORT = int(os.environ.get('PORT', 5000))
    logger.info("=" * 56)
    logger.info(f"  GRIDWATCH → http://localhost:{PORT}")
    logger.info(f"  /map  /transformers  /meters  /audit  /forensic/<tid>")
    logger.info("=" * 56)
    app.run(host='0.0.0.0', port=PORT, debug=False, threaded=True)
