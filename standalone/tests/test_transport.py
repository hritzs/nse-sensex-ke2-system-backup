"""Isolated deterministic peer sockets; never joins exchange multicast."""
import asyncio
import json
import socket
from unittest.mock import patch
from ke2_feed_server import Feed
from pathlib import Path
import tempfile
import time
import unittest
from websockets.asyncio.server import serve
from websockets.asyncio.client import connect
from standalone.feed_runtime import Runtime

class PeerTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name);(root/"shared").mkdir()
        (root/"shared/GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
        (root/"shared/BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
        self.root=root;self.tasks=[]
    async def asyncTearDown(self):
        for t in self.tasks:t.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        self.tmp.cleanup()
    def runtime(self,node,peers=()):
        return Runtime({"root":str(self.root),"node_id":node,"peers":list(peers),"recovery_seconds":0})
    async def wait(self,predicate):
        async with asyncio.timeout(3):
            while not predicate():await asyncio.sleep(.01)
    def quote(self,ltp=100):
        return {"type":"market_quote","exchange":"BSE","token":456,"received_ms":time.time()*1000,
                "ltp":ltp,"bid":ltp-.05,"ask":ltp+.05,"volume":123}
    async def test_verified_peer_routes_but_never_republishes_fallback(self):
        a=self.runtime("node-a")
        a.selector.sources["local"].connected=a.selector.sources["local"].verified=True
        async with serve(a.raw_handler,"127.0.0.1",0) as server:
            url="ws://127.0.0.1:%s/ke2-source"%server.sockets[0].getsockname()[1]
            b=self.runtime("node-b",[{"name":"desk-a","raw_url":url}])
            t=asyncio.create_task(b.peer({"name":"desk-a","raw_url":url}));self.tasks.append(t)
            await self.wait(lambda:b.selector.sources["desk-a"].verified)
            await a.event("local",self.quote())
            await self.wait(lambda:b.routed.quotes.get(456,{}).get("ltp")==100)
            self.assertEqual(b.selector.selected["BSE"],"desk-a")
            self.assertNotIn(456,b.native.quotes)
            b.selector.sources["local"].connected=b.selector.sources["local"].verified=True
            await b.event("local",self.quote(101))
            self.assertEqual(b.selector.selected["BSE"],"local")
            self.assertEqual(b.native.quotes[456]["ltp"],101)
            self.assertEqual(b.routed.quotes[456]["ltp"],101)
    async def test_clean_peer_close_immediately_uses_next_backup(self):
        close_now=asyncio.Event()
        b=None
        async def peer(ws):
            await ws.send(json.dumps({"type":"source_identity","mode":"native",
                "node_id":"other","master_fingerprints":b.hashes}))
            await ws.send(json.dumps(self.quote(100)))
            await close_now.wait()
            await ws.close(code=1000,reason="Feed application stopped")
        async with serve(peer,"127.0.0.1",0) as server:
            entry={"name":"desk-a","raw_url":"ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]}
            b=self.runtime("node-b",[entry,{"name":"desk-c","raw_url":"ws://127.0.0.1:1/"}])
            self.tasks.append(asyncio.create_task(b.peer(entry)))
            await self.wait(lambda:b.selector.selected["BSE"]=="desk-a")
            backup=b.selector.sources["desk-c"];backup.connected=backup.verified=True
            await b.event("desk-c",self.quote(102))
            self.assertEqual(b.selector.selected["BSE"],"desk-a")
            close_now.set()
            await self.wait(lambda:b.selector.selected["BSE"]=="desk-c")
            self.assertFalse(b.selector.sources["desk-a"].connected)
            self.assertFalse(b.selector.sources["desk-a"].cache)
            self.assertEqual(b.routed.quotes[456]["ltp"],102)
            self.assertNotIn(456,b.native.quotes)

    async def test_connected_but_silent_peer_switches_with_client_still_subscribed(self):
        a=self.runtime("node-a");c=self.runtime("node-c")
        for source in (a,c):
            source.selector.sources["local"].connected=source.selector.sources["local"].verified=True
        async with serve(a.raw_handler,"127.0.0.1",0) as first, serve(c.raw_handler,"127.0.0.1",0) as second:
            peers=[{"name":name,"raw_url":"ws://127.0.0.1:%s/ke2-source"%server.sockets[0].getsockname()[1]}
                for name,server in (("desk-a",first),("desk-c",second))]
            b=self.runtime("node-b",peers)
            for entry in peers:self.tasks.append(asyncio.create_task(b.peer(entry)))
            await self.wait(lambda:all(b.selector.sources[p["name"]].verified for p in peers))
            await a.event("local",self.quote(100))
            await self.wait(lambda:b.selector.selected["BSE"]=="desk-a")
            async with serve(b.public_handler,"127.0.0.1",0) as public:
                async with connect("ws://127.0.0.1:%s/"%public.sockets[0].getsockname()[1]) as client:
                    hello=json.loads(await client.recv())
                    await client.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                        "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                    acknowledgement=json.loads(await client.recv())
                    snapshot=json.loads(await client.recv())
                    self.assertEqual(snapshot["data"][0]["ltp"],100)
                    # The TCP peer stays connected but its quote clock is stale.
                    b.selector.sources["desk-a"].last["BSE"]=time.monotonic()-11
                    await c.event("local",self.quote(102))
                    await self.wait(lambda:b.selector.selected["BSE"]=="desk-c")
                    self.assertTrue(b.selector.sources["desk-a"].connected)
                    async with asyncio.timeout(3):
                        while True:
                            update=json.loads(await client.recv())
                            if update.get("type")=="quote" and any(q.get("ltp")==102 for q in update["data"]):
                                break
                    self.assertEqual(update["data"][0]["source_name"],"desk-c")
                    self.assertEqual(update["data"][0]["instrument_id"],acknowledgement["instrument_ids"][0])
                    self.assertIn(hello["session_id"],b.routed.sessions)
                    b.selector.sources["local"].connected=b.selector.sources["local"].verified=True
                    await b.event("local",self.quote(103))
                    async with asyncio.timeout(3):
                        while True:
                            update=json.loads(await client.recv())
                            if update.get("type")=="quote" and any(q.get("ltp")==103 for q in update["data"]):
                                break
                    self.assertEqual(update["data"][0]["source_name"],"local")
                    self.assertIn(hello["session_id"],b.routed.sessions)

    async def test_custom_freshness_threshold_matches_client_health(self):
        from ke2_feed_server import Subscription
        runtime=Runtime({"root":str(self.root),"node_id":"node-b","peers":[],"stale_seconds":20})
        runtime.selector.sources["local"].connected=runtime.selector.sources["local"].verified=True
        event=self.quote(100);event["received_ms"]-=12000
        await runtime.event("local",event)
        sub=Subscription();sub.instruments={456}
        self.assertEqual(runtime.selector.selected["BSE"],"local")
        self.assertEqual(runtime.routed.heartbeat(sub)["feed_status"],"OK")

    async def test_metadata_mismatch_rejects_even_connected_peer(self):
        async def peer(ws):
            await ws.send(json.dumps({"type":"source_identity","mode":"native","node_id":"other",
                "master_fingerprints":{"NSE":"wrong","BSE":"wrong"}}))
            await asyncio.sleep(.2)
        async with serve(peer,"127.0.0.1",0) as server:
            entry={"name":"bad","raw_url":"ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]}
            b=self.runtime("node-b",[entry]);self.tasks.append(asyncio.create_task(b.peer(entry)))
            await self.wait(lambda:b.selector.sources["bad"].error is not None)
            self.assertFalse(b.selector.sources["bad"].verified)
            self.assertFalse(b.routed.quotes)
    async def test_routed_endpoint_cannot_be_used_as_peer(self):
        a=self.runtime("node-a")
        async with serve(lambda ws:a.raw_handler(ws,True),"127.0.0.1",0) as server:
            entry={"name":"loop","raw_url":"ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]}
            b=self.runtime("node-b",[entry]);self.tasks.append(asyncio.create_task(b.peer(entry)))
            await self.wait(lambda:b.selector.sources["loop"].error is not None)
            self.assertFalse(b.selector.sources["loop"].verified)
    async def test_ke2_snapshot_exposes_routed_quote_and_source_status(self):
        b=self.runtime("node-b")
        b.selector.sources["local"].connected=b.selector.sources["local"].verified=True
        await b.event("local",self.quote())
        async with serve(b.routed.handler,"127.0.0.1",0) as server:
            async with connect("ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]) as ws:
                self.assertEqual(json.loads(await ws.recv())["type"],"capabilities")
                await ws.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                    "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                self.assertEqual(json.loads(await ws.recv())["type"],"subscribed")
                snap=json.loads(await ws.recv())
                self.assertEqual(snap["data"][0]["ltp"],100)
                heartbeat=b.routed.heartbeat(next(iter(b.routed.sessions.values())))
                self.assertEqual(heartbeat["source_selection"]["selected"]["BSE"],"local")
    async def test_lan_compatibility_port_matches_normal_ke2_contract(self):
        # Use ephemeral test ports, never joins exchange multicast.
        sockets=[]
        try:
            for _ in range(5):
                sock=socket.socket();sock.bind(("127.0.0.1",0));sockets.append(sock)
            ports=[sock.getsockname()[1] for sock in sockets]
        finally:
            for sock in sockets:sock.close()
        runtime=Runtime({"root":str(self.root),"node_id":"windows-node",
            "publish_host":"127.0.0.1","publish_port":ports[0],"raw_port":ports[1],
            "routed_port":ports[2],"routed_raw_port":ports[3],"ports":{"compat":ports[4]},
            "status_file":str(self.root/"status.json"),"recovery_seconds":0,"auto_discover":False})
        event=self.quote(100)
        baseline=Feed(runtime.master);baseline.source_connected=True;baseline.ingest(event)
        ready=asyncio.Event()
        async def native_fixture():
            runtime.selector.sources["local"].connected=True
            runtime.selector.sources["local"].verified=True
            await runtime.event("local",event)
            ready.set()
            await asyncio.Event().wait()
        async with serve(baseline.handler,"127.0.0.1",0) as normal:
            normal_port=normal.sockets[0].getsockname()[1]
            with patch.object(runtime,"native_pump",native_fixture):
                task=asyncio.create_task(runtime.run());self.tasks.append(task)
                await asyncio.wait_for(ready.wait(),3)
                endpoints=[normal_port,ports[0],ports[4]]
                outputs=[]
                for port in endpoints:
                    async with connect("ws://127.0.0.1:%s/"%port) as ws:
                        capabilities=json.loads(await ws.recv())
                        await ws.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                            "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                        acknowledgement=json.loads(await ws.recv())
                        snapshot=json.loads(await ws.recv())
                        outputs.append((capabilities,acknowledgement,snapshot))
                for output in outputs[1:]:
                    self.assertEqual(output[0]["data"],outputs[0][0]["data"])
                    self.assertEqual(output[1]["instrument_ids"],outputs[0][1]["instrument_ids"])
                    self.assertEqual(output[2]["type"],"quote")
                    self.assertTrue(output[2]["snapshot"])
                    for key in ("instrument_id","ltp","bid","ask","volume","oi","received_ts"):
                        self.assertEqual(output[2]["data"][0][key],outputs[0][2]["data"][0][key])

if __name__=="__main__":unittest.main()
