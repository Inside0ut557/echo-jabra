#!/usr/bin/env bash
# In-place upgrade for an unmodified v0.1 user installation.
set -euo pipefail
cd "$(dirname "$0")"
target="$HOME/.local/share/echo-jabra/echo_jabra.py"
py="$HOME/echo/linux-voice-assistant/.venv/bin/python"
[[ $EUID != 0 && -f $target && ! -L $target && -x $py ]] || { echo "Expected an existing user installation"; exit 1; }
if cmp -s "$target" echo_jabra.py; then echo "Already updated"; exit 0; fi
echo "5a517e91ed11a612fa6923192ae2eb7ba0ed2c4e476c35427b3a886c425bfd9f  $target" | sha256sum -c - || {
    echo "Existing bridge differs from v0.1. Left it untouched."; exit 1;
}
"$py" -B -m unittest -q test_bridge
systemctl --user is-enabled --quiet echo-jabra.service
backup=$(mktemp "$target.v0.1.XXXXXX")
cp -p "$target" "$backup"
echo "Saved original bridge at $backup"
tmp=$(mktemp "$target.new.XXXXXX")
rollback=0
finish() {
    rm -f "$tmp"
    if [[ $rollback == 1 ]]; then
        echo "Could not verify startup. Restoring the old bridge."
        cp -p "$backup" "$target"
        systemctl --user restart echo-jabra.service
    fi
}
trap finish EXIT
install -m644 echo_jabra.py "$tmp"
rollback=1
mv -f "$tmp" "$target"
systemctl --user restart echo-jabra.service
for attempt in {1..15}; do
    sleep 1
    id=$(systemctl --user show echo-jabra.service -p InvocationID --value)
    [[ -n $id ]] || continue
    logs=$(journalctl --user -u echo-jabra.service "_SYSTEMD_INVOCATION_ID=$id" -o cat --no-pager)
    if [[ $logs == *"Speak 750 opened"* && $logs == *"wake delay"* ]] && systemctl --user is-active --quiet echo-jabra.service; then
        rollback=0
        printf '%s\n' "$logs"
        echo "Jabra bridge upgraded."
        exit 0
    fi
done
exit 1
