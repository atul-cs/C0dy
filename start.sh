#!/bin/sh
set -e

uvicorn main:app --host 127.0.0.1 --port 8000 &

for i in $(seq 1 30); do
    if python -c "import httpx; httpx.get('http://127.0.0.1:8000/', timeout=2).raise_for_status()" 2>/dev/null; then
        break
    fi
    sleep 1
done

exec streamlit run ui.py --server.port 7860 --server.address 0.0.0.0 --server.headless true