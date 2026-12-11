"""Native-only LAN publisher and private routed feed. No relay loops."""
from __future__ import annotations
import asyncio
import ctypes as C
from datetime import datetime
import json
import logging
import math
from pathlib import Path
import queue
import time
from contextlib import AsyncExitStack
import websockets
from websockets.asyncio.server import serve
from ke2_feed_server import Feed, Master
from sdk.examples.feed_client import load, CALLBACK, Stream
from standalone.failover import Selector, Source, fingerprints
from standalone.final_ltp import FinalLtpStore, contract_identity, valid_price

LOG=logging.getLogger(__name__)

class Stats(C.Structure):
    _fields_=[("struct_size",C.c_uint32),("running",C.c_uint32)]+[(n,C.c_uint64) for n in
        ("datagrams","events","socket_errors","callback_errors","last_received_ms")]

class Native:
    def __init__(self, library, root, interface):
        self.lib=load(library)
        self.handle=C.c_void_p()
        self.lib.ke2_feed_get_stats.argtypes=[C.c_void_p,C.POINTER(Stats)]
        self.lib.ke2_feed_get_stats.restype=C.c_int32
        self.events=queue.Queue(maxsize=100000)
        self.dropped=0
        @CALLBACK
        def callback(user,data,size):
            try:self.events.put_nowait(C.string_at(data,size))
            except queue.Full:self.dropped+=1
        self.callback=callback
        self.check(self.lib.ke2_feed_create(
            str(Path(root)/"shared/GreekTokens.csv").encode("utf-8"),
            str(Path(root)/"shared/BSEIndexTokens.csv").encode("utf-8"),
            callback,None,C.byref(self.handle)))
        local=interface.encode("ascii")
        self.streams=(Stream*3)(
            Stream(C.sizeof(Stream),1,b"233.1.2.5",local,34330),
            Stream(C.sizeof(Stream),2,b"233.1.2.4",local,2004),
            Stream(C.sizeof(Stream),3,b"233.1.2.3",local,2003))
    def check(self,result):
        if result:raise RuntimeError(self.lib.ke2_feed_last_error().decode("utf-8"))
    def stats(self):
        value=Stats();value.struct_size=C.sizeof(Stats)
        self.check(self.lib.ke2_feed_get_stats(self.handle,C.byref(value)))
        return {name:getattr(value,name) for name,_ in Stats._fields_}
    def start(self):self.check(self.lib.ke2_feed_start(self.handle,self.streams,3))
    def close(self):
        if self.handle.value:
            self.lib.ke2_feed_stop(self.handle)
            self.lib.ke2_feed_destroy(self.handle)
            self.handle=C.c_void_p()

class TimestampFeed(Feed):
    # Base Feed now preserves the event's original receive time.
    pass

class RoutedFeed(TimestampFeed):
    def ingest(self,event):
        super().ingest(event)
        if event.get("type")=="market_quote":
            inst=self.master.by_key.get((event.get("exchange"),event.get("token")))
            cached=self.quotes.get(inst.instrument_id,{}) if inst else {}
            if cached.get("_received_ms")==event.get("received_ms"):
                cached["_source_name"]=self.selector.selected.get(inst.exchange)
    def quote(self,instrument_id):
        value=super().quote(instrument_id)
        selected=self.selector.selected.get(self.master.by_id[instrument_id].exchange)
        source=self.quotes.get(instrument_id,{}).get("_source_name")
        value["source_name"]=source
        value["selected_source_name"]=selected
        if value["ltp_status"]=="LIVE" and (selected is None or source!=selected):
            value["ltp_status"]="LAST_KNOWN";value["ltp_stale"]=True
        return value
    def snapshot(self,sub):
        value=super().snapshot(sub)
        value["source_selection"]=self.selector.status()
        return value
    def heartbeat(self, sub):
        value=super().heartbeat(sub)
        for exchange in value["exchanges"]:
            if self.selector.selected.get(exchange) is None:value["exchanges"][exchange]="STALE"
        if any(self.quote(i)["ltp_status"]!="LIVE" for i in sub.instruments):
            value["feed_status"]="DEGRADED"
        value["source_selection"]=self.selector.status()
        return value

class Runtime:
    def __init__(self, config):
        self.config=config
        self.master=Master(config["root"])
        self.hashes=fingerprints(self.master)
        self.native=TimestampFeed(self.master,config.get("stale_seconds",10))
        self.routed=RoutedFeed(self.master,config.get("stale_seconds",10))
        peers=config.get("peers",[])
        self.selector=Selector(["local"]+[p["name"] for p in peers],
            config.get("stale_seconds",10),config.get("recovery_seconds",15))
        self.routed.selector=self.selector
        self.raw_clients={False:set(),True:set()}
        self.native_driver=None
        self.discovered={}
        self.discovery=None
        cache=config.get("final_ltp_file")
        if cache is None and config.get("data_dir"):cache=str(Path(config["data_dir"])/"final-ltp.json")
        self.final_ltp=FinalLtpStore(cache)
        self.restored_ltp_count=self.final_ltp.restore(self.routed)
        self._final_cache_needed=False
        self._last_final_attempt=float("-inf")

    async def checkpoint_last_prices(self):
        if self.final_ltp.path is None:return
        rows=[]
        for number,iid in enumerate(list(self.routed.quotes)):
            quote=self.routed.quotes.get(iid,{})
            if valid_price(quote.get("ltp")) and quote.get("_received_ms") is not None:
                inst=self.master.by_id[iid]
                rows.append({"instrument_id":iid,"contract":contract_identity(inst),
                    "ltp":quote["ltp"],"received_ms":quote["_received_ms"],
                    "source_name":quote.get("_source_name")})
            if number and number%1000==0:await asyncio.sleep(0)
        indices=[]
        for symbol,row in list(self.routed.indices.items()):
            try:stamp=datetime.fromisoformat(row["received_ts"]).timestamp()*1000
            except (KeyError,ValueError,TypeError):continue
            indices.append({"type":"market_index","exchange":"BSE","symbol":symbol,
                "index_code":row["index_code"],"ltp":row["ltp"],"received_ms":stamp})
        if not rows and not indices:return
        payload={"schema_version":1,"saved_at_ms":time.time()*1000,"quotes":rows,"indices":indices}
        try:
            await asyncio.to_thread(self.final_ltp.write,payload)
        except (OSError,ValueError) as exc:
            self.final_ltp.error=str(exc)
            LOG.warning("Unable to checkpoint last LTP; in-memory prices retained: %s",exc)
        else:self._final_cache_needed=False

    def discovered_peer(self,peer):
        node=peer["node_id"]
        existing=self.discovered.get(node)
        if existing:
            if existing["raw_url"]==peer["raw_url"]:
                existing["last_seen"]=time.monotonic()
            return
        if len(self.discovered)>=16:return
        if any(p["raw_url"].rstrip("/")==peer["raw_url"].rstrip("/")
               for p in self.config.get("peers",[])):return
        name="LAN "+peer["raw_url"].split("/")[2]
        if name in self.selector.sources:return
        entry={**peer,"name":name,"expected_node_id":node}
        self.selector.sources[name]=Source(name)
        self.discovered[node]={**entry,"last_seen":time.monotonic(),
            "task":asyncio.create_task(self.peer(entry))}
        LOG.info("Discovered native LAN publisher %s",entry["raw_url"])

    async def expire_discovered(self,now=None):
        now=time.monotonic() if now is None else now
        for node,entry in list(self.discovered.items()):
            name=entry["name"]
            if now-entry["last_seen"]<=30:continue
            if any(self.selector.healthy(name,stream,now) for stream in self.selector.selected):continue
            entry["task"].cancel()
            await asyncio.gather(entry["task"],return_exceptions=True)
            self.selector.disconnect(name,"LAN publisher disappeared")
            await self.select()
            self.selector.sources.pop(name,None)
            self.discovered.pop(node,None)

    async def discover(self):
        from standalone.discovery import LanDiscovery
        self.discovery=LanDiscovery(self.config["node_id"],self.config["raw_port"],
            self.hashes,self.discovered_peer,self.config.get("interface","0.0.0.0"),
            self.config.get("discovery_port",19006))
        task=asyncio.create_task(self.discovery.run())
        try:
            while True:
                await asyncio.sleep(3)
                if task.done():await task
                await self.expire_discovered()
        finally:
            task.cancel()
            peers=[entry["task"] for entry in self.discovered.values()]
            for peer in peers:peer.cancel()
            await asyncio.gather(task,*peers,return_exceptions=True)

    def stream(self,event):
        exchange=event.get("exchange")
        if event.get("type")=="market_index":
            if exchange!="BSE" or not isinstance(event.get("symbol"),str):return None
            if type(event.get("index_code")) is not int:return None
            stream="BSE_INDEX"
        else:
            if (exchange,event.get("token")) not in self.master.by_key:return None
            if event.get("type") not in ("market_quote","market_oi"):return None
            stream=exchange
        if event.get("type") in ("market_quote","market_index"):
            value=event.get("ltp")
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
                return None
            for k in ("bid","ask","ltq","bid_qty","ask_qty","volume"):
                v=event.get(k)
                if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0):
                    return None
        elif type(event.get("oi")) is not int or event["oi"]<0:return None
        return stream

    def publish_raw(self,event,routed=False):
        raw=json.dumps(event,allow_nan=False,separators=(",",":"))
        for ws,q in list(self.raw_clients[routed]):
            try:q.put_nowait(raw)
            except asyncio.QueueFull:
                self.raw_clients[routed].discard((ws,q))
                asyncio.create_task(ws.close(code=1013,reason="Raw consumer cannot keep up"))

    async def select(self):
        changes=self.selector.choose()
        if not changes:return
        for stream,(old,new) in changes.items():
            LOG.warning("Source change %s: %s -> %s",stream,old,new)
            # Source health changes do not erase the last observed price.
            # Cached quotes retain their source and original receive timestamp.
            if new is None:self._final_cache_needed=True
            for e in self.selector.snapshot(new,stream):self.routed.ingest(e)
        # Clear raw consumers' quote caches through their existing reconnect path.
        clients=[ws for ws,q in list(self.raw_clients[True])]
        if clients:
            try:
                await asyncio.wait_for(asyncio.gather(*(ws.close(code=1012,
                    reason="Feed source changed; reconnect for fresh snapshot") for ws in clients)),2)
            except TimeoutError:
                for ws in clients:
                    if ws.close_code is None:ws.transport.abort()
        self.routed.source_connected=any(self.selector.selected.values())
        for sub in self.routed.sessions.values():
            before=set(sub.instruments)
            self.routed.resolve(sub)
            sub.dirty.update(before|sub.instruments)

    async def event(self,name,event):
        stream=self.stream(event)
        if stream is None:return
        if not self.selector.observe(name,stream,event):return
        if name=="local":
            self.native.ingest(event)
            self.publish_raw(event)
        await self.select()
        if self.selector.selected[stream]==name:
            self.routed.ingest(event)
            self.publish_raw(event,True)

    async def raw_handler(self,ws,routed=False):
        q=asyncio.Queue(maxsize=10000)
        item=(ws,q)
        self.raw_clients[routed].add(item)
        try:
            await ws.send(json.dumps({"type":"source_identity","mode":"routed" if routed else "native",
                "node_id":self.config["node_id"],"master_fingerprints":self.hashes}))
            for stream in self.selector.selected:
                name=self.selector.selected[stream] if routed else "local"
                if routed:
                    if stream=="BSE_INDEX":
                        events=[{"type":"market_index","exchange":"BSE","symbol":symbol,
                            "index_code":row["index_code"],"ltp":row["ltp"],
                            "received_ms":datetime.fromisoformat(row["received_ts"]).timestamp()*1000}
                            for symbol,row in self.routed.indices.items()]
                    else:
                        events=[{"type":"market_quote","exchange":stream,
                            "token":self.master.by_id[iid].token,"received_ms":q["_received_ms"],
                            **{key:q.get(key) for key in ("ltp","bid","ask","ltq","bid_qty","ask_qty","volume")}}
                            for iid,q in self.routed.quotes.items()
                            if self.master.by_id[iid].exchange==stream and q.get("_received_ms") is not None]
                else:events=self.selector.snapshot(name,stream)
                for e in events:
                    await ws.send(json.dumps(e,allow_nan=False))
            while True:
                try:payload=await asyncio.wait_for(q.get(),timeout=3)
                except TimeoutError:
                    if ws.close_code is not None:return
                    await ws.ping()
                    continue
                await ws.send(payload)
        except websockets.ConnectionClosed:pass
        finally:self.raw_clients[routed].discard(item)

    async def native_pump(self):
        src=self.selector.sources["local"]
        while True:
            driver=None
            try:
                driver=Native(self.config["library"],self.config["root"],self.config.get("interface","0.0.0.0"))
                self.native_driver=driver
                driver.start()
                src.connected=src.verified=True
                src.error=None
                self.native.source_connected=True
                next_stats=0
                old_errors=0
                while True:
                    batch=[]
                    for _ in range(2000):
                        try:batch.append(driver.events.get_nowait())
                        except queue.Empty:break
                    for data in batch:
                        try:await self.event("local",json.loads(data))
                        except (ValueError,TypeError):LOG.exception("Rejected native event")
                    if time.monotonic()>=next_stats:
                        next_stats=time.monotonic()+1
                        stats=driver.stats()
                        if stats["socket_errors"]-old_errors>1000:
                            raise RuntimeError("Persistent native socket/decoder errors; rejoining multicast")
                        old_errors=stats["socket_errors"]
                    await asyncio.sleep(0 if batch else .01)
            except asyncio.CancelledError:raise
            except Exception as exc:
                LOG.exception("Local decoder unavailable; retrying in five seconds; peers remain eligible")
                self.selector.disconnect("local",str(exc))
                self.native.source_connected=False
                # Retain native last prices too; this socket is not fresh.
                await self.select()
            finally:
                if driver:driver.close()
                self.native_driver=None
            await asyncio.sleep(5)

    async def peer(self,peer):
        name=peer["name"]
        while True:
            try:
                async with websockets.connect(peer["raw_url"],max_size=4*1024*1024,
                        open_timeout=5,close_timeout=2,ping_interval=10,ping_timeout=10) as ws:
                    hello=json.loads(await asyncio.wait_for(ws.recv(),5))
                    if (hello.get("type")!="source_identity" or hello.get("mode")!="native"
                            or hello.get("node_id")==self.config["node_id"]
                            or ("expected_node_id" in peer and hello.get("node_id")!=peer["expected_node_id"])
                            or hello.get("master_fingerprints")!=self.hashes):
                        raise ValueError("Peer must be a different native publisher with identical instrument metadata")
                    src=self.selector.sources[name]
                    src.connected=src.verified=True
                    src.error=None
                    async for payload in ws:
                        e=json.loads(payload)
                        if isinstance(e,dict):await self.event(name,e)
                    # A normal WebSocket close ends iteration without raising.
                    # Discard its cached prices and select a backup immediately.
                    raise ConnectionError("Peer closed the native feed connection")
            except asyncio.CancelledError:raise
            except Exception as exc:
                LOG.warning("Peer %s disconnected/rejected: %s",name,exc)
                self.selector.disconnect(name,str(exc))
                await self.select()
                await asyncio.sleep(2)

    async def monitor(self):
        from standalone.status_file import StatusWriter
        writer=StatusWriter(self.config["status_file"])
        last_warning=float("-inf")
        publication_failed=False
        while True:
            await self.select()
            status=self.selector.status()
            status["source_endpoints"]={"local":"native decoder",
                **{p["name"]:p["raw_url"] for p in self.config.get("peers",[])},
                **{e["name"]:e["raw_url"] for e in self.discovered.values()}}
            status["discovery"]=(self.discovery.status() if self.discovery else
                {"enabled":self.config.get("auto_discover",True),"active":False})
            status["discovery"]["peers"]=[{"name":e["name"],"raw_url":e["raw_url"],
                "node_id":e["node_id"]} for e in self.discovered.values()]
            status["updated_at_ms"]=time.time()*1000
            status["native_queue_dropped"]=getattr(self.native_driver,"dropped",0)
            if self.native_driver:status["native_stats"]=self.native_driver.stats()
            status["master_fingerprints"]=self.hashes
            status["last_ltp"]={"retained_contracts":sum(valid_price(q.get("ltp")) for q in self.routed.quotes.values()),
                "restored_contracts":self.restored_ltp_count,"cache_error":self.final_ltp.error}
            if self._final_cache_needed and time.monotonic()-self._last_final_attempt>=30:
                self._last_final_attempt=time.monotonic()
                await self.checkpoint_last_prices()
            try:
                # Windows readers can briefly deny replacement. Never block
                # quote routing or terminate the worker for telemetry I/O.
                await asyncio.to_thread(writer.write,status)
            except OSError as exc:
                publication_failed=True
                if time.monotonic()-last_warning>=30:
                    LOG.warning("Feed status file unavailable; quote routing continues; "
                        "retrying next update: %s",exc)
                    last_warning=time.monotonic()
            else:
                if publication_failed:
                    LOG.info("Feed status file publication recovered")
                    publication_failed=False
            await asyncio.sleep(1)

    async def public_handler(self,ws):
        if ws.request.path.split("?",1)[0]=="/ke2-source":
            await self.raw_handler(ws,True)
        elif ws.request.path.split("?",1)[0]=="/native":
            await self.native.handler(ws)
        else:
            await self.routed.handler(ws)

    async def run(self):
        c=self.config
        async with AsyncExitStack() as stack:
            listeners=[
                (self.public_handler,c.get("publish_host","0.0.0.0"),c["publish_port"]),
                (self.raw_handler,c.get("publish_host","0.0.0.0"),c["raw_port"]),
                (self.routed.handler,"127.0.0.1",c["routed_port"]),
                (lambda ws:self.raw_handler(ws,True),"127.0.0.1",c["routed_raw_port"])]
            compatibility=c.get("ports",{}).get("compat")
            if compatibility and compatibility!=c["publish_port"]:
                listeners.append((self.public_handler,c.get("publish_host","0.0.0.0"),compatibility))
            for handler,host,port in listeners:
                await stack.enter_async_context(serve(handler,host,port,max_size=256*1024,max_queue=16))
            try:
                async with asyncio.TaskGroup() as tasks:
                    tasks.create_task(self.native_pump())
                    tasks.create_task(self.monitor())
                    tasks.create_task(self.native.cleanup())
                    tasks.create_task(self.routed.cleanup())
                    for peer in c.get("peers",[]):tasks.create_task(self.peer(peer))
                    if c.get("auto_discover",True):tasks.create_task(self.discover())
            finally:
                await self.checkpoint_last_prices()
