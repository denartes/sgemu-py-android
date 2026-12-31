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
