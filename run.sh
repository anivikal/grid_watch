#!/bin/bash
echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║         GridWatch — Electricity Theft Detection              ║"
echo "╠══════════════════════════════════════════════════════════════╣"
echo "║  Smart Meters  →  http://localhost:5000/meters               ║"
echo "║  Transformers  →  http://localhost:5000/transformers         ║"
echo "║  Live Map      →  http://localhost:5000/map                  ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

# Prefer conda/miniconda Python which has packages installed
PYTHON=""
for candidate in \
    /usr/local/Caskroom/miniconda/base/bin/python3 \
    /opt/miniconda3/bin/python3 \
    /opt/conda/bin/python3 \
    python3 \
    python; do
    if command -v "$candidate" &>/dev/null 2>&1; then
        if "$candidate" -c "import flask" &>/dev/null 2>&1; then
            PYTHON="$candidate"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    echo "ERROR: Could not find a Python with Flask installed."
    echo "Run: /usr/local/Caskroom/miniconda/base/bin/pip install flask flask-socketio eventlet"
    exit 1
fi

echo "Using Python: $PYTHON"
"$PYTHON" app.py
