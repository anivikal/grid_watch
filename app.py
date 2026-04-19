"""
GRIDWATCH: Real-Time Electricity Theft Detection
Main Flask Application — SSE streaming, REST API, anomaly injection
"""

import threading, time, statistics, logging, queue, json, random, math
import os
from flask import Flask, render_template, jsonify, Response, stream_with_context

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'gridwatch-secret-2024'

from models.simulator    import GridSimulator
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

# Injected-anomaly flags: {tid: bool}
injected_flags = {}

# SSE subscriber queues
_sse_clients = []
_sse_lock    = threading.Lock()

tick_counter = 0
latest_payload = {}     # latest SSE payload (for new subscribers)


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
        tid     = t['id']
        exp     = expected.get(tid, {})
        anom    = anomalies.get(tid, {})
        theft   = theft_types.get(tid, {})
        enr     = enriched.get(tid, {})
        roi     = audit_queue.get(tid, {})

        injected = injected_flags.get(tid, False)

        actual_kw   = t['actual_kw']
        expected_kw = exp.get('expected_kw', actual_kw)
        hh_sum      = round(sum(m['reading_kw'] for m in t.get('meters', [])), 2)

        # If anomaly injected override: widen the gap artificially
        if injected:
            actual_kw   = round(actual_kw * 0.55, 2)
            expected_kw = round(expected_kw * 1.0, 2)

        tf_reading  = round(actual_kw, 2)
        diff_kw     = expected_kw - actual_kw
        diff_pct    = round((diff_kw / max(expected_kw, 1)) * 100, 1)
        capacity    = round(t['base_load'] * 1.4, 1)
        load_pct    = round((actual_kw / max(capacity, 1)) * 100, 1)

        prob = anom.get('ensemble_score', 0)
        if injected:
            prob = max(prob, 85)
            diff_pct = max(diff_pct, 35.0)

        status = 'critical' if prob > 70 else 'warning' if prob > 40 else 'normal'

        transformers_out.append({
            'id':               tid,
            'name':             t['name'],
            'lat':              t['lat'],
            'lng':              t['lon'],      # templates use lng not lon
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
            'theft_type':       theft.get('type', 'none'),
            'theft_label':      theft.get('label', '—'),
            'theft_action':     theft.get('action', '—'),
            'theft_icon':       theft.get('icon', '—'),
            'theft_color':      theft.get('color', '#888'),
            'roi_value':        round(roi.get('roi_value', 0), 0),
            'stolen_units':     round(roi.get('stolen_units', 0), 1),
            'recovery_value':   round(roi.get('recovery_value', 0), 0),
            'field_cost':       round(roi.get('field_cost', 0), 0),
            'priority_rank':    roi.get('priority_rank', 99),
            'isolation_score':  round(anom.get('isolation_score', 0), 1),
            'lstm_score':       round(anom.get('lstm_score', 0), 1),
            'zscore':           round(anom.get('zscore', 0), 2),
            'zscore_score':     round(anom.get('zscore_score', 0), 1),
            'peer_score':       round(anom.get('peer_score', 0), 1),
        })

        # Household (meter) records — add synthesised lat/lng around transformer
        for i, m in enumerate(t.get('meters', [])):
            angle = (i / max(len(t.get('meters', [])), 1)) * 2 * math.pi
            radius = 0.003 + random.uniform(0, 0.002)
            hlat = round(t['lat'] + radius * math.sin(angle), 6)
            hlng = round(t['lon'] + radius * math.cos(angle), 6)

            load = m['reading_kw']
            if injected and i == 0:
                load = round(load * 0.35, 2)

            history = [round(load * random.uniform(0.7, 1.3), 2) for _ in range(12)]

            households_out.append({
                'id':             m['id'],
                'name':           f"HH-{m['id']}",
                'lat':            hlat,
                'lng':            hlng,
                'transformer_id': tid,
                'current_load':   round(load, 2),
                'suspicious':     m.get('suspicious', False),
                'status':         m.get('status', 'normal'),
                'history':        history,
            })

    total_consumption = round(sum(h['current_load'] for h in households_out), 2)

    return {
        'tick':              tick_counter,
        'timestamp':         time.strftime('%H:%M:%S'),
        'transformers':      transformers_out,
        'households':        households_out,
        'total_consumption': total_consumption,
    }


# ── Background broadcaster ────────────────────────────────────────────────────

def background_updater():
    global latest_payload
    while True:
        try:
            payload = _build_payload()
            latest_payload = payload
            msg = f"data: {json.dumps(payload)}\n\n"
            with _sse_lock:
                dead = []
                for q in _sse_clients:
                    try:
                        q.put_nowait(msg)
                    except Exception:
                        dead.append(q)
                for d in dead:
                    _sse_clients.remove(d)
            logger.info(f"[GW] tick #{payload['tick']} — {len(_sse_clients)} clients")
        except Exception as e:
            logger.error(f"Updater error: {e}")
        time.sleep(3)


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


# ── SSE endpoint ──────────────────────────────────────────────────────────────

@app.route('/api/stream')
def api_stream():
    q = queue.Queue(maxsize=5)
    with _sse_lock:
        _sse_clients.append(q)
    # Send latest immediately if available
    if latest_payload:
        try:
            q.put_nowait(f"data: {json.dumps(latest_payload)}\n\n")
        except Exception:
            pass

    def generate():
        try:
            while True:
                try:
                    msg = q.get(timeout=30)
                    yield msg
                except queue.Empty:
                    yield ": heartbeat\n\n"
        finally:
            with _sse_lock:
                if q in _sse_clients:
                    _sse_clients.remove(q)

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control':    'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection':       'keep-alive',
        }
    )


# ── Anomaly injection ─────────────────────────────────────────────────────────

@app.route('/api/inject_anomaly/<tid>', methods=['POST'])
def inject_anomaly(tid):
    injected_flags[tid] = not injected_flags.get(tid, False)
    return jsonify({'tid': tid, 'anomaly': injected_flags[tid]})


# ── REST API routes ───────────────────────────────────────────────────────────

@app.route('/api/state')
def api_state():
    return jsonify(latest_payload)

@app.route('/api/stats')
def api_stats():
    tfs = latest_payload.get('transformers', [])
    red_c  = sum(1 for t in tfs if t['status'] == 'critical')
    yel_c  = sum(1 for t in tfs if t['status'] == 'warning')
    return jsonify({
        'total_transformers': len(tfs),
        'critical': red_c,
        'warning':  yel_c,
        'normal':   len(tfs) - red_c - yel_c,
        'total_stolen_units':   round(sum(t['stolen_units'] for t in tfs), 1),
        'total_recovery_value': round(sum(t['recovery_value'] for t in tfs), 0),
        'timestamp': latest_payload.get('timestamp', '--:--:--'),
    })

@app.route('/api/transformers')
def api_transformers():
    return jsonify(latest_payload.get('transformers', []))

@app.route('/api/meters')
def api_meters():
    return jsonify(latest_payload.get('households', []))

@app.route('/api/alerts')
def api_alerts():
    tfs = latest_payload.get('transformers', [])
    alerts = sorted(
        [t for t in tfs if t.get('theft_probability', 0) > 35],
        key=lambda x: -x['theft_probability']
    )
    return jsonify(alerts[:15])

@app.route('/api/audit')
def api_audit():
    tfs = latest_payload.get('transformers', [])
    return jsonify(sorted(tfs, key=lambda x: x['priority_rank'])[:15])


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == '__main__':
    logger.info("🔌 GRIDWATCH initializing...")
    # Warm up first payload
    latest_payload = _build_payload()
    bg = threading.Thread(target=background_updater, daemon=True)
    bg.start()
    logger.info("=" * 52)
    logger.info("  GRIDWATCH → http://localhost:5000")
    logger.info("  /map  /transformers  /meters")
    logger.info("=" * 52)
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
