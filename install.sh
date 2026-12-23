#!/bin/bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
    echo 'Run: sudo bash install.sh' >&2
    exit 1
fi
cd "$(dirname "$0")"
[[ -f /etc/systemd/system/xbox-keyboard-usb.service ]] || {
    echo 'Configure the USB keyboard gadget first; see Fresh Pi setup in README.md.' >&2
    exit 1
}
apt-get update
apt-get install -y python3-flask python3-waitress
getent group usbkeyboard >/dev/null || groupadd --system usbkeyboard
id xboxkeyboard >/dev/null 2>&1 || useradd --system --gid usbkeyboard --home-dir /opt/xbox-web-keyboard --shell /usr/sbin/nologin xboxkeyboard
systemctl stop xbox-keyboard-web.service 2>/dev/null || true
install -d -m 755 /opt/xbox-web-keyboard/templates
install -m 644 app.py /opt/xbox-web-keyboard/app.py
install -m 644 checkpoints.py /opt/xbox-web-keyboard/checkpoints.py
install -m 644 templates/index.html /opt/xbox-web-keyboard/templates/index.html
cat > /etc/udev/rules.d/99-xbox-keyboard.rules <<'RULE'
SUBSYSTEM=="hidg", KERNEL=="hidg0", GROUP="usbkeyboard", MODE="0660"
RULE
udevadm control --reload-rules
udevadm trigger --subsystem-match=hidg
if [[ -c /dev/hidg0 ]]; then
    chgrp usbkeyboard /dev/hidg0
    chmod 660 /dev/hidg0
fi
cat > /etc/systemd/system/xbox-keyboard-web.service <<'UNIT'
[Unit]
Description=Checkpoint Bot Assistant
Requires=xbox-keyboard-usb.service
After=xbox-keyboard-usb.service network.target

[Service]
User=xboxkeyboard
Group=usbkeyboard
WorkingDirectory=/opt/xbox-web-keyboard
ExecStart=/usr/bin/python3 /opt/xbox-web-keyboard/app.py
Environment=PYTHONUNBUFFERED=1
EnvironmentFile=-/etc/default/xbox-web-keyboard
StateDirectory=xbox-web-keyboard
Restart=on-failure
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT
cat > /etc/systemd/system/xbox-checkpoint-refresh.service <<'UNIT'
[Unit]
Description=Refresh checkpoint assignments from D2Checkpoint website
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=xboxkeyboard
Group=usbkeyboard
StateDirectory=xbox-web-keyboard
WorkingDirectory=/opt/xbox-web-keyboard
EnvironmentFile=-/etc/default/xbox-web-keyboard
ExecStart=/usr/bin/python3 /opt/xbox-web-keyboard/checkpoints.py
TimeoutStartSec=90
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
UNIT
cat > /etc/systemd/system/xbox-checkpoint-refresh.timer <<'UNIT'
[Unit]
Description=Daily checkpoint list refresh

[Timer]
OnCalendar=*-*-* 12:00:00
Persistent=true
RandomizedDelaySec=300
Unit=xbox-checkpoint-refresh.service

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now xbox-keyboard-web.service
systemctl enable --now xbox-checkpoint-refresh.timer
systemctl start --no-block xbox-checkpoint-refresh.service
echo 'Installed. Open http://pi0.local:8080 (or use the Pi IP address).'
systemctl status xbox-keyboard-web.service --no-pager
