#!/usr/bin/env bash
# Run on the satellite. Keep the backup outside any Git checkout.
set -euo pipefail
umask 077
root=${1:-"$HOME/Backups/ECHO"}
mkdir -p -- "$root"
dir=$(mktemp -d -- "$(realpath -- "$root")/hey-lexi-XXXXXXXX")
cd "$HOME/echo/linux-voice-assistant/wakewords/custom/openwakeword"
files=(hey_lexi.tflite hey_lexi.json)
for file in "${files[@]}"; do
    [[ -s $file && -f $file && ! -L $file ]] || { echo "Missing or invalid $file" >&2; exit 1; }
done
sha256sum "${files[@]}" > "$dir/SHA256SUMS"
cp -- "${files[@]}" "$dir/"
cd "$dir"
sha256sum -c SHA256SUMS
echo "Verified backup in $dir"
