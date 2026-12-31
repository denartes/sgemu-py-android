import asyncio
import json
import threading
from types import SimpleNamespace

import pytest

import android_server
from core import diagnostics
from core.packet import PacketError
from data.login_queue import LoginQueue
from game_server import handlers as game_handlers
from game_server.client import GClient
from login_server import handlers as login_handlers
from login_server.client import LClient
from login_server.server import LoginServer
from sg.config import ConfigData, GameServerConfig, LoginServerConfig, RPCConfig
from sg.sg_packet import SGPacket, build_length_prefix


@pytest.fixture(autouse=True)
def stop_capture():
    diagnostics.stop()
    yield
    diagnostics.stop()


def test_dispatch_outcomes_and_redaction():
    login_handlers.register_handlers()
    game_handlers.register_handlers()
    client = SimpleNamespace(diagnostic_id="connection", temp_user=None)
    secret = "private-password"
    diagnostics.start("payload")

    async def failing_handler(_client, _packet):
        raise ValueError(secret)

    async def exercise():
        await diagnostics.dispatch(
            "game", client, SGPacket.from_ref(bytes([0x0E, 99])), game_handlers.HANDLERS
        )
        await diagnostics.dispatch(
            "login",
            client,
            SGPacket.from_ref(bytes([1]) + secret.encode()),
            login_handlers.HANDLERS,
        )
        with pytest.raises(PacketError):
            await diagnostics.dispatch(
                "login", client, SGPacket.from_ref(bytes([3, 5])), login_handlers.HANDLERS
            )
        with pytest.raises(ValueError):
            await diagnostics.dispatch(
                "login",
                client,
                SGPacket.from_ref(bytes([3]) + secret.encode()),
                {3: failing_handler},
            )
        await diagnostics.dispatch(
            "login", client, SGPacket.from_ref(bytes([4])), login_handlers.HANDLERS
        )

    asyncio.run(exercise())
    android_server.annotate_capture("opened lobby")
    diagnostics.stop()
    raw = android_server.export_capture()
    assert secret not in raw and secret.encode().hex() not in raw
    events = json.loads(raw)["events"]
    assert [event.get("outcome") for event in events[:-1]] == [
        "unsupported_subcommand",
        "unknown_opcode",
        "malformed",
        "handler_exception",
        "ignored",
    ]
    assert events[0]["subcommand"] == "0x63"
    assert events[2]["opcode_name"] == "CM_LOGIN"
    assert events[3]["error_type"] == "ValueError"
    assert events[-1]["text"] == "opened lobby"


def test_limits_session_control_and_payload_allowlist():
    session_id = android_server.start_capture("payload")
    assert android_server.capture_active()
    with pytest.raises(RuntimeError):
        android_server.start_capture()
    diagnostics.packet("login", "c", "incoming", 3, 4, "processed", payload=b"secret")
    diagnostics.packet("game", "c", "incoming", 0x58, 4, "processed", payload=b"\x00\x01\x00\x02")
    android_server.stop_capture()
    result = json.loads(android_server.export_capture())
    assert result["session_id"] == session_id and result["stopped_at"]
    assert result["events"][0]["payload_redacted"]
    assert result["events"][1]["payload_hex"] == "00010002"
    assert android_server.start_capture() != session_id
    android_server.stop_capture()

    capture = diagnostics.Capture(max_events=2, max_bytes=4096)
    for i in range(5):
        capture.record({"n": i})
        capture._queue.join()
    capture.stop()
    result = json.loads(capture.export())
    assert [event["n"] for event in result["events"]] == [3, 4]
    assert result["evicted_events"] == 3


def test_login_packets_and_frame_errors_are_captured():
    async def exercise():
        cfg = ConfigData(
            ls=LoginServerConfig("127.0.0.1", "127.0.0.1", 0),
            gs=GameServerConfig("127.0.0.1", "127.0.0.1", 0),
            rpc=RPCConfig("127.0.0.1", "127.0.0.1", 0),
        )
        server = LoginServer(cfg, LoginQueue())
        await server.start()
        try:
            port = server._server.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            await reader.read(256)
            writer.write(build_length_prefix(b"\x00"))
            await writer.drain()
            await reader.read(256)
            writer.write(b"\xbb\x00\x01")
            await writer.drain()
            await reader.read()
            writer.close()
            await writer.wait_closed()
        finally:
            await server.close()

    diagnostics.start()
    asyncio.run(exercise())
    diagnostics.stop()
    events = json.loads(diagnostics.export())["events"]
    assert any(e["direction"] == "outgoing" and e["opcode"] == "0x7E" for e in events)
    assert any(e["direction"] == "outgoing" and e["opcode"] == "0x00" for e in events)
    assert any(e["direction"] == "incoming" and e["outcome"] == "processed" for e in events)
    assert any(e["outcome"] == "malformed" and e["error_type"] == "frame_error_-2" for e in events)
    assert len({e["connection_id"] for e in events}) == 1


def test_game_ping_response_and_send_failure():
    class Writer:
        fail = False

        def get_extra_info(self, _key):
            return None

        def write(self, _raw):
            if self.fail:
                raise ConnectionError("do not export exception text")

        async def drain(self):
            pass

    async def exercise():
        writer = Writer()
        client = GClient(None, None, writer, LoginQueue())
        game_handlers.register_handlers()
        await diagnostics.dispatch(
            "game",
            client,
            SGPacket.from_ref(bytes([0x58, 0, 1, 0, 2])),
            game_handlers.HANDLERS,
        )
        writer.fail = True
        outgoing = SGPacket()
        outgoing.write_header(0x56)
        with pytest.raises(ConnectionError):
            await client.send(outgoing)

    diagnostics.start("payload")
    asyncio.run(exercise())
    diagnostics.stop()
    result = diagnostics.export()
    events = json.loads(result)["events"]
    assert "do not export exception text" not in result
    assert events[0]["direction"] == "outgoing" and events[0]["opcode_name"] == "SM_PONG"
    assert events[1]["direction"] == "incoming" and events[1]["payload_hex"] == "00010002"
    assert events[2]["outcome"] == "send_exception"


def test_authentication_payload_is_redacted(monkeypatch):
    class LoginClient:
        diagnostic_id = "login"

        async def send(self, _packet):
            pass

    secret = "sensitive-password"
    monkeypatch.setattr(login_handlers.M, "login", lambda *_args: (-4, "failed", ""))
    login_handlers.register_handlers()
    diagnostics.start("payload")
    data = b"\x03\x04user" + bytes([len(secret)]) + secret.encode()
    asyncio.run(
        diagnostics.dispatch(
            "login", LoginClient(), SGPacket.from_ref(data), login_handlers.HANDLERS
        )
    )
    diagnostics.stop()
    result = diagnostics.export()
    assert secret not in result and secret.encode().hex() not in result
    event = json.loads(result)["events"][0]
    assert event["outcome"] == "rejected" and event["payload_redacted"]


def test_snapshot_completes_while_events_arrive():
    capture = diagnostics.Capture(max_events=20)
    capture.record({"n": "before"})
    done = threading.Event()

    def produce():
        while not done.is_set():
            capture.record({"n": "traffic"})

    producer = threading.Thread(target=produce)
    producer.start()
    result = []
    exporter = threading.Thread(target=lambda: result.append(json.loads(capture.export())))
    exporter.start()
    exporter.join(timeout=5)
    completed_during_traffic = not exporter.is_alive()
    done.set()
    producer.join(timeout=5)
    capture.stop()
    exporter.join(timeout=5)
    assert completed_during_traffic and result[0]["session_id"] == capture.id


def test_in_flight_packet_does_not_move_to_a_new_session():
    async def exercise():
        entered = asyncio.Event()
        resume = asyncio.Event()

        async def handler(_client, _packet):
            entered.set()
            await resume.wait()

        diagnostics.start()
        task = asyncio.create_task(
            diagnostics.dispatch(
                "login",
                SimpleNamespace(diagnostic_id="c"),
                SGPacket.from_ref(b"\x00"),
                {0: handler},
            )
        )
        await entered.wait()
        diagnostics.stop()
        new_id = diagnostics.start()
        resume.set()
        await task
        diagnostics.stop()
        result = json.loads(diagnostics.export())
        assert result["session_id"] == new_id
        assert result["events"] == []

    asyncio.run(exercise())


def test_gameplay_decoded_fields_are_safe_and_configurable():
    client = SimpleNamespace(diagnostic_id="game")
    game_handlers.register_handlers()
    diagnostics.start("fields")

    async def unsupported(_client, _packet):
        return "unsupported_subcommand"

    async def exercise():
        await diagnostics.dispatch(
            "game",
            client,
            SGPacket.from_ref(
                bytes([0x80, 0, 0, 0, 0, 0, 0, 0x16]) + b"\x00\x00\x00\x2a\xff\xfe\x00\x03"
            ),
            game_handlers.HANDLERS,
        )
        await diagnostics.dispatch(
            "game",
            client,
            SGPacket.from_ref(bytes([0x2E]) + b"\x00\x01\x86\xa0\x00\x0a\x00\x14\x00\x00"),
            game_handlers.HANDLERS,
        )
        await diagnostics.dispatch(
            "game",
            client,
            SGPacket.from_ref(bytes([0x2A, 2, 8]) + b"private chat"),
            game_handlers.HANDLERS,
        )
        await diagnostics.dispatch(
            "game", client, SGPacket.from_ref(bytes([0x0E, 99])), {0x0E: unsupported}
        )

    originals = {op: game_handlers.HANDLERS[op] for op in (0x80, 0x2E, 0x2A)}
    for op in originals:
        game_handlers.HANDLERS[op] = lambda *_: _async_none()
    try:
        asyncio.run(exercise())
    finally:
        game_handlers.HANDLERS.update(originals)
    diagnostics.stop()
    exported = diagnostics.export()
    events = json.loads(exported)["events"]
    assert events[0]["decoded_fields"] == {"command_type": "move", "unit_id": 42, "x": -2, "y": 3}
    assert events[1]["decoded_fields"] == {
        "command_type": "map_change",
        "map_id": 100000,
        "x": 10,
        "y": 20,
    }
    assert events[2]["decoded_fields"] == {"command_type": "chat", "channel": 2}
    assert events[3]["outcome"] == "unsupported_subcommand"
    assert events[3]["subcommand"] == "0x63"
    assert events[3]["decoded_fields"] == {"command_type": "game_enter", "action": 99}
    assert "private chat" not in exported
    assert android_server.start_capture("metadata")
    diagnostics.packet("game", "g", "incoming", 0x80, 15, "processed")
    android_server.stop_capture()
    assert "decoded_fields" not in json.loads(android_server.export_capture())["events"][0]


async def _async_none():
    return None


class _Writer:
    def __init__(self):
        self.packets = []

    def get_extra_info(self, _key):
        return None

    def write(self, data):
        self.packets.append(bytes(data))

    async def drain(self):
        pass


def test_send_bytes_unchanged_with_capture_for_framed_and_raw_packets():
    async def send_client(client_type, raw=False, headerless=False):
        writer = _Writer()
        client = client_type(None, None, writer, LoginQueue())
        if raw:
            packet = SGPacket()
            packet.write_bytes(b"\x01\x02")
        elif headerless:
            packet = SGPacket()
            packet.write_bytes(b"\x01\x00\x00\x00\x02")
        else:
            packet = SGPacket()
            packet.write_header(0x16)
            packet.write_bytes(b"\x00\x01")
            packet.w_skip(2)
        await client.send_raw(packet) if raw else await client.send(packet)
        return writer.packets, client.key

    async def exercise():
        no_capture = {}
        with_capture = {}
        for cls in (LClient, GClient):
            no_capture[cls.__name__] = await send_client(cls)
            no_capture[cls.__name__ + "_raw"] = await send_client(cls, raw=True)
        no_capture["game_headerless"] = await send_client(GClient, headerless=True)
        diagnostics.start("fields")
        for cls in (LClient, GClient):
            with_capture[cls.__name__] = await send_client(cls)
            with_capture[cls.__name__ + "_raw"] = await send_client(cls, raw=True)
        with_capture["game_headerless"] = await send_client(GClient, headerless=True)
        diagnostics.stop()
        assert with_capture == no_capture
        events = json.loads(diagnostics.export())["events"]
        raw_events = [e for e in events if e["payload_size"] == 2]
        assert len(raw_events) == 2
        assert all(e["opcode"] is None and e["outcome"] == "sent" for e in raw_events)
        headerless = [e for e in events if e["payload_size"] == 5]
        assert len(headerless) == 1
        assert headerless[0]["opcode"] is None

    asyncio.run(exercise())


def test_annotation_returns_explicit_result_and_session_id(monkeypatch):
    assert not android_server.annotate_capture("nothing active")
    session_id = diagnostics.start()
    assert android_server.annotate_capture("manual action")
    diagnostics.stop()
    event = json.loads(diagnostics.export())["events"][0]
    assert event["session_id"] == session_id

    capture = diagnostics.Capture()
    monkeypatch.setattr(capture, "record", lambda _event: False)
    monkeypatch.setattr(diagnostics, "_capture", capture)
    assert not android_server.annotate_capture("queue full")
    capture.stop()
