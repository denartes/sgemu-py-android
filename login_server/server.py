"""Login TCP server (port of LoginServer/LServer.go)."""

from __future__ import annotations

import asyncio
import logging
import socket
from typing import Optional

from data.login_queue import LoginQueue
from sg.config import ConfigData

from . import handlers
from .client import LClient

log = logging.getLogger(__name__)


class LoginServer:
    def __init__(self, cfg: ConfigData, login_queue: LoginQueue) -> None:
        self.cfg = cfg
        self.login_queue = login_queue
        self._server: Optional[asyncio.AbstractServer] = None
        self._client_tasks: set[asyncio.Task[None]] = set()
        host = cfg.ls.ip
        port = cfg.ls.port
        self.login_ip_packed = socket.inet_aton(cfg.ls.wanip)
        self.login_port = port
        self._listen_host = host
        self._listen_port = port

    async def start(self) -> None:
        handlers.register_handlers()
        self._server = await asyncio.start_server(
            self._accept, self._listen_host, self._listen_port
        )
        for s in self._server.sockets or []:
            log.info("LoginServer listening on %s", s.getsockname())

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._client_tasks.add(task)
        try:
            writer.transport.set_write_buffer_limits(high=256 * 1024)
        except Exception:
            pass
        client = LClient(self, reader, writer, self.login_queue)
        try:
            await client.run()
        except Exception:
            log.exception("Login client error")
        finally:
            if task is not None:
                self._client_tasks.discard(task)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def close(self) -> None:
        server = self._server
        if server:
            server.close()
        tasks = tuple(self._client_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if server:
            await server.wait_closed()
            self._server = None
