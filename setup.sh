#!/usr/bin/env bash
set -e

echo "== Vendor Contract Register Agent: setup =="

if ! command -v docker &> /dev/null; then
    echo "Docker is required. Install it from https://docker.com and re-run."
    exit 1
fi

# Find a suitable Python 3.11+. Prefer an explicit, non-pyenv-shimmed binary if
# the default `python3` resolves to something too old (e.g. via a stale pyenv
# global version) — this is a common source of confusing pip failures.
find_suitable_python() {
    for candidate in "${PYTHON_BIN:-}" python3.12 python3.11 python3; do
        [ -z "$candidate" ] && continue
        if command -v "$candidate" &> /dev/null; then
            version=$("$candidate" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "0.0")
            major=$(echo "$version" | cut -d. -f1)
            minor=$(echo "$version" | cut -d. -f2)
            if [ "$major" -eq 3 ] && [ "$minor" -ge 11 ]; then
                echo "$candidate"
                return 0
            fi
        fi
    done
    return 1
}

PYTHON_BIN=$(find_suitable_python)
if [ -z "$PYTHON_BIN" ]; then
    echo "Could not find Python 3.11+ on PATH (checked python3.12, python3.11, python3)."
    echo "If you have a suitable version installed under a specific path (e.g. via"
    echo "Homebrew: /opt/homebrew/bin/python3.12), re-run as:"
    echo "  PYTHON_BIN=/opt/homebrew/bin/python3.12 ./setup.sh"
    echo ""
    echo "Note: if you use pyenv, its shim may be shadowing a newer system/Homebrew"
    echo "Python on PATH — this is a known gotcha, not specific to this project."
    exit 1
fi
echo "-- Using $($PYTHON_BIN --version) at $(command -v $PYTHON_BIN)"

echo "-- Starting Postgres (pgvector)..."
docker compose up -d
echo "-- Waiting for Postgres to be healthy..."
until docker compose ps | grep -q "healthy"; do
    sleep 1
done

cd backend

if [ ! -d ".venv" ]; then
    echo "-- Creating Python virtual environment..."
    $PYTHON_BIN -m venv .venv
fi
source .venv/bin/activate

echo "-- Installing Python dependencies..."
pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
    echo "-- Creating .env from .env.example (edit GROQ_API_KEY before running)..."
    cp .env.example .env
fi

echo "-- Initializing database schema..."
python scripts/init_db.py

echo ""
echo "== Setup complete =="
echo "1. Add your Groq API key to backend/.env"
echo "2. Run: cd backend && source .venv/bin/activate && uvicorn app.main:app --reload"
echo "3. Visit http://localhost:8000/health"
echo ""
echo "To run tests (no API key needed):"
echo "  docker exec -it doctask_postgres psql -U doctask -d doctask -c \"CREATE DATABASE doctask_test;\""
echo "  docker exec -it doctask_postgres psql -U doctask -d doctask_test -c \"CREATE EXTENSION IF NOT EXISTS vector;\""
echo "  cd backend && pytest tests/ -v"