#!/bin/sh
set -eu
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
rm -f "$UNIT_DIR/couchpick@.service"
rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/couchpick.desktop"
systemctl --user daemon-reload
sudo rm -f /etc/udev/rules.d/70-couchpick.rules
sudo udevadm control --reload
