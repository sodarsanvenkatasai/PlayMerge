"""Loopback-only change notifications. All private data still goes through authenticated HTTP."""

import asyncio
import threading
from collections import defaultdict

from django.core import signing
from django.db import transaction

_port = None
_loop = None
_clients = defaultdict(set)


def endpoint(topic):
    if not _port:
        return ""
    return f"ws://127.0.0.1:{_port}/" + signing.TimestampSigner(salt="pm.live").sign(topic)


def signal(topic):
    if _loop is None:
        return

    def changed():
        from websockets.asyncio.server import broadcast

        broadcast(_clients.get(topic, ()), "refresh")

    transaction.on_commit(lambda: _loop.call_soon_threadsafe(changed), robust=True)


def launch(http_port):
    from websockets.asyncio.server import serve
    from websockets.exceptions import ConnectionClosed

    ready = threading.Event()

    async def watch(socket):
        try:
            topic = signing.TimestampSigner(salt="pm.live").unsign(
                socket.request.path[1:], max_age=3600
            )
        except signing.BadSignature:
            return
        if sum(map(len, _clients.values())) >= 128:
            return
        _clients[topic].add(socket)
        try:
            await asyncio.wait_for(socket.recv(), 3600)
        except (ConnectionClosed, asyncio.TimeoutError):
            pass
        finally:
            _clients[topic].discard(socket)
            if not _clients[topic]:
                del _clients[topic]

    async def run():
        global _port, _loop
        async with serve(
            watch,
            "127.0.0.1",
            0,
            origins=[f"http://127.0.0.1:{http_port}", f"http://localhost:{http_port}"],
            max_size=128,
            compression=None,
            open_timeout=4,
            close_timeout=2,
        ) as server:
            _loop = asyncio.get_running_loop()
            _port = server.sockets[0].getsockname()[1]
            ready.set()
            await server.serve_forever()

    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()
    ready.wait(3)
