#!/usr/bin/env bash
# =============================================================================
# install_ros2.sh — Установка ROS 2 Humble на Ubuntu 22.04
# Целевая платформа: Raspberry Pi 5 (aarch64) и x86_64
# =============================================================================
set -euo pipefail

ARCH=$(uname -m)
echo "[INFO] Архитектура: $ARCH"
echo "[INFO] Устанавливаем ROS 2 Humble..."

# 1. Локаль
sudo locale-gen en_US en_US.UTF-8
sudo update-locale LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
export LANG=en_US.UTF-8

# 2. Репозиторий ROS 2
sudo apt-get install -y software-properties-common curl
sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
  -o /usr/share/keyrings/ros-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] \
  https://packages.ros.org/ros2/ubuntu $(. /etc/os-release && echo $UBUNTU_CODENAME) main" \
  | sudo tee /etc/apt/sources.list.d/ros2.list > /dev/null

# 3. Установка
sudo apt-get update
sudo apt-get install -y \
  ros-humble-desktop \
  ros-humble-rosbag2 \
  ros-humble-rosbag2-storage-mcap \
  ros-humble-livox-ros-driver2 \
  ros-humble-depthai-ros \
  python3-colcon-common-extensions \
  python3-rosdep

sudo rosdep init || true
rosdep update

# 4. Автозагрузка
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
source /opt/ros/humble/setup.bash

echo "[OK] ROS 2 Humble установлен."
echo "     Выполните: source ~/.bashrc"
