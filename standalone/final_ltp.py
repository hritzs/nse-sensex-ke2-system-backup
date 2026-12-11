"""Retain observed LTPs across quiet streams and restarts without inventing prices."""
import json
import logging
import math
from pathlib import Path
import time
from ke2_feed_server import iso_ms

LOG=logging.getLogger(__name__)

def contract_identity(inst):
    return [inst.exchange,inst.token,inst.symbol,inst.expiry,inst.strike,
            inst.option_type,inst.instrument_type]

def valid_price(value):
    return not isinstance(value,bool) and isinstance(value,(int,float)) and math.isfinite(value) and value>0

class FinalLtpStore:
    def __init__(self,path):
        self.path=Path(path) if path else None
        self.error=None

    def restore(self,feed):
        if self.path is None:return 0
        try:
            data=json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("schema_version")!=1:raise ValueError("Unsupported last-LTP cache version")
            count=0;now=time.time()*1000
            for row in data.get("quotes",[]):
                if not isinstance(row,dict):continue
                inst=feed.master.by_id.get(row.get("instrument_id"))
                stamp=row.get("received_ms")
                if (not inst or row.get("contract")!=contract_identity(inst) or not valid_price(row.get("ltp"))
                        or isinstance(stamp,bool) or not isinstance(stamp,(int,float))
                        or not math.isfinite(stamp) or stamp>now+2000):continue
                feed.quotes[inst.instrument_id]={"ltp":row["ltp"],"received_ts":iso_ms(stamp),
                    "_received_ms":stamp,"_quote_rx":time.monotonic()-max(0,(now-stamp)/1000),
                    "_source_name":row.get("source_name"),"_restored":True}
                count+=1
            for event in data.get("indices",[]):
                if isinstance(event,dict):feed.ingest(event)
            self.error=None
            return count
        except FileNotFoundError:return 0
        except (OSError,ValueError,TypeError) as exc:
            self.error=str(exc)
            LOG.warning("Last-LTP cache unavailable; starting with live observations: %s",exc)
            return 0

    def write(self,payload):
        if self.path is None:return
        from standalone.status_file import StatusWriter
        self.path.parent.mkdir(parents=True,exist_ok=True)
        StatusWriter(self.path).write(payload)
        self.error=None
