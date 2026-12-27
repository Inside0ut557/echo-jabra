"""Optional Sendspin fade for Linux Voice Assistant eed86e1fc."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import tempfile

SOURCE = "eba3135b896a02712b22f34951b7266f420178fac533b2ae9fea0e5514f9bdd3"
READ = "        all_inputs = await pulse.sink_input_list()"
WRITE = "            await pulse.volume_set_all_chans(sink_inputs[index], volume)"
HOLD = """        # Project ECHO: allow Jabra call mode to settle
        if not wanted and self._duck is not None:
            await asyncio.sleep(0.55)
            with self._lock:
                if self._wanted:
                    return

"""
FADE = """            item = sink_inputs[index]
            start = item.volume.value_flat
            if wanted or volume <= start:
                await pulse.volume_set_all_chans(item, volume)
                continue

            _LOGGER.info("ECHO: fading music back in")
            last = start
            for step in range(1, 41):
                await asyncio.sleep(0.025)
                current = next(
                    (x for x in await pulse.sink_input_list()
                     if x.index == index), None
                )
                if current is None or not _same_volume(
                    current.volume.value_flat, last
                ):
                    break
                if self._wanted:
                    await pulse.volume_set_all_chans(current, start)
                    return
                last = start + (volume - start) * (step / 40)
                await pulse.volume_set_all_chans(current, last)"""


def change(path, action):
    if path.is_symlink() or not path.is_file():
        raise SystemExit("Expected a regular Python module")
    before = path.read_bytes()
    text = before.decode()
    original = text.replace(HOLD + READ, READ).replace(FADE, WRITE)
    if hashlib.sha256(original.rstrip().encode()).hexdigest() != SOURCE:
        raise SystemExit("Unsupported LVA source or local changes. No edits made.")
    delayed = original.replace(READ, HOLD + READ)
    patched = delayed.replace(WRITE, FADE)
    state = {original: "stock", delayed: "delay only", patched: "fade installed"}.get(text)
    if not state:
        raise SystemExit("Unexpected partial patch")
    print(path, state)
    if action == "status":
        return
    target = (patched if action == "apply" else original).encode()
    if target == before:
        return
    compile(target, str(path), "exec")
    backup = path.with_suffix(".py.pre-release-delay")
    if not os.path.lexists(backup):
        with backup.open("xb") as stream:
            stream.write(original.encode())
    if backup.is_symlink() or backup.read_bytes() != original.encode():
        raise SystemExit("Backup mismatch. Module left untouched.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(target)
            tmp.flush()
            os.fchmod(tmp.fileno(), stat.S_IMODE(path.stat().st_mode))
            if path.read_bytes() != before:
                raise SystemExit("Module changed during update")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    print("Updated. Restart the LVA user service.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "apply", "remove"])
    args = parser.parse_args()
    import linux_voice_assistant.sendspin.pulse_stream_ducker as module
    change(Path(module.__file__), args.action)
