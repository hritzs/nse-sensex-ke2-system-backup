"""Last observed prices survive stale sources, zero ticks and restarts."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from ke2_feed_server import Feed,Master,Subscription
from standalone.feed_runtime import Runtime
from standalone.final_ltp import FinalLtpStore,contract_identity
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

class Fixture:
    def setup_fixture(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        (self.root/"shared").mkdir()
        (self.root/"shared/GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
        (self.root/"shared/BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
        self.master=Master(self.root)
    def event(self,price=100,stamp=None):
        return {"type":"market_quote","exchange":"BSE","token":456,"ltp":price,
            "received_ms":time.time()*1000 if stamp is None else stamp,"bid":99.95,"ask":100.05}

class LastPriceTests(Fixture,unittest.TestCase):
    def setUp(self):self.setup_fixture()
    def tearDown(self):self.temp.cleanup()

    def test_zero_none_and_invalid_prices_never_replace_last_valid_ltp(self):
        feed=Feed(self.master);feed.source_connected=True
        feed.ingest(self.event(100));original=feed.quote(456)
        for price in (0,None,-1,float("nan"),float("inf"),False):
            feed.ingest(self.event(price))
            self.assertEqual(feed.quote(456),original)
        self.assertEqual(original["last_ltp"],100)
        self.assertEqual(original["ltp_status"],"LIVE")

    def test_no_observation_remains_unavailable_not_zero(self):
        feed=Feed(self.master);feed.ingest(self.event(0))
        self.assertNotIn(456,feed.quotes)
        self.assertIsNone(feed.quote(456)["ltp"])
        self.assertIsNone(feed.quote(456)["last_ltp"])
        self.assertEqual(feed.quote(456)["ltp_status"],"UNAVAILABLE")

    def test_stale_price_preserves_original_receive_timestamp(self):
        feed=Feed(self.master);feed.source_connected=True
        feed.ingest(self.event(100,time.time()*1000-120000))
        quote=feed.quote(456)
        self.assertEqual(quote["ltp"],100);self.assertEqual(quote["last_ltp"],100)
        self.assertEqual(quote["received_ts"],quote["last_ltp_received_ts"])
        self.assertTrue(quote["ltp_stale"]);self.assertEqual(quote["ltp_status"],"LAST_KNOWN")
        sub=Subscription();sub.instruments={456}
        self.assertEqual(feed.heartbeat(sub)["feed_status"],"DEGRADED")

    def test_older_positive_quote_cannot_roll_price_back(self):
        feed=Feed(self.master);now=time.time()*1000
        feed.ingest(self.event(101,now));feed.ingest(self.event(99,now-1000))
        self.assertEqual(feed.quote(456)["ltp"],101)

    def test_open_interest_does_not_make_a_stale_price_fresh(self):
        feed=Feed(self.master);feed.source_connected=True
        feed.ingest(self.event(100,time.time()*1000-120000))
        feed.ingest({"type":"market_oi","exchange":"BSE","token":456,"oi":123,"received_ms":time.time()*1000})
        self.assertEqual(feed.quote(456)["ltp_status"],"LAST_KNOWN")
        self.assertEqual(feed.quotes[456]["oi"],123)

    def test_cache_rejects_recycled_contract_tokens_and_nonpositive_prices(self):
        path=self.root/"final-ltp.json"
        inst=self.master.by_id[456]
        path.write_text(json.dumps({"schema_version":1,"quotes":[
            {"instrument_id":456,"contract":[*contract_identity(inst)[:3],"2031-12-31",None,None,"FUTIDX"],
             "ltp":100,"received_ms":time.time()*1000},
            {"instrument_id":123,"contract":contract_identity(self.master.by_id[123]),"ltp":0,"received_ms":time.time()*1000}]}))
        feed=Feed(self.master)
        self.assertEqual(FinalLtpStore(path).restore(feed),0)
        self.assertFalse(feed.quotes)

    def test_corrupt_cache_never_prevents_live_startup(self):
        path=self.root/"final-ltp.json";path.write_text("not json")
        feed=Feed(self.master)
        self.assertEqual(FinalLtpStore(path).restore(feed),0)
        feed.ingest(self.event(105));self.assertEqual(feed.quote(456)["ltp"],105)

class FinalPriceTransportTests(Fixture,unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):self.setup_fixture();self.tasks=[]
    async def asyncTearDown(self):
        for task in self.tasks:task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        self.temp.cleanup()
    def runtime(self,peers=(),cache=False):
        return Runtime({"root":str(self.root),"node_id":"node-a","peers":list(peers),
            "recovery_seconds":0,**({"data_dir":str(self.root)} if cache else {})})
    def ready(self,runtime,name="local"):
        source=runtime.selector.sources[name];source.connected=source.verified=True
    async def stale(self,runtime):
        runtime.selector.sources["local"].last["BSE"]=time.monotonic()-11
        await runtime.select()

    async def test_stale_source_preserves_ltp_with_other_stream_still_live(self):
        runtime=self.runtime();self.ready(runtime)
        await runtime.event("local",self.event(101))
        await runtime.event("local",{"type":"market_index","exchange":"BSE","symbol":"SENSEX",
            "index_code":1,"ltp":80000,"received_ms":time.time()*1000})
        await self.stale(runtime)
        self.assertIsNone(runtime.selector.selected["BSE"])
        self.assertEqual(runtime.selector.selected["BSE_INDEX"],"local")
        quote=runtime.routed.quote(456)
        self.assertEqual(quote["ltp"],101);self.assertEqual(quote["last_ltp"],101)
        self.assertEqual(quote["source_name"],"local");self.assertIsNone(quote["selected_source_name"])
        self.assertEqual(quote["ltp_status"],"LAST_KNOWN")
        sub=Subscription();sub.instruments={456}
        self.assertEqual(runtime.routed.heartbeat(sub)["feed_status"],"DEGRADED")

    async def test_late_client_gets_final_ltp_after_all_derivative_sources_stale(self):
        runtime=self.runtime();self.ready(runtime)
        await runtime.event("local",self.event(101));stamp=runtime.routed.quote(456)["received_ts"]
        await self.stale(runtime)
        async with serve(runtime.public_handler,"127.0.0.1",0) as server:
            async with connect("ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]) as client:
                await client.recv()
                await client.send(json.dumps({"type":"subscribe","expiry":"2030-12-31",
                    "underlyings":[{"symbol":"SENSEX","segment":"FO_IDX","future":True}]}))
                await client.recv();snapshot=json.loads(await client.recv())
                quote=snapshot["data"][0]
                self.assertEqual(quote["ltp"],101);self.assertEqual(quote["last_ltp"],101)
                self.assertEqual(quote["received_ts"],stamp)
                self.assertEqual(quote["ltp_status"],"LAST_KNOWN")

    async def test_recovery_accepts_new_price_and_marks_it_live(self):
        runtime=self.runtime();self.ready(runtime)
        await runtime.event("local",self.event(101));await self.stale(runtime)
        await runtime.event("local",self.event(102))
        self.assertEqual(runtime.routed.quote(456)["ltp"],102)
        self.assertEqual(runtime.routed.quote(456)["ltp_status"],"LIVE")

    async def test_peer_snapshot_older_than_last_local_ltp_is_not_a_new_trade(self):
        runtime=self.runtime([{"name":"peer-b","raw_url":"ws://127.0.0.1:1/"}])
        self.ready(runtime);self.ready(runtime,"peer-b")
        now=time.time()*1000
        await runtime.event("local",self.event(101,now))
        await runtime.event("peer-b",self.event(99,now-1000))
        runtime.selector.disconnect("local");await runtime.select()
        self.assertEqual(runtime.selector.selected["BSE"],"peer-b")
        self.assertEqual(runtime.routed.quote(456)["ltp"],101)
        self.assertEqual(runtime.routed.quote(456)["ltp_status"],"LAST_KNOWN")
        await runtime.event("peer-b",self.event(102,now+1))
        self.assertEqual(runtime.routed.quote(456)["ltp"],102)
        self.assertEqual(runtime.routed.quote(456)["source_name"],"peer-b")

    async def test_checkpoint_restores_last_price_without_native_rebroadcast_or_false_freshness(self):
        runtime=self.runtime(cache=True);self.ready(runtime)
        await runtime.event("local",self.event(101))
        await runtime.checkpoint_last_prices()
        restored=self.runtime(cache=True)
        self.assertEqual(restored.routed.quote(456)["ltp"],101)
        self.assertEqual(restored.routed.quote(456)["ltp_status"],"LAST_KNOWN")
        self.assertFalse(restored.native.quotes)
        self.assertFalse(any(restored.selector.selected.values()))
        self.ready(restored);await restored.event("local",self.event(102))
        self.assertEqual(restored.routed.quote(456)["ltp_status"],"LIVE")

    async def test_checkpoint_failure_cannot_erase_in_memory_ltp(self):
        runtime=self.runtime(cache=True);self.ready(runtime)
        await runtime.event("local",self.event(101))
        with patch.object(runtime.final_ltp,"write",side_effect=PermissionError("Locked cache")):
            await runtime.checkpoint_last_prices()
        self.assertEqual(runtime.routed.quote(456)["ltp"],101)
        self.assertIsNotNone(runtime.final_ltp.error)

    async def test_routed_raw_late_snapshot_preserves_original_tick_timestamp(self):
        runtime=self.runtime();self.ready(runtime)
        event=self.event(101);await runtime.event("local",event);await self.stale(runtime)
        async with serve(lambda ws:runtime.raw_handler(ws,True),"127.0.0.1",0) as server:
            async with connect("ws://127.0.0.1:%s/"%server.sockets[0].getsockname()[1]) as client:
                identity=json.loads(await client.recv());row=json.loads(await client.recv())
                self.assertEqual(identity["mode"],"routed")
                self.assertEqual(row["ltp"],101);self.assertEqual(row["received_ms"],event["received_ms"])
