"""Bounded, opt-in protocol capture, independent of server lifecycle."""

from __future__ import annotations

import json
import logging
import queue
import threading
import uuid
from collections import deque
from datetime import datetime, timezone

from core.packet import PacketError
from sg.opcodes import Game, Login

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Capture:
    def __init__(
        self, verbosity: str = "metadata", max_events: int = 2000, max_bytes: int = 1_000_000
    ) -> None:
        if verbosity not in ("metadata", "fields", "payload"):
            raise ValueError("verbosity must be metadata, fields, or payload")
        if not 1 <= max_events <= 10000 or not 4096 <= max_bytes <= 4_000_000:
            raise ValueError("capture limits out of range")
        self.id = uuid.uuid4().hex
        self.started_at = _now()
        self.stopped_at = None
        self.verbosity = verbosity
        self.max_events = max_events
        self.max_bytes = max_bytes
        self._queue = queue.Queue(maxsize=1024)
        self._gate = threading.Lock()
        self._storage_lock = threading.Lock()
        self._events: deque[tuple[dict, int]] = deque()
        self._bytes = 0
        self._dropped = 0
        self._evicted = 0
        self._active = True
        self._worker = threading.Thread(target=self._consume, name="diagnostics", daemon=True)
        self._worker.start()

    def record(self, event: dict) -> bool:
        # Never wait for capture control, serialization, or storage on the packet path.
        if not self._gate.acquire(blocking=False):
            self._dropped += 1
            return False
        try:
            if self._active:
                try:
                    self._queue.put_nowait(event)
                    return True
                except queue.Full:
                    self._dropped += 1
            return False
        finally:
            self._gate.release()

    def _consume(self) -> None:
        while True:
            event = self._queue.get()
            try:
                if event is None:
                    return
                if isinstance(event, threading.Event):
                    event.set()
                    continue
                size = len(json.dumps(event, ensure_ascii=True).encode("utf-8")) + 2
                with self._storage_lock:
                    while self._events and (
                        len(self._events) >= self.max_events or self._bytes + size > self.max_bytes
                    ):
                        _, old_size = self._events.popleft()
                        self._bytes -= old_size
                        self._evicted += 1
                    if size <= self.max_bytes:
                        self._events.append((event, size))
                        self._bytes += size
                    else:
                        self._evicted += 1
            finally:
                self._queue.task_done()

    def stop(self) -> None:
        with self._gate:
            if not self._active:
                return
            self._active = False
            self.stopped_at = _now()
        self._queue.put(None)
        self._worker.join()

    def export(self) -> str:
        marker = threading.Event()
        with self._gate:
            if self._active:
                self._queue.put(marker)
            else:
                marker = None
        if marker is not None:
            marker.wait()
        else:
            self._worker.join()
        with self._storage_lock:
            result = {
                "format_version": 1,
                "session_id": self.id,
                "started_at": self.started_at,
                "stopped_at": self.stopped_at,
                "verbosity": self.verbosity,
                "dropped_events": self._dropped,
                "evicted_events": self._evicted,
                "events": [event for event, _ in self._events],
            }
            return json.dumps(result, ensure_ascii=True)


_control_lock = threading.Lock()
_capture: Capture | None = None


def start(verbosity: str = "metadata", max_events: int = 2000, max_bytes: int = 1_000_000) -> str:
    global _capture
    with _control_lock:
        if _capture is not None and _capture._active:
            raise RuntimeError("A diagnostic capture is already active")
        _capture = Capture(verbosity, max_events, max_bytes)
        return _capture.id


def stop() -> None:
    with _control_lock:
        if _capture is not None:
            _capture.stop()


def active() -> bool:
    return _capture is not None and _capture._active


def export() -> str:
    capture = _capture
    if capture is None:
        raise RuntimeError("No diagnostic capture available")
    return capture.export()


def annotate(text: str) -> bool:
    capture = _capture
    if capture is None or not capture._active:
        raise RuntimeError("No diagnostic capture active")
    text = text.strip()
    if not text or len(text) > 512:
        raise ValueError("Annotation must contain 1 to 512 characters")
    recorded = capture.record(
        {"timestamp": _now(), "type": "annotation", "text": text, "session_id": capture.id}
    )
    if not recorded:
        raise RuntimeError("Diagnostic capture queue is full or no longer active")
    return True


def _name(server: str, direction: str, op: int | None) -> str | None:
    cls = Login if server == "login" else Game
    prefixes = ("CM_", "CSM_", "CS_") if direction == "incoming" else ("SM_", "CSM_", "CS_")
    for prefix in prefixes:
        for name, value in vars(cls).items():
            if name.startswith(prefix) and value == op:
                return name
    return None


def packet(
    server: str,
    connection_id: str,
    direction: str,
    op: int | None,
    size: int,
    outcome: str,
    *,
    payload: bytes = b"",
    subcommand: int | None = None,
    error: str | None = None,
    timestamp: str | None = None,
    session_id: str | None = None,
) -> None:
    capture = _capture
    if capture is None or not capture._active or (session_id and capture.id != session_id):
        return
    event = {
        "timestamp": timestamp or _now(),
        "type": "packet",
        "server": server,
        "connection_id": connection_id,
        "direction": direction,
        "opcode": f"0x{op:02X}" if op is not None else None,
        "opcode_name": _name(server, direction, op),
        "payload_size": size,
        "outcome": outcome,
    }
    if subcommand is not None:
        event["subcommand"] = f"0x{subcommand:02X}"
    if error is not None:
        event["error_type"] = error
    if capture.verbosity in ("fields", "payload") and server == "game":
        event.update(_game_fields(direction, op, payload, subcommand))
    # Payload bytes remain limited to fixed-format game ping/pong messages.
    if capture.verbosity == "payload":
        if (
            server == "game"
            and (direction, op) in (("incoming", 0x58), ("outgoing", 0x56))
            and len(payload) == 4
        ):
            event["payload_hex"] = payload.hex()
        else:
            event["payload_redacted"] = True
    capture.record(event)


def _game_fields(direction: str, op: int | None, payload: bytes, subcommand: int | None) -> dict:
    """Decode bounded fixed-width gameplay values; never copy client strings."""
    if direction != "incoming" or op is None:
        return {}
    fields: dict[str, object] = {}
    if op == 0x80 and subcommand == 0x16 and len(payload) >= 15:
        fields = {
            "command_type": "move",
            "unit_id": int.from_bytes(payload[7:11], "big"),
            "x": int.from_bytes(payload[11:13], "big", signed=True),
            "y": int.from_bytes(payload[13:15], "big", signed=True),
        }
    elif op == 0x22 and len(payload) >= 4:
        fields = {"command_type": "unit_edit", "unit_id": int.from_bytes(payload[:4], "big")}
        if len(payload) >= 5:
            fields["items_remove_count"] = payload[4]
            equip_offset = 5 + payload[4] * 2
            if equip_offset < len(payload):
                fields["items_equip_count"] = payload[equip_offset]
    elif op == 0x2E and len(payload) >= 10:
        fields = {
            "command_type": "map_change",
            "map_id": int.from_bytes(payload[:4], "big"),
            "x": int.from_bytes(payload[4:6], "big", signed=True),
            "y": int.from_bytes(payload[6:8], "big", signed=True),
        }
    elif op == 0x23 and len(payload) >= 5:
        fields = {
            "command_type": "profile_request",
            "player_id": int.from_bytes(payload[1:5], "big"),
        }
    elif op == 0x25 and len(payload) >= 4:
        fields = {"command_type": "profile_leave", "point_allocations": list(payload[:4])}
    elif op == 0x2D and subcommand is not None:
        fields = {"command_type": "shop_request", "action": subcommand}
        if subcommand == 3 and len(payload) >= 9:
            fields["unit_id"] = int.from_bytes(payload[5:9], "big")
        elif subcommand == 2 and len(payload) >= 6:
            fields["shop_unit_id"] = payload[5]
    elif op == 0x0E and subcommand is not None:
        fields = {"command_type": "game_enter", "action": subcommand}
    elif op == 0x33 and len(payload) >= 4:
        fields = {
            "command_type": "lab_enter",
            "requested_id": int.from_bytes(payload[:4], "big", signed=True),
        }
    elif op == 0x58 and len(payload) == 4:
        fields = {
            "command_type": "ping",
            "ping_values": [
                int.from_bytes(payload[:2], "big", signed=True),
                int.from_bytes(payload[2:4], "big", signed=True),
            ],
        }
    elif op == 0x2A and subcommand is not None:
        fields = {"command_type": "chat", "channel": subcommand}
    return {"decoded_fields": fields} if fields else {}


async def write(server: str, client, raw: bytes, payload: bytes = b"") -> None:
    capture = _capture
    capturing = capture is not None and capture._active
    session_id = capture.id if capturing else None
    del capture
    framed = len(raw) >= 4 and raw[0] == 0xAA
    diagnostic_op = raw[3] if framed else None
    payload_size = max(0, len(raw) - 4) if framed else len(raw)
    try:
        client.writer.write(raw)
        await client.writer.drain()
    except Exception as exc:
        if capturing:
            packet(
                server,
                client.diagnostic_id,
                "outgoing",
                diagnostic_op,
                payload_size,
                "send_exception",
                error=type(exc).__name__,
                session_id=session_id,
            )
        raise
    if capturing:
        packet(
            server,
            client.diagnostic_id,
            "outgoing",
            diagnostic_op,
            payload_size,
            "sent",
            payload=payload,
            session_id=session_id,
        )


async def dispatch(server: str, client, p, handlers: dict) -> None:
    capture = _capture
    capturing = capture is not None and capture._active
    timestamp = _now() if capturing else None
    session_id = capture.id if capturing else None
    data = bytes(p.buffer[1:]) if capturing and server == "game" else b""
    del capture
    if not p.buffer:
        if capturing:
            packet(
                server,
                client.diagnostic_id,
                "incoming",
                None,
                0,
                "malformed",
                session_id=session_id,
            )
        if server == "login":
            return
    op = p.read_byte()
    fn = handlers.get(op)
    if fn is None:
        log.warning("unregistered %s opcode", server)
        if capturing:
            packet(
                server,
                client.diagnostic_id,
                "incoming",
                op,
                len(p.buffer) - 1,
                "unknown_opcode",
                payload=data,
                session_id=session_id,
            )
        return
    offsets = {
        ("login", 0x0B): 1,
        ("game", 0x0E): 1,
        ("game", 0x2A): 1,
        ("game", 0x2D): 5,
        ("game", 0x80): 7,
    }
    offset = offsets.get((server, op))
    subcommand = p.buffer[offset] if offset is not None and len(p.buffer) > offset else None
    try:
        outcome = await fn(client, p) or "processed"
    except Exception as exc:
        if capturing:
            packet(
                server,
                client.diagnostic_id,
                "incoming",
                op,
                len(p.buffer) - 1,
                "malformed" if isinstance(exc, PacketError) else "handler_exception",
                subcommand=subcommand,
                payload=data,
                error=type(exc).__name__,
                timestamp=timestamp,
                session_id=session_id,
            )
        raise
    if capturing:
        packet(
            server,
            client.diagnostic_id,
            "incoming",
            op,
            len(p.buffer) - 1,
            outcome,
            payload=data,
            subcommand=subcommand,
            timestamp=timestamp,
            session_id=session_id,
        )
