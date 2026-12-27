import asyncio
import json
import unittest
from unittest.mock import patch, AsyncMock
import echo_jabra as bridge


def event(key, value):
    return {"event": key, "data": {"state" if key == "state" else "status": value}}


class TestBridge(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.s = bridge.Status()
        self.s.update(event("lva_status", "starting"))

    def test_stale_startup(self):
        self.s.update(event("mute_status", "unmuted"))
        states = "wake_word listening speech_detected thinking tts idle announce pipeline_error wake_word_rejected other"
        self.assertEqual([self.s.update(event("state", x)) for x in states.split()],
                         [1, 1, 1, 8, 1, 0, 1, 0, 0, 0])

    def test_disconnect(self):
        self.s.update(event("mute_status", "unmuted"))
        self.assertEqual(self.s.update(event("state", "listening")), 1)
        self.assertEqual(self.s.update(event("lva_status", "disconnected")), 0)
        self.assertEqual(self.s.update(event("state", "tts")), 0)

    def test_mute(self):
        self.assertEqual(self.s.update(event("state", "listening")), 0)
        self.assertEqual(self.s.update(event("mute_status", "unmuted")), 1)
        self.assertEqual(self.s.update(event("mute_status", "muted")), 0)
        self.assertEqual(self.s.update(event("state", "tts")), 0)

    def test_forbidden_outputs(self):
        for n in (2, 4, 9, 255):
            with self.assertRaises(ValueError):
                bridge.send(-1, n)

    async def test_session(self):
        rows = [{"event": "hello", "data": {"api_version": "v2"}},
                event("lva_status", "starting"), event("mute_status", "unmuted"),
                event("state", "listening"), event("state", "speech_detected"),
                event("state", "thinking"), event("state", "tts")]
        for live in (True, False):
            ws = AsyncMock()
            ws.recv.side_effect = list(map(json.dumps, rows)) + [EOFError()]
            with patch.object(bridge, "open_jabra", return_value=111) as op, \
                 patch.object(bridge.os, "write", return_value=3) as write, \
                 patch.object(bridge.os, "close") as close, patch("builtins.print"):
                with self.assertRaises(EOFError):
                    await bridge.session(ws, live, delay_ms=0)
                self.assertEqual(op.call_count, int(live))
                self.assertEqual(close.call_count, int(live))
                self.assertEqual(ws.send.await_count, 2 if live else 0)
                self.assertEqual([x.args[1] for x in write.call_args_list],
                                 [bytes([2,n,0]) for n in ([1,8,1,0] if live else [])])

    async def delayed_run(self, follow, expected):
        ws = AsyncMock()
        q = asyncio.Queue()
        ws.recv = q.get
        for row in [{"event": "hello", "data": {"api_version": "v2"}},
                    event("lva_status", "starting"), event("mute_status", "unmuted"),
                    event("state", "wake_word"), event("state", "listening"), follow]:
            q.put_nowait(json.dumps(row))
        calls = []
        loop = asyncio.get_running_loop()
        with patch.object(bridge, "open_jabra", return_value=111), \
             patch.object(bridge.os, "close"), patch("builtins.print"), \
             patch.object(bridge, "send", side_effect=lambda fd, m: calls.append((m, loop.time()))):
            start = loop.time()
            task = asyncio.create_task(bridge.session(ws, True))
            try:
                await asyncio.sleep(0.4)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
        self.assertEqual([m for m, _ in calls], expected)
        if expected == [1, 0]:
            self.assertEqual(bridge.DEFAULT_DELAY_MS, 250)
            self.assertGreaterEqual(calls[0][1] - start, 0.245)

    async def test_one_delayed_on_then_cleanup(self):
        await self.delayed_run(event("state", "speech_detected"), [1, 0])

    async def test_cancel_before_activation(self):
        for row in (event("state", "idle"), event("mute_status", "muted"),
                    event("lva_status", "disconnected"), event("state", "pipeline_error")):
            with self.subTest(row=row):
                await self.delayed_run(row, [])

    async def test_thinking_supersedes_pending_wake(self):
        await self.delayed_run(event("state", "thinking"), [8, 0])
