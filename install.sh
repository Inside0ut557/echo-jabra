#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $(id -u) != 0 ]] || { echo "Run as your regular account"; exit 1; }
py="$HOME/echo/linux-voice-assistant/.venv/bin/python"
dest="$HOME/.local/share/echo-jabra"
unit="$HOME/.config/systemd/user/echo-jabra.service"
rule="/etc/udev/rules.d/99-echo-jabra-$(id -u).rules"
if [[ ${1:-} == --remove ]]; then
    if [[ -f $unit ]]; then
        cmp -s "$unit" echo-jabra.service || { echo "Unit changed, inspect it first"; exit 1; }
        systemctl --user disable --now echo-jabra.service
        rm "$unit"
        systemctl --user daemon-reload
    fi
    if [[ -f $rule ]]; then
        grep -qx '# Project ECHO Speak 750' "$rule" || exit 1
        sudo rm "$rule"
        sudo udevadm control --reload-rules
    fi
    rm -f "$dest/echo_jabra.py"
    echo "Reconnect Jabra USB to reset existing device permissions."
    exit
fi
[[ $# == 0 ]] || exit 2
"$py" -I -c 'from websockets.asyncio.client import connect; import inspect; assert "proxy" in inspect.signature(connect).parameters'
"$py" -B -m unittest -q test_bridge
systemd-analyze --user verify "$PWD/echo-jabra.service"
mapfile -t devs < <(grep -ilx 'HID_ID=0003:00000B0E:000024B0' /sys/class/hidraw/hidraw*/device/uevent)
[[ ${#devs[@]} == 1 ]] || { echo "Connect exactly one USB Speak 750"; exit 1; }
dev=${devs[0]%/device/uevent}
serial=$(sed -n 's/^HID_UNIQ=//p' "$dev/device/uevent")
[[ $serial =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Missing or unsupported USB identifier"; exit 1; }
[[ ! -e $unit && ! -e $rule && ! -e $dest/echo_jabra.py ]] || { echo "Existing installation detected. Inspect before replacing."; exit 1; }
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<RULE
# Project ECHO Speak 750
SUBSYSTEM=="hidraw", KERNEL=="hidraw*", ATTRS{idVendor}=="0b0e", ATTRS{idProduct}=="24b0", ATTRS{serial}=="$serial", OWNER="$(id -u)", MODE="0600"
RULE
sudo install -o root -g root -m 0644 "$tmp" "$rule"
sudo udevadm control --reload-rules
sudo udevadm trigger --action=change --settle "$(readlink -f "$dev")"
[[ -w /dev/${dev##*/} ]] || { echo "Rule did not grant access. Run bash install.sh --remove"; exit 1; }
install -Dm644 echo_jabra.py "$dest/echo_jabra.py"
install -Dm644 echo-jabra.service "$unit"
systemctl --user daemon-reload
systemctl --user enable --now echo-jabra.service
sleep 2
systemctl --user status echo-jabra.service --no-pager
