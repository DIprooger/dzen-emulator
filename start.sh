#!/bin/bash
set -e

# 0) Xauthority (как и раньше)
[ -f "$HOME/.Xauthority" ] || touch "$HOME/.Xauthority"
export XAUTHORITY="$HOME/.Xauthority"

# 1) Xvfb (виртуальный дисплей для "не-headless" Chromium)
Xvfb :99 -screen 0 1920x1080x24 -ac &
export DISPLAY=:99

# 2) простой WM (опционально, но ты уже так делала)
fluxbox -display :99 &

# 3) запускаем FastAPI без --reload и без дополнительных воркеров
uvicorn app:app --host 0.0.0.0 --port 8000
