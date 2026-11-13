#!/usr/bin/env bash
set -euo pipefail

# Threshold in percent (default: 80%)
THRESHOLD=${1:-80}
FORCE=${2:-0}

# Always keep /var/log/btmp (SSH failed login log) under 50MB
if [ -f /var/log/btmp ] && [ -n "$(find /var/log/btmp -size +50M 2>/dev/null)" ]; then
    truncate -s 0 /var/log/btmp || true
    rm -f /var/log/btmp.* || true
fi

CURRENT_USAGE=$(df / --output=pcent | tail -n 1 | tr -dc "0-9")

echo "[$(date "+%Y-%m-%d %H:%M:%S")] Checking disk usage: ${CURRENT_USAGE}% (Threshold: ${THRESHOLD}%)"

if [ "$CURRENT_USAGE" -ge "$THRESHOLD" ] || [ "$FORCE" -eq 1 ]; then
    echo "[$(date "+%Y-%m-%d %H:%M:%S")] WARNING: Disk usage is ${CURRENT_USAGE}% >= ${THRESHOLD}%. Starting cleanup..." | tee -a /var/log/auto-disk-cleanup.log
    logger -t auto-disk-cleanup "Disk usage ${CURRENT_USAGE}% exceeded threshold ${THRESHOLD}%. Starting auto-cleanup."

    # 1. Vacuum systemd journal and clean rotated/oversized logs
    echo "--- 1. Vacuuming journalctl to 100M & cleaning oversized logs ---"
    journalctl --vacuum-size=100M || true
    truncate -s 0 /var/log/btmp 2>/dev/null || true
    rm -f /var/log/btmp.* /var/log/apport.log* /var/log/nginx/*.gz /var/log/nginx/*.1 2>/dev/null || true

    # 2. Docker builder cache prune
    if command -v docker &>/dev/null; then
        echo "--- 2. Pruning Docker builder cache ---"
        docker builder prune -a -f || true

        echo "--- 3. Pruning dangling Docker images ---"
        docker image prune -f || true
    fi

    # 4. Clean old temporary video files older than 2 hours (120 min)
    if [ -d "/app/youtube-tg-bot/temp" ]; then
        echo "--- 4. Cleaning /app/youtube-tg-bot/temp files older than 2 hours ---"
        find /app/youtube-tg-bot/temp -type f -mmin +120 -delete || true
    fi

    # 5. Clean apt, npm, and pip caches
    echo "--- 5. Cleaning apt, npm, and pip caches ---"
    if command -v apt-get &>/dev/null; then
        apt-get clean || true
    fi
    rm -rf /root/.npm/_cacache/* /root/.cache/pip/* 2>/dev/null || true

    NEW_USAGE=$(df / --output=pcent | tail -n 1 | tr -dc "0-9")
    echo "[$(date "+%Y-%m-%d %H:%M:%S")] Cleanup completed. Disk usage: from ${CURRENT_USAGE}% to ${NEW_USAGE}%" | tee -a /var/log/auto-disk-cleanup.log
    logger -t auto-disk-cleanup "Auto-cleanup completed: disk usage reduced from ${CURRENT_USAGE}% to ${NEW_USAGE}%."
else
    echo "[$(date "+%Y-%m-%d %H:%M:%S")] Disk usage ${CURRENT_USAGE}% is below threshold ${THRESHOLD}%. No cleanup needed."
fi
