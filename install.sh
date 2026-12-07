#!/bin/sh
# Installs the user service (no root) and the udev rule (asks for sudo).
set -eu
DIR=$(cd "$(dirname "$0")" && pwd)
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$UNIT_DIR"
sed "s|@DIR@|$DIR|" "$DIR/couchpick@.service" > "$UNIT_DIR/couchpick@.service"
systemctl --user daemon-reload
echo "installed $UNIT_DIR/couchpick@.service"

# window icon: Wayland compositors look the app id up in a .desktop file
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$APP_DIR"
sed "s|@DIR@|$DIR|" "$DIR/couchpick.desktop" > "$APP_DIR/couchpick.desktop"
echo "installed $APP_DIR/couchpick.desktop"

sudo install -m 644 "$DIR/70-couchpick.rules" /etc/udev/rules.d/70-couchpick.rules
sudo udevadm control --reload
echo "installed /etc/udev/rules.d/70-couchpick.rules"
echo "turn the gamepad off and on (or plug it in) to test"
