"""Lifecycle smoke tests for starting, stopping, and restarting both servers."""

import asyncio
from pathlib import Path

from core.runtime import start_runtime
from data import database as db

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_binds_loopback_and_restarts_cleanly(tmp_path):
    config_path = tmp_path / "config.xml"
    config_path.write_text(
        """<Config>
  <LoginServer><IP>0.0.0.0</IP><WANIP>0.0.0.0</WANIP><Port>0</Port></LoginServer>
  <GameServer><IP>0.0.0.0</IP><WANIP>0.0.0.0</WANIP><Port>0</Port></GameServer>
  <RPC><IP>0.0.0.0</IP><WANIP>0.0.0.0</WANIP><Port>0</Port></RPC>
</Config>""",
        encoding="utf-8",
    )

    async def exercise_lifecycle():
        runtime = await start_runtime(
            config_path,
            ROOT / "bin",
            sqlite_path=tmp_path / "server.sqlite3",
            loopback_only=True,
        )
        assert runtime.config.ls.ip == "127.0.0.1"
        assert runtime.config.gs.ip == "127.0.0.1"
        login_socket = runtime.login_server._server.sockets[0]
        game_socket = runtime.game_server._server.sockets[0]
        assert login_socket.getsockname()[0] == "127.0.0.1"
        assert game_socket.getsockname()[0] == "127.0.0.1"
        reader, writer = await asyncio.open_connection("127.0.0.1", login_socket.getsockname()[1])
        await runtime.close()
        await runtime.close()
        assert not runtime.login_server._client_tasks
        assert b"SERVER CONNECTED" in await reader.read()
        assert await reader.read() == b""
        writer.close()
        assert db.db is None

        restarted = await start_runtime(
            config_path,
            ROOT / "bin",
            sqlite_path=tmp_path / "server.sqlite3",
            loopback_only=True,
        )
        await restarted.close()
        assert db.db is None

    asyncio.run(exercise_lifecycle())
