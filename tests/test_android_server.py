"""Exercise the Android Python bridge without requiring an Android device."""

import shutil
import time
from pathlib import Path

import android_server

ROOT = Path(__file__).resolve().parents[1]


def test_android_bridge_starts_stops_and_restarts(tmp_path):
    data_dir = tmp_path / "server_data"
    data_dir.mkdir()
    config_path = data_dir / "config.xml"
    config_path.write_text(
        """<Config>
  <LoginServer><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>0</Port></LoginServer>
  <GameServer><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>70000</Port></GameServer>
  <RPC><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>0</Port></RPC>
</Config>""",
        encoding="utf-8",
    )
    shutil.copytree(ROOT / "bin", data_dir / "bin")
    shutil.copy(ROOT / "login_server/faction_blob.bin", data_dir / "faction_blob.bin")

    assert (
        android_server.start_server(str(data_dir), str(tmp_path / "server.sqlite3")) == "Starting"
    )
    deadline = time.monotonic() + 15
    while android_server.get_status() == "Starting" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert android_server.get_status().startswith("Failed:")
    assert android_server.stop_server() == "Stopped"

    config_path.write_text(
        """<Config>
  <LoginServer><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>0</Port></LoginServer>
  <GameServer><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>0</Port></GameServer>
  <RPC><IP>127.0.0.1</IP><WANIP>127.0.0.1</WANIP><Port>0</Port></RPC>
</Config>""",
        encoding="utf-8",
    )
    for _ in range(2):
        assert (
            android_server.start_server(str(data_dir), str(tmp_path / "server.sqlite3"))
            == "Starting"
        )
        deadline = time.monotonic() + 15
        while android_server.get_status() == "Starting" and time.monotonic() < deadline:
            time.sleep(0.05)
        assert android_server.get_status() == "Running"
        assert android_server.stop_server() == "Stopped"

    logs = android_server.get_logs()
    assert "SGEmu running" in logs
    assert "Server lifecycle failed" in logs
