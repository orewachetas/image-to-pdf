#!/usr/bin/env bash
# start_website.sh - Launch the Scan-to-PDF Studio web application

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Pick python binary
if [ -f "./scanenv/bin/python3" ]; then
    PYTHON_BIN="./scanenv/bin/python3"
else
    PYTHON_BIN="python3"
fi

PORT="${1:-8000}"
HOST="127.0.0.1"

echo "================================================================"
echo " Starting Scan-to-PDF Studio..."
echo " Web application URL: http://$HOST:$PORT"
echo " Press Ctrl+C to stop the server."
echo "================================================================"

exec "$PYTHON_BIN" web_server.py --host "$HOST" --port "$PORT"
