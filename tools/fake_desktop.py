"""Pretend to be the Claude desktop app, so the board can be tested
without turning on developer mode (or waiting for a real prompt).

    pip3 install bleak
    python3 tools/fake_desktop.py              # cycle through scenarios
    python3 tools/fake_desktop.py --prompt     # ...including permission prompts
    python3 tools/fake_desktop.py --push DIR   # exercise the folder push

It speaks the same wire protocol as the real thing: Nordic UART, one JSON
object per line, heartbeat every couple of seconds, `time`/`owner` on
connect, and a `status` poll. Whatever the device sends back is printed.
"""

import argparse
import asyncio
import base64
import json
import os
import time

from bleak import BleakClient, BleakScanner

NUS = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"  # we write here
TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"  # device notifies here

SCENARIOS = [
    {"total": 0, "running": 0, "waiting": 0, "msg": "idle", "entries": []},
    {"total": 1, "running": 1, "waiting": 0, "msg": "reading main.py",
     "entries": ["10:39 reading src/main.py"]},
    {"total": 4, "running": 3, "waiting": 0, "msg": "yarn test",
     "entries": ["10:41 yarn test --watch", "10:39 reading src/main.py"]},
    {"total": 2, "running": 1, "waiting": 1, "msg": "approve: Bash",
     "entries": ["10:42 git push", "10:41 yarn test"],
     "prompt": {"id": "req_fake_1", "tool": "Bash", "hint": "rm -rf /tmp/foo"}},
]


class Fake:
    def __init__(self, client, args):
        self.client = client
        self.args = args
        self.buf = b""
        self.tokens = 120_000
        self.acks = asyncio.Queue()
        self.answered = set()

    # --- transport --------------------------------------------------------

    async def send(self, obj):
        line = (json.dumps(obj) + "\n").encode()
        chunk = max(20, (self.client.mtu_size or 23) - 3)
        for i in range(0, len(line), chunk):
            await self.client.write_gatt_char(RX, line[i:i + chunk], response=False)
        print("->", json.dumps(obj)[:110])

    def on_notify(self, _handle, data):
        self.buf += data
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                print("<- (unparseable)", line[:80])
                continue
            print("<-", json.dumps(obj)[:200])
            if obj.get("cmd") == "permission":
                self.answered.add(obj.get("id"))
            if "ack" in obj:
                self.acks.put_nowait(obj)

    async def expect_ack(self, name, timeout=5.0):
        try:
            obj = await asyncio.wait_for(self.acks.get(), timeout)
        except asyncio.TimeoutError:
            raise SystemExit("timed out waiting for ack:%s" % name)
        if obj.get("ack") != name or not obj.get("ok"):
            raise SystemExit("bad ack for %s: %s" % (name, obj))
        return obj

    # --- the session ------------------------------------------------------

    async def hello(self):
        offset = -int(time.timezone if not time.localtime().tm_isdst else time.altzone)
        await self.send({"time": [int(time.time()), offset]})
        await self.send({"cmd": "owner", "name": self.args.owner})
        await self.expect_ack("owner")

    async def heartbeat_loop(self):
        i = 0
        while True:
            scenario = dict(SCENARIOS[i % len(SCENARIOS)])
            if scenario.get("prompt"):
                if not self.args.prompt:
                    scenario.pop("prompt")
                    scenario["waiting"] = 0
                else:
                    # A fresh id each time round, so it looks like a new
                    # decision rather than a stale one.
                    scenario["prompt"] = dict(scenario["prompt"],
                                              id="req_fake_%d" % i)
            self.tokens += 4_000
            scenario["tokens"] = self.tokens
            scenario["tokens_today"] = self.tokens - 100_000

            # Hold on a prompt until the device answers (or 30s pass).
            if scenario.get("prompt"):
                deadline = time.time() + 30
                pid = scenario["prompt"]["id"]
                while time.time() < deadline and pid not in self.answered:
                    await self.send(scenario)
                    await asyncio.sleep(2)
                scenario.pop("prompt")
                scenario["waiting"] = 0
                await self.send(scenario)
            else:
                await self.send(scenario)
            await asyncio.sleep(self.args.interval)
            i += 1

    async def status_loop(self):
        while True:
            await asyncio.sleep(5)
            await self.send({"cmd": "status"})

    async def push(self, folder):
        files = sorted(f for f in os.listdir(folder)
                       if os.path.isfile(os.path.join(folder, f))
                       and not f.startswith("."))
        blobs = {f: open(os.path.join(folder, f), "rb").read() for f in files}
        name = os.path.basename(os.path.abspath(folder))
        manifest = blobs.get("manifest.json")
        if manifest:
            try:
                name = json.loads(manifest).get("name", name)
            except ValueError:
                pass

        total = sum(len(b) for b in blobs.values())
        print("pushing %s: %d files, %d bytes" % (name, len(blobs), total))
        started = time.time()
        await self.send({"cmd": "char_begin", "name": name, "total": total})
        await self.expect_ack("char_begin")
        for path, blob in blobs.items():
            await self.send({"cmd": "file", "path": path, "size": len(blob)})
            await self.expect_ack("file")
            for i in range(0, len(blob), self.args.chunk):
                piece = base64.b64encode(blob[i:i + self.args.chunk]).decode()
                await self.send({"cmd": "chunk", "d": piece})
                await self.expect_ack("chunk", timeout=10)
            await self.send({"cmd": "file_end"})
            await self.expect_ack("file_end")
        await self.send({"cmd": "char_end"})
        await self.expect_ack("char_end")
        print("pushed in %.1fs (%.0f B/s)" % (time.time() - started,
                                              total / (time.time() - started)))


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="Claude", help="device name prefix to look for")
    ap.add_argument("--owner", default="Maker")
    ap.add_argument("--interval", type=float, default=3.0, help="seconds between scenarios")
    ap.add_argument("--prompt", action="store_true", help="include permission prompts")
    ap.add_argument("--push", metavar="DIR", help="push a folder, then keep going")
    ap.add_argument("--chunk", type=int, default=180, help="bytes per chunk before base64")
    ap.add_argument("--timeout", type=float, default=15.0, help="scan timeout")
    args = ap.parse_args()

    print("scanning for a device called %s*..." % args.name)
    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: (d.name or "").startswith(args.name)
        or NUS in [str(u).lower() for u in adv.service_uuids],
        timeout=args.timeout,
    )
    if not device:
        raise SystemExit("no device found — is the board advertising?")
    print("found", device.name, device.address)

    async with BleakClient(device) as client:
        fake = Fake(client, args)
        await client.start_notify(TX, fake.on_notify)
        print("connected, mtu", client.mtu_size)
        await fake.hello()

        if args.push:
            await fake.push(args.push)

        await asyncio.gather(fake.heartbeat_loop(), fake.status_loop())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nbye")
