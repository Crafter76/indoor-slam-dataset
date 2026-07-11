#!/usr/bin/env bash
# =============================================================================
# record_session.sh — Запись одной сессии датасета
#
# Использование:
#   ./record_session.sh <scene_id> <run_number> [output_dir]
#   Пример: ./record_session.sh scene4_lowlight run1 /data/dataset/
#
# Записываемые топики:
#   /livox/lidar        — облака точек лидара
#   /livox/imu          — ИИУ лидара (400 Гц)
#   /oak/left/image     — левая камера
#   /oak/right/image    — правая камера
#   /oak/rgb/image      — RGB камера
#   /oak/imu            — ИИУ камеры BMI270
# =============================================================================
set -euo pipefail

SCENE_ID="${1:-scene1_textured}"
RUN_NUM="${2:-run1}"
OUTPUT_DIR="${3:-/data/dataset}"
BAG_NAME="${SCENE_ID}_${RUN_NUM}"
BAG_PATH="${OUTPUT_DIR}/${BAG_NAME}"

echo "========================================================"
echo " Запись сессии: $BAG_NAME"
echo " Папка: $BAG_PATH"
echo "========================================================"

mkdir -p "$OUTPUT_DIR"

# Проверка PTP синхронизации перед записью
PTP_OFFSET=$(journalctl -u ptp4l -n 20 --no-pager 2>/dev/null \
  | grep "master offset" | tail -1 | grep -oP "master offset\s+\K[-0-9]+" || echo "N/A")
echo "[INFO] Текущее смещение PTP: ${PTP_OFFSET} нс"
if [[ "$PTP_OFFSET" != "N/A" ]] && (( $(echo "$PTP_OFFSET" | tr -d '-') > 1000000 )); then
  echo "[WARN] Смещение PTP > 1 мс! Проверьте синхронизацию: sudo systemctl status ptp4l"
  read -rp "Продолжить запись? (y/N): " CONFIRM
  [[ "$CONFIRM" =~ ^[Yy]$ ]] || exit 1
fi

# Метаданные сессии
METADATA_FILE="${OUTPUT_DIR}/${BAG_NAME}_metadata.json"
cat > "$METADATA_FILE" <<EOF
{
  "scene_id": "$SCENE_ID",
  "run_number": "$RUN_NUM",
  "timestamp_start": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "operator": "${USER}",
  "ptp_offset_ns_at_start": ${PTP_OFFSET:-null},
  "ros_distro": "humble",
  "topics": [
    "/livox/lidar",
    "/livox/imu",
    "/oak/left/image",
    "/oak/right/image",
    "/oak/rgb/image",
    "/oak/imu"
  ]
}
EOF
echo "[INFO] Метаданные: $METADATA_FILE"

# Запуск записи
echo "[INFO] Начинаем запись... Нажмите Ctrl+C для остановки."
ros2 bag record \
  --storage mcap \
  --output "$BAG_PATH" \
  --compression-mode file \
  --compression-format zstd \
  /livox/lidar \
  /livox/imu \
  /oak/left/image \
  /oak/right/image \
  /oak/rgb/image \
  /oak/imu

# После остановки — обновить метаданные
TIMESTAMP_END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
python3 -c "
import json, os
f = '$METADATA_FILE'
with open(f) as fh: meta = json.load(fh)
meta['timestamp_end'] = '$TIMESTAMP_END'
bag_size = sum(os.path.getsize(os.path.join('$BAG_PATH', fn))
               for fn in os.listdir('$BAG_PATH') if os.path.isfile(os.path.join('$BAG_PATH', fn)))
meta['bag_size_bytes'] = bag_size
with open(f, 'w') as fh: json.dump(meta, fh, indent=2, ensure_ascii=False)
print(f'[OK] Метаданные обновлены. Размер записи: {bag_size / 1e9:.2f} ГБ')
" 2>/dev/null || echo "[OK] Запись завершена: $BAG_PATH"
