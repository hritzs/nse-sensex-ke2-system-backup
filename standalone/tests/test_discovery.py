"""Isolated discovery datagrams and peer handshakes; no exchange traffic."""
import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from websockets.asyncio.server import serve
from standalone.discovery import LanDiscovery, announcement, parse_announcement
from standalone.feed_runtime import Runtime

HASHES={"NSE":"nse-test","BSE":"bse-test"}

class AnnouncementTests(unittest.TestCase):
    def test_endpoint_uses_sender_address_not_advertised_url(self):
        packet=json.loads(announcement("other",19001,HASHES))
        packet["raw_url"]="ws://unrelated.example:9002/"
        peer=parse_announcement(json.dumps(packet).encode(),("192.168.10.22",1234),"own",HASHES)
        self.assertEqual(peer,{"node_id":"other","raw_url":"ws://192.168.10.22:19001/ke2-source"})

    def test_self_wrong_masters_protocol_and_invalid_packets_are_rejected(self):
        good=json.loads(announcement("other",19001,HASHES))
        invalid=[b"not json",b"[]" ,b"x"*2049]
        for change in ({"node_id":"own"},{"node_id":[]},{"node_id":""},
                {"raw_port":True},{"raw_port":0},{"raw_port":65536},
                {"protocol":"some-other-feed"},{"master_fingerprints":{"NSE":"wrong"}}):
            invalid.append(json.dumps({**good,**change}).encode())
        for packet in invalid:
            with self.subTest(packet=packet[:100]):
                self.assertIsNone(parse_announcement(packet,("192.168.10.22",1),"own",HASHES))

    def test_non_lan_and_invalid_addresses_are_rejected(self):
        packet=announcement("other",19001,HASHES)
        for host in ("8.8.8.8","0.0.0.0","239.1.2.3","::1","bad-ip"):
            with self.subTest(host=host):
                self.assertIsNone(parse_announcement(packet,(host,1),"own",HASHES))

class DiscoveryTransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name);(self.root/"shared").mkdir()
        (self.root/"shared/GreekTokens.csv").write_text("Token,Symbol,Expiry,Strike,OpType\n123,NIFTY,2030-12-31,0,FUT\n")
        (self.root/"shared/BSEIndexTokens.csv").write_text("xx.Token,Symbol,Expiry,Strike,OpType,Type\n456,SENSEX,2030-12-31,0,,FUTURE\n")
        self.tasks=[]
        self.runtime=Runtime({"root":str(self.root),"node_id":"own","peers":[],"recovery_seconds":0})

    async def asyncTearDown(self):
        tasks=self.tasks+[e["task"] for e in self.runtime.discovered.values()]
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        self.temp.cleanup()

    async def wait(self,predicate):
        async with asyncio.timeout(3):
            while not predicate():await asyncio.sleep(.01)

    async def test_udp_discovery_connects_routes_and_rejects_relay_loops(self):
        runtime=self.runtime
        source=Runtime({"root":str(self.root),"node_id":"other","peers":[]})
        source.selector.sources["local"].connected=source.selector.sources["local"].verified=True
        protocol=LanDiscovery("own",19001,runtime.hashes,runtime.discovered_peer)
        loop=asyncio.get_running_loop()
        receiver,_=await loop.create_datagram_endpoint(lambda:protocol,local_addr=("127.0.0.1",0))
        sender,_=await loop.create_datagram_endpoint(asyncio.DatagramProtocol,local_addr=("127.0.0.1",0))
        try:
            async with serve(source.raw_handler,"127.0.0.1",0) as server:
                port=server.sockets[0].getsockname()[1]
                packet=announcement("other",port,runtime.hashes)
                for _ in range(3):sender.sendto(packet,receiver.get_extra_info("sockname"))
                await self.wait(lambda:len(runtime.discovered)==1)
                entry=runtime.discovered["other"]
                await self.wait(lambda:runtime.selector.sources[entry["name"]].verified)
                await source.event("local",{"type":"market_quote","exchange":"BSE","token":456,
                    "received_ms":time.time()*1000,"ltp":101})
                await self.wait(lambda:runtime.routed.quotes.get(456,{}).get("ltp")==101)
                self.assertEqual(runtime.selector.selected["BSE"],entry["name"])
                self.assertNotIn(456,runtime.native.quotes)
                # Missing beacons do not discard a still-fresh working publisher.
                entry["last_seen"]=time.monotonic()-31
                await runtime.expire_discovered()
                self.assertEqual(len(runtime.discovered),1)
                runtime.selector.sources[entry["name"]].last["BSE"]=time.monotonic()-11
                await runtime.expire_discovered()
                self.assertFalse(runtime.discovered)
                self.assertIsNone(runtime.selector.selected["BSE"])
                self.assertEqual(runtime.routed.quote(456)["ltp"],101)
                self.assertEqual(runtime.routed.quote(456)["ltp_status"],"LAST_KNOWN")
        finally:
            sender.close();receiver.close()

    async def test_discovery_announcement_cannot_bypass_native_handshake(self):
        runtime=self.runtime
        async def wrong_identity(ws):
            await ws.send(json.dumps({"type":"source_identity","mode":"native",
                "node_id":"not-the-advertised-node","master_fingerprints":runtime.hashes}))
            await ws.wait_closed()
        async with serve(wrong_identity,"127.0.0.1",0) as server:
            runtime.discovered_peer({"node_id":"advertised","raw_url":
                "ws://127.0.0.1:%s/ke2-source"%server.sockets[0].getsockname()[1]})
            entry=runtime.discovered["advertised"]
            await self.wait(lambda:runtime.selector.sources[entry["name"]].error is not None)
            self.assertFalse(runtime.selector.sources[entry["name"]].verified)
            self.assertFalse(runtime.routed.quotes)

    async def test_discovered_sources_are_bounded_deduplicated_and_expire(self):
        runtime=self.runtime
        for number in range(32):
            runtime.discovered_peer({"node_id":"node-"+str(number),
                "raw_url":"ws://127.0.0.1:%s/ke2-source"%(22000+number)})
        self.assertEqual(len(runtime.discovered),16)
        first=runtime.discovered["node-0"]["task"]
        runtime.discovered_peer({"node_id":"node-0","raw_url":"ws://127.0.0.1:22000/ke2-source"})
        self.assertIs(runtime.discovered["node-0"]["task"],first)
        await runtime.expire_discovered(time.monotonic()+31)
        self.assertEqual(list(runtime.selector.sources),["local"])
        self.assertFalse(runtime.discovered)
