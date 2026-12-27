# Project ECHO • Jabra Speak 750 indicators

Experimental Linux user service for a dedicated USB Speak 750 (0b0e:24b0) and [Linux Voice Assistant](https://github.com/OHF-Voice/linux-voice-assistant/blob/eed86e1fc/docs/peripheral_api/v2.md). Uses the local v2 WebSocket on port 6055. No Home Assistant credentials, audio capture, or button commands.

| LVA event | USB output | Intended effect |
|---|---|---|
| Wake, listening, speech detected, TTS, announcement | 02 01 00 | Green dots and colored phone icons |
| Thinking | 02 08 00 | Blinking dots if the state lasts long enough |
| Idle, error, software mute, explicit disconnect | 02 00 00 | Release active indicators |

A field test on a Teams-certified 750 showed green dots during requests. Physical mute lit the red perimeter and prevented wake-up until released. The separate hold test showed blinking. A short thinking phase may look steady. Call indicators can affect audio on some firmware. Avoid concurrent calls. The program never requests ringing or hardware mute. Every output is a complete HID report and the mute bit is zero. Hardware mute is independent of LVA software mute. Verify privacy after installation and reconnects, including pressing mute during a reply. Stop the service if mute clears unexpectedly.

## v0.4 • Train a local Hey Lexi wake word

[Enrollment and recovery guide](HEY_LEXI.md) · [Trainer](hey_lexi_v2.py) · [Private backup helper](backup_lexi.sh)

This optional trainer builds a personal openWakeWord model using the default microphone. It runs independently of the indicator service. The regular bridge installer never starts enrollment. Keep generated models and checkpoints private.

## v0.3 • Optional music fade

The Speak 750 MS test setup used Sendspin CLI 1.0.1 with `--output pulse`, LVA with `--sendspin-player-duck-mode pulse`, and **Duck volume reduction** set to **100%** in Home Assistant. Keep the bridge's default 250 ms wake delay. The music timeline continues silently during a request. LVA waits 550 ms before restoring the stream in 40 steps spaced 25 ms apart. The listener reported a smooth return after the LEDs went out. The delay alone had left a brief volume surge.

This optional helper modifies the installed [LVA Pulse stream module](https://github.com/OHF-Voice/linux-voice-assistant/blob/eed86e1fc/linux_voice_assistant/sendspin/pulse_stream_ducker.py) for all ducking events in that installation. It leaves the bridge, systemd units and Home Assistant settings alone. It requires the tested source revision and accepts the original, delay-only and completed field patches. Run from this repo as the satellite user with playback paused.

    py="$HOME/echo/linux-voice-assistant/.venv/bin/python"
    "$py" music_fade.py status
    "$py" music_fade.py apply && systemctl --user restart echo.service

Skip apply if status reports `fade installed`. The helper verifies or creates a stock backup beside the module ending in `.py.pre-release-delay`. To restore stock before upgrading LVA, run the following from the same directory.

    "$HOME/echo/linux-voice-assistant/.venv/bin/python" music_fade.py remove && systemctl --user restart echo.service

A changed upstream module requires review. Leave the source check in place. A service restart during the fade may interrupt volume restoration.

### Playback check

After reboot, start music and ask the time. Listen for silence under the reply and a smooth return. Check that pause, resume and stop affect only the intended queue. If using custom Home Assistant sentence automations, route each satellite's device ID to its own Music Assistant player. The tested automation maps stop to pause to preserve the queue.

    systemctl --user show echo.service echo-jabra.service echo-music.service -p Id -p ActiveState -p NRestarts
    journalctl --user -b -u echo.service -u echo-jabra.service -o cat --no-pager | grep -E 'Speak 750 opened|wake delay|Connected to Home Assistant|socket .*reachable|ECHO: fading'

## v0.2 • Sendspin timing

The first listening indicator waits 250 ms so Sendspin has time to stop the music. This only delays the USB off-hook signal. It leaves microphone capture and voice processing alone. A Speak 750 MS field test with LVA configured for `--sendspin-player-duck-mode stop` eliminated a brief pre-chime volume surge. The lights, chime, spoken answer and music restart all worked in that test. The precise cause of the surge is unconfirmed.

Set `ECHO_JABRA_DELAY_MS` in the bridge service environment or pass `--wake-delay-ms` directly (0–2000 ms, zero restores immediate activation). Preview shows the intended modes without timing or hardware writes. Software mute, idle, errors and disconnect cancel pending activation. A change to thinking or TTS supersedes it immediately.

### Upgrading from v0.1

Stop any temporary foreground test with Ctrl+C. From a fresh checkout, run `bash upgrade.sh` as the regular satellite user. The script checks the installed v0.1 file, runs tests, saves a backup beside it, replaces only the bridge and restarts its enabled user service. It checks the current service journal for a successful device open and restores the backup if startup fails. The existing installer, udev rule, LVA and Sendspin settings are unchanged. For manual rollback, copy the printed backup over `~/.local/share/echo-jabra/echo_jabra.py` and restart `echo-jabra.service` with `systemctl --user restart echo-jabra.service`.

## v0.1 hardware baseline

Tested with a Dell Chromebox running Ubuntu, PipeWire, a USB Speak 750 MS and Linux Voice Assistant 2.2.2.dev8 (eed86e1fc). The installed service resumed voice-triggered indicators after reboot. The Speak 410 and 710 are untested and the hardware filter excludes them.

| Physical action | Observed USB input reports (hex) |
|---|---|
| Volume down / up | 01 01 00 / 01 02 00 then 01 00 00 |
| Answer | 02 01 00 followed by volume and call-state reports |
| End | 04 00 00 and 02 00 00 followed by volume reports |
| Microphone | 02 04 00 then 02 00 00 on one toggle only |

These are observations from one device. Report direction matters. Sending 02 04 00 as output rings the speaker. The bridge never sends that value. The microphone toggle report cannot establish whether the microphone is muted.

## Install on Ubuntu

    git clone https://github.com/Inside0ut557/echo-jabra.git
    cd echo-jabra


Assumes an existing working LVA checkout at ~/echo/linux-voice-assistant with .venv/bin/python and websockets 15+ and a systemd user manager. Stop any foreground live bridge first. Run as the satellite user from this directory.

    bash install.sh

The installer tests the code, then uses sudo for a local serial-specific udev rule and a targeted device change. It grants your account direct HID access to that unit. The serial stays in /etc/udev/rules.d on this host. Keep the generated rule private. The installer enables echo-jabra.service for your user. For unattended boot check that loginctl show-user "$USER" -p Linger reports yes. It leaves the existing voice service and preview script alone.

    journalctl --user -u echo-jabra.service -n 20 --no-pager
    systemctl --user stop echo-jabra.service
    bash install.sh --remove

Unplug and reconnect USB after removal to reset device ownership. To preview without installing, run ~/echo/linux-voice-assistant/.venv/bin/python echo_jabra.py. Run tests with python3 -B -m unittest. Only the installer and live mode need a physical Jabra.

## Behavior and limits

Some builds report starting during successful requests. Follow explicit state events during startup once software mute is known to be off. Explicit disconnected suppresses active outputs. Repeated reports are suppressed. On a normal stop or WebSocket loss the bridge attempts to clear its active indicator. A 120-second unchanged active output times out. An abrupt kill, power failure or USB removal can prevent cleanup. USB rediscovery after unplugging may wait until the next write. Run the simulated tests and verify behavior on your own hardware before relying on it.
