"""Discover compatible native KE2 publishers on the local IPv4 LAN."""
from __future__ import annotations
import asyncio
import ipaddress
import json
import logging
import socket

LOG = logging.getLogger(__name__)
GROUP = "239.255.75.69"
PORT = 19006
PROTOCOL = "ke2-native-discovery-v1"
INTERVAL = 3
MAX_PACKET = 2048


def announcement(node_id, raw_port, hashes):
    return json.dumps({"protocol": PROTOCOL, "node_id": node_id,
        "raw_port": raw_port, "master_fingerprints": hashes},
        separators=(",", ":"), allow_nan=False).encode("utf-8")


def parse_announcement(data, address, own_id, hashes):
    """Derive the endpoint from the packet sender, never a supplied URL."""
    if len(data) > MAX_PACKET:
        return None
    try:
        value = json.loads(data)
        ip = ipaddress.IPv4Address(address[0])
        if (not (ip.is_private or ip.is_link_local or ip.is_loopback)
                or ip.is_unspecified or ip.is_multicast or ip.is_reserved):
            return None
        if not isinstance(value, dict) or value.get("protocol") != PROTOCOL:
            return None
        node = value.get("node_id")
        port = value.get("raw_port")
        if (not isinstance(node, str) or not node or len(node) > 64 or node == own_id
                or type(port) is not int or not 1024 <= port <= 65535
                or value.get("master_fingerprints") != hashes):
            return None
        return {"node_id": node, "raw_url": f"ws://{ip}:{port}/ke2-source"}
    except (ValueError, TypeError, UnicodeDecodeError):
        return None


class LanDiscovery(asyncio.DatagramProtocol):
    def __init__(self, node_id, raw_port, hashes, on_peer,
                 interface="0.0.0.0", port=PORT):
        self.node_id = node_id
        self.hashes = hashes
        self.payload = announcement(node_id, raw_port, hashes)
        self.on_peer = on_peer
        self.interface = interface
        self.port = port
        self.transport = None
        self.active = False
        self.error = None
        self.multicast_error = None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        peer = parse_announcement(data, address, self.node_id, self.hashes)
        if peer is not None:
            self.on_peer(peer)

    def error_received(self, exc):
        self.error = str(exc)
        LOG.warning("LAN discovery datagram error: %s", exc)

    def status(self):
        return {"enabled": True, "active": self.active, "udp_port": self.port,
            "multicast_group": GROUP, "error": self.error,
            "multicast_error": self.multicast_error}

    async def run(self):
        while True:
            sock = None
            transport = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind(("", self.port))
                self.multicast_error = None
                try:
                    membership = socket.inet_aton(GROUP) + socket.inet_aton(self.interface)
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                    if self.interface != "0.0.0.0":
                        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                            socket.inet_aton(self.interface))
                except OSError as exc:
                    self.multicast_error = str(exc)
                    LOG.warning("LAN multicast discovery unavailable; using broadcast: %s", exc)
                sock.setblocking(False)
                loop = asyncio.get_running_loop()
                transport, _ = await loop.create_datagram_endpoint(lambda: self, sock=sock)
                sock = None
                self.active = True
                self.error = None
                while True:
                    for destination in ((GROUP, self.port), ("255.255.255.255", self.port)):
                        transport.sendto(self.payload, destination)
                    await asyncio.sleep(INTERVAL)
            except asyncio.CancelledError:
                raise
            except OSError as exc:
                self.error = str(exc)
                LOG.warning("LAN discovery unavailable; retrying: %s", exc)
            finally:
                self.active = False
                if transport is not None:
                    transport.close()
                if sock is not None:
                    sock.close()
                self.transport = None
            await asyncio.sleep(5)
