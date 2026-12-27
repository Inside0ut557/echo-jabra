# Hey Lexi on Linux Voice Assistant

This experimental trainer fits a small classifier to local speech examples using the openWakeWord feature extractor already installed with LVA. Each user trains their own model. The repository contains the trainer and synthetic tests only.

## Enroll

The tested setup used Ubuntu, PipeWire, a Speak 750 MS, and Linux Voice Assistant 2.2.2.dev8 (eed86e1fc) installed under `~/echo/linux-voice-assistant`. Use its Python environment with NumPy and pyopen-wakeword. Capture uses the first available option among parec, pw-record and arecord with the pulse device. Check the default microphone with `wpctl status` before starting. Pause music and unmute the microphone.

Run from this checkout as the regular satellite user.

    ~/echo/linux-voice-assistant/.venv/bin/python hey_lexi_v2.py

Press Enter for each prompt. Wait for NOW, say the displayed phrase once and leave a little silence at the end. Stay silent for the quiet-room example. Use a natural voice and vary the distance. The trainer checks the native runtime, records contrasting examples and ten positive examples, calibrates, then tests fresh speech. Allow a few minutes.

The final check requires at least four hits in five attempts and no activations on three competing phrases at a threshold of 0.70. A learns from errors and recalibrates. R repeats validation. Enter at the retry prompt saves progress and exits. Running again resumes. Use `--fresh` to replace an unfinished enrollment. Installed files block overwrites even with that option.

## Activate and test

After installation run `systemctl --user restart echo.service`. On the satellite device page in Home Assistant select **Hey Lexi (OWW)** for Wake word. Start with 0.70. Try a normal request from several positions. Test with music, TV and other people speaking. To revert, select the previous wake word.

One Speak 750 test passed five of five wake attempts and rejected three of three competing phrases after two rounds of feedback. The first live time request succeeded. Those few trials cannot establish a household false-trigger rate or performance for other speakers. Wake words do not authenticate the speaker.

## Private backup and recovery

The trainer processes audio in memory. The private checkpoint at `~/.local/state/echo-lexi/enrollment-v2.npz` can contain speech features and model parameters. Successful installation removes it. Keep both the checkpoint and trained files out of version control.

Run on the satellite from this repository.

    bash backup_lexi.sh

The helper copies only `hey_lexi.tflite` and `hey_lexi.json` to a new private directory under `~/Backups/ECHO`, then verifies both against SHA-256 hashes of the originals. An optional first argument selects another backup root. Copy the entire printed directory to another trusted machine for protection against disk loss.

For recovery, place the verified backup directory on the replacement satellite and run these commands from inside it. This assumes the same LVA directory layout and an empty destination for these two filenames.

    (
      set -eu
      umask 077
      sha256sum -c SHA256SUMS
      dest="$HOME/echo/linux-voice-assistant/wakewords/custom/openwakeword"
      mkdir -p "$dest"
      for file in hey_lexi.tflite hey_lexi.json; do
        if [ -e "$dest/$file" ] || [ -L "$dest/$file" ]; then
          echo "Already exists: $file"
          exit 1
        fi
      done
      cp hey_lexi.tflite hey_lexi.json "$dest/"
      (cd "$dest" && sha256sum -c -) < SHA256SUMS
      systemctl --user restart echo.service
    )

Select the wake word again in Home Assistant if needed. This backup covers the trained detector only. It excludes credentials, LVA preferences, audio settings and automations.
