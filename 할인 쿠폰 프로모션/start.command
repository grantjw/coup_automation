#!/bin/bash
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# Ensure PATH includes common Python locations
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# Auto-setup on first run
if [ ! -d ".venv" ]; then
    echo ">>> 첫 실행: 환경 설정 중..."
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt --quiet
fi

# Create data directory if missing
mkdir -p data

# If server already running, just open browser
if lsof -i :8888 -sTCP:LISTEN >/dev/null 2>&1; then
    open "http://localhost:8888"
    exit 0
fi

echo "=== 쿠폰 자동 갱신 앱 시작 ==="

# Wait for server, then open browser
(
    for i in $(seq 1 30); do
        if /usr/bin/curl -s -o /dev/null http://127.0.0.1:8888/api/defaults 2>/dev/null; then
            echo "서버 준비 완료! 브라우저를 엽니다."
            open "http://localhost:8888"
            break
        fi
        sleep 1
    done
) &

# Start server
.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8888 --reload
