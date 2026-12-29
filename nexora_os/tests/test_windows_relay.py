import asyncio

from aeris_relay import Relay, reconnect


def test_reconnect_and_rotation():
    async def exercise():
        observed = []
        changed = asyncio.Event()

        async def connect(key, ready):
            ready.set()
            observed.append(key)
            if len(observed) == 1:
                raise ConnectionError()
            if observed[0] != key:
                changed.set()
            await asyncio.Event().wait()

        current = Relay()
        task = asyncio.create_task(reconnect(connect, current.publish, lifetime=.2, retry=.01))
        try:
            await asyncio.wait_for(changed.wait(), 3)
            assert observed[0] == observed[1]
            assert observed[-1] != observed[0]
            assert current.state[:2] == ("Connected", observed[-1])
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    asyncio.run(exercise())


def test_shutdown_clears_pairing():
    async def exercise():
        current = Relay()
        closed = asyncio.Event()

        async def connect(key, ready):
            ready.set()
            current.stop.set()
            try:
                await asyncio.Event().wait()
            finally:
                closed.set()

        await asyncio.wait_for(current.monitor(connect), 3)
        assert closed.is_set()
        assert current.state == ("Off", "", 0)
    asyncio.run(exercise())

