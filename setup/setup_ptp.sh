#!/usr/bin/env bash
# =============================================================================
# setup_ptp.sh — Настройка временно́й синхронизации PTPv2 (IEEE 1588)
#
# Топология: Netgear GS305E (boundary clock) + Raspberry Pi 5 (slave)
# Требование: расхождение меток < 1 мс для тесно-связанного SLAM-слияния
# =============================================================================
set -euo pipefail

IFACE="${1:-eth0}"      # Сетевой интерфейс (передать как аргумент при необходимости)
PTP_CONF="/etc/linuxptp/ptp4l.conf"

echo "[INFO] Настраиваем PTPv2 на интерфейсе: $IFACE"

# 1. Установка linuxptp
sudo apt-get install -y linuxptp ethtool

# 2. Проверка поддержки hardware timestamping
echo "[INFO] Проверка аппаратных меток времени..."
ethtool -T "$IFACE" | grep -E "hardware-transmit|hardware-receive|hardware-raw-clock" \
  && echo "[OK] Hardware timestamping поддерживается" \
  || echo "[WARN] Hardware timestamping не обнаружен — используем software (точность хуже)"

# 3. Конфигурация ptp4l
sudo tee "$PTP_CONF" > /dev/null <<'EOF'
[global]
# Общие параметры
domainNumber            0
slaveOnly               1           # Pi всегда slave (мастер — коммутатор)
priority1               128
priority2               128
clockClass              135

# Временны́е метки: hardware предпочтительнее
time_stamping           hardware    # Сменить на 'software' если нет поддержки hw

# Алгоритм BMC
dataset_comparison      ieee8021as

# Логирование
logAnnounceInterval     1
logSyncInterval         0           # 1 сообщение/с
logMinDelayReqInterval  0

# Допуск смещения (наш порог < 1 мс = 1 000 000 нс)
offset_from_master      1000000

[eth0]
EOF

# Подставляем реальный интерфейс
sudo sed -i "s/\[eth0\]/[$IFACE]/" "$PTP_CONF"

# 4. Настройка phc2sys (синхронизация системных часов с PTP-часами NIC)
sudo tee /etc/systemd/system/phc2sys.service > /dev/null <<EOF
[Unit]
Description=PHC to SYS clock synchronization
After=ptp4l.service
Requires=ptp4l.service

[Service]
ExecStart=/usr/sbin/phc2sys -s $IFACE -c CLOCK_REALTIME -w -m
Restart=always

[Install]
WantedBy=multi-user.target
EOF

# 5. Активация и запуск
sudo systemctl daemon-reload
sudo systemctl enable ptp4l phc2sys
sudo systemctl restart ptp4l phc2sys

echo ""
echo "[OK] PTPv2 запущен. Проверка смещения:"
echo "     sudo journalctl -u ptp4l -f"
echo "     (ищите строку 'master offset' — должно быть < 1000 нс для hw, < 1 000 000 нс для sw)"
