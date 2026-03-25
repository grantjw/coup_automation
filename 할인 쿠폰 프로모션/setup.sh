#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== 쿠폰 자동 갱신 앱 설정 ==="

# Create virtual environment
if [ ! -d ".venv" ]; then
    echo ">>> Python 가상환경 생성..."
    python3 -m venv .venv
fi

# Activate and install
echo ">>> 의존성 설치..."
source .venv/bin/activate
pip install -r requirements.txt --quiet

# Create data directory
mkdir -p data

echo ""
echo "=== 설정 완료! ==="
echo "실행: bash start.command 또는 start.command 더블클릭"
