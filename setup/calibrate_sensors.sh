#!/usr/bin/env bash
# =============================================================================
# calibrate_sensors.sh — Калибровка сенсоров стенда
#
# Шаги:
#   1. Интринсика камер OAK-D-Lite (стерео + RGB) через ROS 2 camera_calibration
#   2. Экстринсика лидар–камера через direct_visual_lidar_calibration
#   3. Сохранение результатов в configs/calibration/
#
# Требования:
#   - ROS 2 Humble активирован (source /opt/ros/humble/setup.bash)
#   - Калибровочная мишень: шахматная доска 9×6, клетка 25 мм
#   - direct_visual_lidar_calibration собран в ~/ros2_ws
# =============================================================================
set -euo pipefail

CALIB_DIR="$(cd "$(dirname "$0")/../configs/calibration" && pwd)"
mkdir -p "$CALIB_DIR"

echo "========================================================"
echo " Шаг 1: Интринсика стерео-камеры OAK-D-Lite"
echo " Используем ROS 2 camera_calibration"
echo " Держите мишень 9×6, клетка 25 мм"
echo "========================================================"
echo "[INFO] Запускаем calibration node для левой камеры..."
ros2 run camera_calibration cameracalibrator \
  --size 9x6 \
  --square 0.025 \
  --ros-args \
    -r image:=/oak/left/image_rect \
    -r camera:=/oak/left &
CAL_PID=$!

echo "    Двигайте мишень, пока X/Y/Size/Skew не станут зелёными."
echo "    Нажмите CALIBRATE, затем SAVE, затем Ctrl+C здесь."
wait $CAL_PID || true

INTRINSICS_LEFT=$(ls /tmp/calibrationdata*.tar.gz 2>/dev/null | tail -1)
if [ -n "$INTRINSICS_LEFT" ]; then
  cp "$INTRINSICS_LEFT" "$CALIB_DIR/left_camera_intrinsics.tar.gz"
  echo "[OK] Интринсика левой камеры сохранена: $CALIB_DIR/left_camera_intrinsics.tar.gz"
fi

echo ""
echo "========================================================"
echo " Шаг 2: Экстринсика лидар–камера"
echo " Используем direct_visual_lidar_calibration"
echo "========================================================"

DVLC_WS="${HOME}/ros2_ws"
if [ ! -d "$DVLC_WS/install/direct_visual_lidar_calibration" ]; then
  echo "[WARN] direct_visual_lidar_calibration не найден в $DVLC_WS"
  echo "       Установите: https://github.com/koide3/direct_visual_lidar_calibration"
  echo "       Пропускаем шаг 2."
else
  source "$DVLC_WS/install/setup.bash"

  BAGFILE="${1:-/tmp/calib_session.mcap}"
  echo "[INFO] Используем rosbag: $BAGFILE"
  echo "[INFO] Запускаем предобработку..."

  ros2 run direct_visual_lidar_calibration preprocess \
    --ros-args \
      -p data_path:="$CALIB_DIR/dvlc_data" \
      -p bag_filename:="$BAGFILE" \
      -p lidar_topic:=/livox/lidar \
      -p image_topic:=/oak/left/image_rect \
      -p camera_info_topic:=/oak/left/camera_info

  echo "[INFO] Запускаем калибровку..."
  ros2 run direct_visual_lidar_calibration calibrate \
    "$CALIB_DIR/dvlc_data" \
    --output "$CALIB_DIR/lidar_camera_extrinsics.json"

  echo "[OK] Экстринсика лидар–камера: $CALIB_DIR/lidar_camera_extrinsics.json"
fi

echo ""
echo "========================================================"
echo " Шаг 3: Проверка результатов"
echo "========================================================"
echo "Файлы калибровки:"
ls -lh "$CALIB_DIR/" 2>/dev/null || echo "  (пусто — проверьте шаги выше)"

echo ""
echo "[OK] Калибровка завершена."
echo "     Скопируйте параметры из $CALIB_DIR/ в configs/orb_slam3/, configs/fast_lio2/, configs/fast_livo2/"
