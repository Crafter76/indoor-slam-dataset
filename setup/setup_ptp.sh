#!/usr/bin/env bash
# =============================================================================
# setup_ptp.sh — Настройка PTPv2 (IEEE 1588-2008) между Raspberry Pi 5
#                и лидаром Livox Mid-360 при прямом Ethernet-соединении
#
# Топология:
#   Raspberry Pi 5  ←→ (прямой Ethernet) ←→  Livox Mid-360
#        MASTER (ptp4l / ptpd -M)                  SLAVE
#
# Livox Mid-360 ВСЕГДА является PTP-slave.
# Pi должен быть мастером и «раздавать» время лидару.
#
# Важно:
#   - RPi 5 встроенный Ethernet (BCM54213PE) НЕ имеет hardware PTP clock.
#     Используем software timestamping (-S для ptp4l или флаг -C для ptpd).
#   - Точность при software timestamps: ~100–500 мкс (достаточно для SLAM).
#   - Адресация по умолчанию: Pi = 192.168.1.50, Mid-360 = 192.168.1.1XX
#     (XX — последние 2 цифры серийного номера лидара).
#
# Использование:
#   sudo bash setup_ptp.sh [IFACE]
#   sudo bash setup_ptp.sh eth0        # явно указать интерфейс
#   sudo bash setup_ptp.sh             # автоопределение интерфейса
# =============================================================================
set -euo pipefail

IFACE="${1:-}"   # Интерфейс Ethernet к лидару (если не задан — определяется автоматически)
PI_IP="192.168.1.50"
PI_NETMASK="255.255.255.0"

# --------------------------------------------------------------------------
# 0. Автоопределение интерфейса, если не передан аргумент
# --------------------------------------------------------------------------
if [[ -z "$IFACE" ]]; then
    # Ищем проводной интерфейс (не lo, не wlan)
    IFACE=$(ip -o link show | awk -F': ' '{print $2}' | grep -E '^e' | head -1)
    if [[ -z "$IFACE" ]]; then
        echo "[ERROR] Не удалось определить Ethernet-интерфейс."
        echo "        Запустите: sudo bash setup_ptp.sh eth0"
        exit 1
    fi
    echo "[INFO] Автоопределён интерфейс: $IFACE"
fi

echo "========================================================"
echo " PTPv2 Setup: Raspberry Pi 5 → Livox Mid-360"
echo " Интерфейс : $IFACE"
echo " Топология : Pi (MASTER) ← прямой Ethernet → Mid-360 (SLAVE)"
echo "========================================================"

# --------------------------------------------------------------------------
# 1. Установка статического IP на интерфейс Pi
# --------------------------------------------------------------------------
echo ""
echo "[1/6] Настройка статического IP $PI_IP на $IFACE ..."

# Через nmcli (предпочтительно для Ubuntu 22.04)
if command -v nmcli &>/dev/null; then
    CONN_NAME="livox-direct"
    # Удаляем старый профиль если есть
    nmcli connection delete "$CONN_NAME" 2>/dev/null || true
    nmcli connection add \
        type ethernet \
        con-name "$CONN_NAME" \
        ifname "$IFACE" \
        ipv4.method manual \
        ipv4.addresses "${PI_IP}/24" \
        ipv4.gateway "" \
        ipv6.method disabled \
        connection.autoconnect yes
    nmcli connection up "$CONN_NAME"
    echo "[OK] IP настроен через NetworkManager: $PI_IP/24"
else
    # Fallback: ifconfig
    sudo ip addr flush dev "$IFACE"
    sudo ip addr add "${PI_IP}/24" dev "$IFACE"
    sudo ip link set "$IFACE" up
    echo "[OK] IP настроен через ip: $PI_IP/24"
fi

# --------------------------------------------------------------------------
# 2. Проверка hardware timestamping (информационная)
# --------------------------------------------------------------------------
echo ""
echo "[2/6] Проверка поддержки timestamping на $IFACE ..."

HW_TS=$(ethtool -T "$IFACE" 2>/dev/null | grep "SOF_TIMESTAMPING_RAW_HARDWARE" || true)
if [[ -n "$HW_TS" ]]; then
    echo "[OK] Hardware timestamping ПОДДЕРЖИВАЕТСЯ — используем -H (hardware mode)"
    TS_FLAG="-H"
else
    echo "[WARN] Hardware timestamping НЕ поддерживается (типично для RPi 5)"
    echo "       Используем software timestamping (-S). Точность ~100–500 мкс."
    TS_FLAG="-S"
fi

# --------------------------------------------------------------------------
# 3. Установка ptpd (рекомендован для RPi без hw PTP clock)
#    ptp4l также устанавливается как запасной вариант
# --------------------------------------------------------------------------
echo ""
echo "[3/6] Установка linuxptp и ptpd ..."
sudo apt-get update -qq
sudo apt-get install -y linuxptp ptpd ethtool

# --------------------------------------------------------------------------
# 4. Создание конфигурации ptp4l (master mode, software timestamps)
# --------------------------------------------------------------------------
echo ""
echo "[4/6] Создание конфига ptp4l (/etc/linuxptp/ptp4l-livox.conf) ..."

sudo mkdir -p /etc/linuxptp
sudo tee /etc/linuxptp/ptp4l-livox.conf > /dev/null <<EOF
# ptp4l master config для Raspberry Pi 5 → Livox Mid-360
# Software timestamps (RPi 5 не имеет hardware PTP clock)
[global]
domainNumber            0
slaveOnly               0           # Pi — МАСТЕР
priority1               128
priority2               128
clockClass              128         # Мастер со своим временем (не GPS)
clockAccuracy           0xFE        # unknown accuracy
offsetScaledLogVariance 0xFFFF

# Software timestamping (используем -S при запуске)
time_stamping           software

logAnnounceInterval     1
logSyncInterval         0           # 1 sync/с
logMinDelayReqInterval  0
announceReceiptTimeout  3

# UDP/IPv4 транспорт (требование Livox Mid-360)
network_transport       UDPv4
delay_mechanism         E2E

# Логирование в journald
logging_level           6
verbose                 1

[$IFACE]
EOF

echo "[OK] Конфиг сохранён"

# --------------------------------------------------------------------------
# 5. Systemd юниты: ptp4l (master) + phc2sys
# --------------------------------------------------------------------------
echo ""
echo "[5/6] Создание systemd-сервисов ..."

# ptp4l master (software timestamps)
sudo tee /etc/systemd/system/ptp4l-livox.service > /dev/null <<EOF
[Unit]
Description=PTPv2 master clock for Livox Mid-360 (software timestamps)
After=network.target

[Service]
ExecStart=/usr/sbin/ptp4l -i ${IFACE} -S -m -f /etc/linuxptp/ptp4l-livox.conf
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# phc2sys — синхронизируем PHC-часы NIC с системным временем Pi
# (для software mode направление: CLOCK_REALTIME → NIC PHC не нужно,
#  но при hardware mode нужно -s CLOCK_REALTIME -c $IFACE)
sudo tee /etc/systemd/system/phc2sys-livox.service > /dev/null <<EOF
[Unit]
Description=PHC to system clock sync (Livox PTP setup)
After=ptp4l-livox.service
Requires=ptp4l-livox.service

[Service]
# В software-mode PHC = CLOCK_REALTIME, phc2sys не требуется
# Но запускаем для совместимости с hardware-mode NIC
ExecStart=/usr/sbin/phc2sys -s CLOCK_REALTIME -c ${IFACE} -O 0 -m
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable ptp4l-livox.service

echo "[OK] Сервис ptp4l-livox создан и включён в автозапуск"

# --------------------------------------------------------------------------
# 6. Запуск и проверка
# --------------------------------------------------------------------------
echo ""
echo "[6/6] Запуск ptp4l-livox ..."
sudo systemctl restart ptp4l-livox.service
sleep 3

echo ""
echo "========================================================"
echo " РЕЗУЛЬТАТ:"
echo "========================================================"

if systemctl is-active --quiet ptp4l-livox.service; then
    echo " [OK] ptp4l-livox.service запущен"
else
    echo " [FAIL] ptp4l-livox.service НЕ запущен"
    journalctl -u ptp4l-livox.service -n 20 --no-pager
fi

echo ""
echo " Текущий IP Pi: $(ip -4 addr show "$IFACE" | grep -oP '(?<=inet )\S+')"
echo ""
echo " Проверка синхронизации лидара:"
echo "   1. Убедитесь, что Mid-360 включён и получил IP в сети 192.168.1.x"
echo "   2. Запустите Livox Viewer → Settings → Sync Type должен стать 'PTP'"
echo "   3. Мониторинг: sudo journalctl -u ptp4l-livox -f"
echo "      Ищите строки типа: 'sending: SYNC' — Pi отправляет sync-сообщения"
echo ""
echo " Проверка задержки (после подключения лидара):"
echo "   sudo tcpdump -i $IFACE -nn 'udp port 319 or udp port 320'"
echo "   (должны появиться Sync и Follow_Up пакеты)"
echo ""
echo " Mid-360 IP по умолчанию: 192.168.1.1XX (XX = последние 2 цифры S/N)"
echo "   ping 192.168.1.1XX — должен отвечать"
echo ""
echo " Альтернатива — ptpd (если ptp4l не работает):"
echo "   sudo ptpd -M -i $IFACE -C    # мастер, foreground"
echo "   sudo ptpd -M -i $IFACE &     # мастер, background"
echo "========================================================"
