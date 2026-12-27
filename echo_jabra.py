"""Project ECHO • Jabra Speak 750 USB status bridge.
Run with LVA's venv. Default is a passive preview. --live is experimental.
Do not use live during calls. Verify actual microphone privacy separately.
"""
import argparse
import asyncio
import fcntl
import json
import os
from pathlib import Path
import signal
import time

URL = "ws://127.0.0.1:6055/v2"
MODES = {"wake_word": 1, "listening": 1, "speech_detected": 1,
         "thinking": 8, "tts": 1, "announce": 1}


class Status:
    def __init__(self):
        self.link = "unknown"
        self.unmuted = False
        self.state = "idle"

    def update(self, msg):
        event = msg.get("event")
        data = msg.get("data", {})
        if event == "state":
            self.state = data.get("state", "idle")
        elif event == "mute_status":
            self.unmuted = data.get("status") == "unmuted"
        elif event == "lva_status":
            self.link = data.get("status", "unknown")
            if self.link != "connected":
                self.state = "idle"
        else:
            return None
        mode = MODES.get(self.state, 0) if self.link in ("starting", "started", "connected") and self.unmuted else 0
        return mode


def open_jabra():
    matches = []
    for p in Path("/sys/class/hidraw").glob("hidraw*"):
        if "HID_ID=0003:00000B0E:000024B0" in (p/"device/uevent").read_text().splitlines():
            matches.append(p)
    if len(matches) != 1:
        raise OSError(f"Expected one USB Speak 750, found {len(matches)}")
    p, = matches
    fd = os.open("/dev/" + p.name, os.O_WRONLY | os.O_NOFOLLOW)
    try:
        # Linux HIDIOCGRAWINFO checks the opened device even if numbering changed.
        import struct
        info = fcntl.ioctl(fd, 0x80084803, bytes(8))
        if struct.unpack("=IHH", info) != (3, 0x0b0e, 0x24b0):
            raise OSError("Unexpected HID identity")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise


def send(fd, mode):
    if mode not in (0, 1, 8):
        raise ValueError("Unsupported mode")
    if os.write(fd, bytes([2, mode, 0])) != 3:
        raise OSError("Short HID write")


DEFAULT_DELAY_MS = 250


async def session(ws, live, delay_ms=DEFAULT_DELAY_MS):
    hello = json.loads(await asyncio.wait_for(ws.recv(), 5))
    if hello.get("event") != "hello" or hello.get("data", {}).get("api_version") != "v2":
        raise ValueError("Expected LVA v2 hello")
    status = Status()
    last = 0
    pending = False
    deadline = None
    fd = None
    print("LVA v2 ready", flush=True)
    try:
        if live:
            fd = open_jabra()
            print("Speak 750 opened", flush=True)
            for phase in ("started", "connected"):
                await ws.send(json.dumps({"event": "peripheral_status", "data": {"status": phase}}))
        while True:
            try:
                timeout = max(0, deadline - time.monotonic()) if deadline else None
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout))
            except asyncio.TimeoutError:
                if pending:
                    pending = False
                    send(fd, 1)
                    last = 1
                    deadline = time.monotonic() + 120
                    continue
                if live:
                    send(fd, 0)
                last = 0
                deadline = None
                status.state = "idle"
                continue
            mode = status.update(msg)
            if mode is None:
                continue
            # Keep receiving state changes while Sendspin stops. Start one
            # deadline per wake, even when speech follows immediately.
            if (live and delay_ms and not last and mode == 1
                    and status.state in ("wake_word", "listening", "speech_detected")):
                if not pending:
                    pending = True
                    deadline = time.monotonic() + delay_ms / 1000
                continue
            if pending:
                pending = False
                deadline = None
            if not live:
                print(time.strftime("%T"), msg["event"], status.state,
                  status.link,
                  "unmuted" if status.unmuted else "muted/unknown",
                  f"→ 02 {mode:02x} 00", flush=True)
            if mode != last:
                if live:
                    send(fd, mode)
                last = mode
                deadline = time.monotonic() + 120 if mode else None
    finally:
        if fd is not None:
            try:
                if last:
                    send(fd, 0)
            finally:
                os.close(fd)


async def main(live, delay_ms):
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException
    if live and os.geteuid() == 0:
        raise SystemExit("Run as the regular user with device-specific access")
    print(f"LIVE • experimental call indicators • wake delay {delay_ms} ms" if live else "PREVIEW • no HID access or LVA commands", flush=True)
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    while True:
        try:
            async with connect(URL, proxy=None, open_timeout=5, close_timeout=2,
                               ping_interval=10, ping_timeout=5) as ws:
                await session(ws, live, delay_ms)
        except PermissionError:
            print("Permission denied. Check the Jabra udev rule.", flush=True)
            await asyncio.sleep(10)
        except (OSError, WebSocketException, ValueError) as exc:
            print(f"{exc} • retry in 3s", flush=True)
            await asyncio.sleep(3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="write experimental call indicators")
    parser.add_argument("--wake-delay-ms", type=int, default=os.getenv("ECHO_JABRA_DELAY_MS", str(DEFAULT_DELAY_MS)),
                        help="Delay first listening indicator by 0–2000 ms (default 250)")
    args = parser.parse_args()
    if not 0 <= args.wake_delay_ms <= 2000:
        parser.error("--wake-delay-ms must be between 0 and 2000")
    try:
        asyncio.run(main(args.live, args.wake_delay_ms))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
