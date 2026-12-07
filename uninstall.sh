#!/bin/sh
set -eu
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
rm -f "$UNIT_DIR/gamepad-menu.service"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/gamepad-menu.desktop"
systemctl --user daemon-reload
sudo rm -f /etc/udev/rules.d/70-gamepad-menu.rules
sudo udevadm control --reload
