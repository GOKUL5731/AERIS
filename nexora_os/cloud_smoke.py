"""Opt-in deployment check. Run only when no one is using the relay."""
import asyncio
import secrets

import httpx

from aeris_cloud import URL, serve


async def check():
    key = secrets.token_urlsafe(24)
    async with httpx.AsyncClient(base_url=URL, timeout=20) as client:
        async def send(token, text="un peru enna"):
            return await client.post("/turn", headers={"Authorization":"Bearer "+token},
                                     json={"text":text,"person":"woman"})

        page = await client.get("/")
        assert page.status_code==200 and "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert (await client.post("/api/presence/signals")).status_code==404
        if (await send(key)).status_code!=503:
            raise RuntimeError("Existing session or unexpected relay response. Stopping.")
        ready = asyncio.Event()
        service = asyncio.create_task(serve(key,ready))
        try:
            await asyncio.wait_for(ready.wait(), 20)
            assert (await send(secrets.token_urlsafe(24))).status_code==401
            response = await send(key)
            assert response.status_code==200 and "Mira" in response.json()["reply"]
            assert (await send(key,"Create a website")).status_code==403
        finally:
            service.cancel()
            await asyncio.gather(service,return_exceptions=True)
        await asyncio.sleep(1)
        assert (await send(key)).status_code==503
    print("Cloud checks passed. No pairing session left open.")


if __name__=="__main__":
    asyncio.run(check())
