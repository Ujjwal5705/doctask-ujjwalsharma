#!/usr/bin/env bash
set -e

echo "== Vendor Contract Register Agent: setup =="

if ! command -v docker &> /dev/null; then
    echo "Docker is required. Install it from https://docker.com and re-run."
    exit 1
fi

echo "-- Starting Postgres (pgvector)..."
docker compose up -d
echo "-- Waiting for Postgres to be healthy..."
until docker compose ps | grep -q "healthy"; do
    sleep 1
done

cd backend

if [ ! -d ".venv" ]; then
    echo "-- Creating Python virtual environment..."
    python3 -m venv .venv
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