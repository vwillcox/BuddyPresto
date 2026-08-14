# BLE side of the bridge: a Nordic UART peripheral the Claude desktop app
# can connect to.
#
# NOTE on encryption: the desktop asks devices to require LE Secure
# Connections bonding, but MicroPython only implements pairing/bonding on
# its NimBLE ports (ESP32/STM32/unix). The Presto's rp2 + btstack build has
# no pairing support, so this link is unencrypted and we report
# `"sec": false` in the status ack. Transcript snippets and tool hints are
# therefore sniffable by anyone in radio range — see the README.

import asyncio
import binascii
import machine

import aioble
import bluetooth

from .config import (
    ADV_INTERVAL_US,
    BLE_NAME_PREFIX,
    NUS_RX,
    NUS_SERVICE,
    NUS_TX,
    PREFERRED_MTU,
    RX_BUFFER,
)
from .protocol import LineReader, encode


def device_name():
    """`Claude Presto <4 hex>` — the prefix is what the desktop's device
    picker filters on, the suffix keeps two Prestos apart."""
    uid = binascii.hexlify(machine.unique_id()[-2:]).decode().upper()
    return "%s %s" % (BLE_NAME_PREFIX, uid)


class Bridge:
    def __init__(self, on_message):
        self._on_message = on_message
        self.name = device_name()
        self.connection = None
        self.rx_bytes = 0
        self.tx_bytes = 0

        self._reader = LineReader()
        self._outbox = []
        self._outbox_ready = asyncio.Event()

        service = aioble.Service(bluetooth.UUID(NUS_SERVICE))
        # Buffered + capture: buffered so a full MTU-sized write isn't
        # truncated to the 20-byte default, capture so back-to-back writes
        # queue up instead of overwriting each other.
        self._rx = aioble.BufferedCharacteristic(
            service,
            bluetooth.UUID(NUS_RX),
            write=True,
            write_no_response=True,
            capture=True,
            max_len=RX_BUFFER,
        )
        self._tx = aioble.Characteristic(
            service, bluetooth.UUID(NUS_TX), read=True, notify=True
        )
        aioble.register_services(service)

        for key, value in (("mtu", PREFERRED_MTU), ("gap_name", self.name)):
            try:
                aioble.config(**{key: value})
            except (ValueError, OSError):
                pass  # not every build accepts every knob

    # --- public -----------------------------------------------------------

    def connected(self):
        return self.connection is not None

    def send(self, obj):
        """Queue one JSON object. Dropped silently when nothing's
        connected — the desktop resends state on its next heartbeat."""
        if not self.connected():
            return False
        self._outbox.append(encode(obj))
        self._outbox_ready.set()
        return True

    async def run(self):
        while True:
            try:
                await self._serve_one()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print("[ble] error:", e)
                await asyncio.sleep_ms(500)

    # --- internals --------------------------------------------------------

    async def _serve_one(self):
        connection = await aioble.advertise(
            ADV_INTERVAL_US,
            name=self.name.encode(),
            services=[bluetooth.UUID(NUS_SERVICE)],
        )
        print("[ble] connected:", connection.device)
        self.connection = connection
        self._reader = LineReader()
        self._outbox = []

        tasks = (
            asyncio.create_task(self._rx_task()),
            asyncio.create_task(self._tx_task(connection)),
        )
        try:
            await connection.disconnected(timeout_ms=None)
        finally:
            for task in tasks:
                task.cancel()
            self.connection = None
            print("[ble] disconnected")

    async def _rx_task(self):
        while True:
            _, data = await self._rx.written()
            if not data:
                continue
            self.rx_bytes += len(data)
            for obj in self._reader.feed(data):
                try:
                    self._on_message(obj)
                except Exception as e:
                    print("[ble] handler:", e)

    async def _tx_task(self, connection):
        while True:
            if not self._outbox:
                self._outbox_ready.clear()
                await self._outbox_ready.wait()
                continue
            payload = self._outbox.pop(0)
            # A notification carries at most MTU - 3 bytes; anything longer
            # is silently truncated, so fragment it ourselves. The desktop
            # reassembles on newlines.
            mtu = connection.mtu or 23
            chunk = min(max(mtu - 3, 20), 180)
            for start in range(0, len(payload), chunk):
                try:
                    self._tx.notify(connection, payload[start:start + chunk])
                except (OSError, ValueError) as e:
                    print("[ble] notify failed:", e)
                    return
                self.tx_bytes += chunk
                # Let the stack drain before the next fragment.
                await asyncio.sleep_ms(4)
