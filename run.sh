#!/usr/bin/env bash
# run.sh — Start the DICOM Inspector (receiver + web UI)
#
# Usage:
#   ./run.sh                          # defaults: AE=INSPECTOR, port=11112, web=8765
#   ./run.sh --ae-title MY_AE --port 11113
#
# Environment variables (alternative to flags):
#   AE_TITLE      — DICOM AE title this SCP responds to (default: INSPECTOR)
#   LISTEN_PORT   — DICOM C-STORE listen port          (default: 11112)
#   STORAGE_PATH  — where to save .dcm files           (default: ./received)
#   WEB_PORT      — web UI port                        (default: 8765)

set -e
cd "$(dirname "$0")"

# ── Parse args ──────────────────────────────────────────────────────────────
AE_TITLE="${AE_TITLE:-INSPECTOR}"
LISTEN_PORT="${LISTEN_PORT:-11112}"
STORAGE_PATH="${STORAGE_PATH:-./received}"
WEB_PORT="${WEB_PORT:-8765}"

while [[ $# -gt 0 ]]; do
  case $1 in
    --ae-title)    AE_TITLE="$2";    shift 2 ;;
    --port)        LISTEN_PORT="$2"; shift 2 ;;
    --storage)     STORAGE_PATH="$2"; shift 2 ;;
    --web-port)    WEB_PORT="$2";    shift 2 ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

export AE_TITLE LISTEN_PORT STORAGE_PATH WEB_PORT

# ── Check Python + deps ───────────────────────────────────────────────────────
if ! command -v python3 &>/dev/null; then
  echo "❌  python3 not found. Install Python 3.10+ first."
  exit 1
fi

if ! python3 -c "import pynetdicom" 2>/dev/null; then
  echo "📦  Installing dependencies..."
  python3 -m pip install -r requirements.txt --quiet
fi

mkdir -p "$STORAGE_PATH"

# ── Start both processes ──────────────────────────────────────────────────────
echo ""
echo "  Starting DICOM Inspector"
echo "  ─────────────────────────────────────"
echo "  AE Title   : $AE_TITLE"
echo "  DICOM Port : $LISTEN_PORT"
echo "  Web UI     : http://localhost:$WEB_PORT"
echo "  Storage    : $STORAGE_PATH"
echo "  ─────────────────────────────────────"
echo ""

# Trap Ctrl+C to kill both children
trap 'echo ""; echo "Stopping..."; kill $(jobs -p) 2>/dev/null; exit 0' INT TERM

python3 receiver.py \
  --ae-title     "$AE_TITLE" \
  --port         "$LISTEN_PORT" \
  --storage-path "$STORAGE_PATH" &

python3 app.py \
  --web-port     "$WEB_PORT" \
  --storage-path "$STORAGE_PATH" &

wait
