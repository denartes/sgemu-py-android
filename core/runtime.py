"""Shared lifecycle for starting and stopping the login and game servers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from data import database as db
from data.data_loader import load_data
from data.login_queue import LoginQueue
from game_server.server import GameServer
from login_server.server import LoginServer
from sg.config import ConfigData, read_config

log = logging.getLogger(__name__)


@dataclass
class ServerRuntime:
    config: ConfigData
    game_server: GameServer
    login_server: LoginServer
    _closed: bool = False

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            await self.login_server.close()
        finally:
            try:
                await self.game_server.close()
            finally:
                db.close_database()


async def start_runtime(
    config_path: str | Path,
    bin_dir: str | Path,
    *,
    sqlite_path: str | Path | None = None,
    loopback_only: bool = False,
) -> ServerRuntime:
    """Initialize persistence and game data, then start both TCP servers."""
    game_server = None
    login_server = None
    try:
        if sqlite_path is None:
            db.initialize_database()
        else:
            db.initialize_sqlite_database(sqlite_path)
        db.create_database()
        load_data(str(bin_dir))
        cfg = read_config(config_path)
        if loopback_only:
            cfg.ls.ip = cfg.ls.wanip = "127.0.0.1"
            cfg.gs.ip = cfg.gs.wanip = "127.0.0.1"
            cfg.rpc.ip = cfg.rpc.wanip = "127.0.0.1"
        queue = LoginQueue()
        game_server = GameServer(cfg, queue)
        login_server = LoginServer(cfg, queue)
        await game_server.start()
        await login_server.start()
        log.info(
            "SGEmu running: login %s:%s game %s:%s",
            cfg.ls.ip,
            cfg.ls.port,
            cfg.gs.ip,
            cfg.gs.port,
        )
        return ServerRuntime(cfg, game_server, login_server)
    except BaseException:
        try:
            if login_server is not None:
                await login_server.close()
        finally:
            try:
                if game_server is not None:
                    await game_server.close()
            finally:
                db.close_database()
        raise
