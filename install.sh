#!/bin/sh
# Installs the user service (no root) and the udev rule (asks for sudo).
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$UNIT_DIR"
sed "s|@DIR@|$DIR|" "$DIR/gamepad-menu.service" > "$UNIT_DIR/gamepad-menu.service"
systemctl --user daemon-reload
echo "installed $UNIT_DIR/gamepad-menu.service"

# window icon: Wayland compositors look the app id up in a .desktop file
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APP_DIR"
sed "s|@DIR@|$DIR|" "$DIR/gamepad-menu.desktop" > "$APP_DIR/gamepad-menu.desktop"
echo "installed $APP_DIR/gamepad-menu.desktop"

sudo install -m 644 "$DIR/70-gamepad-menu.rules" /etc/udev/rules.d/70-gamepad-menu.rules
sudo udevadm control --reload
echo "installed /etc/udev/rules.d/70-gamepad-menu.rules"
echo "turn the gamepad off and on to test"
