"""Cursor on Target (CoT): the open, publicly documented message format that
ATAK and fielded RF sensors use to share what they see.

Argus reads and writes only CoT, so it works alongside any sensor that already
reports to ATAK, and any ATAK phone shows what Argus adds.

Coordinates: the simulation works in metres east/north of a reference point;
CoT uses latitude/longitude. Small-area flat-earth conversion is plenty here.
"""
import math
import os
import socket
import struct
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ORIGIN_LAT = float(os.environ.get("SIM_ORIGIN_LAT", 41.7000))   # a training area; any point works
ORIGIN_LON = float(os.environ.get("SIM_ORIGIN_LON", -86.2400))
SA_MULTICAST = ("239.2.3.1", 6969)  # ATAK's default serverless "mesh SA" group

# Type codes (MIL-STD-2525 hierarchy as used in CoT): a = atom, f/h/u = friend/hostile/unknown,
# G = ground, A = air, M-F-Q = military unmanned aircraft.
T_FRIEND = "a-f-G-U-C"
T_HOSTILE_UAV = "a-h-A-M-F-Q"
T_UNKNOWN_UAV = "a-u-A-M-F-Q"
T_HOSTILE_GROUND = "a-h-G"
T_LINE = "u-d-f"  # a drawn line: used here for a line of bearing


def enu_to_ll(east, north):
    lat = ORIGIN_LAT + north / 111_320.0
    lon = ORIGIN_LON + east / (111_320.0 * math.cos(math.radians(ORIGIN_LAT)))
    return lat, lon


def ll_to_enu(lat, lon):
    return ((lon - ORIGIN_LON) * 111_320.0 * math.cos(math.radians(ORIGIN_LAT)),
            (lat - ORIGIN_LAT) * 111_320.0)


def _ts(t):
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-4] + "Z"


def event(uid, cot_type, east, north, t, ce=9999999.0, stale_s=10, how="m-g",
          callsign=None, remarks=None, links=(), rf=None, extra=None):
    """Build one CoT event as an XML string."""
    lat, lon = enu_to_ll(east, north)
    ev = ET.Element("event", version="2.0", uid=uid, type=cot_type, how=how,
                    time=_ts(t), start=_ts(t), stale=_ts(t + stale_s))
    ET.SubElement(ev, "point", lat=f"{lat:.7f}", lon=f"{lon:.7f}", hae="9999999.0",
                  ce=f"{ce:.1f}", le="9999999.0")
    det = ET.SubElement(ev, "detail")
    if callsign:
        ET.SubElement(det, "contact", callsign=callsign)
    for e2, n2 in links:
        la, lo = enu_to_ll(e2, n2)
        ET.SubElement(det, "link", point=f"{la:.7f},{lo:.7f}")
    if rf:  # sensor-specific RF details ride in a custom detail element, as CoT allows
        ET.SubElement(det, "__rf", {k: str(v) for k, v in rf.items()})
    if extra:
        ET.SubElement(det, "__argus", {k: str(v) for k, v in extra.items()})
    if remarks:
        ET.SubElement(det, "remarks").text = remarks
    return ET.tostring(ev, encoding="unicode")


def parse(xml):
    """CoT XML -> plain dict with positions back in metres east/north."""
    ev = ET.fromstring(xml)
    pt = ev.find("point")
    det = ev.find("detail")
    east, north = ll_to_enu(float(pt.get("lat")), float(pt.get("lon")))
    out = {"uid": ev.get("uid"), "type": ev.get("type"), "how": ev.get("how"),
           "time": datetime.strptime(ev.get("time"), "%Y-%m-%dT%H:%M:%S.%fZ")
                   .replace(tzinfo=timezone.utc).timestamp(),
           "east": east, "north": north, "ce": float(pt.get("ce")),
           "callsign": None, "links": [], "rf": {}, "argus": {}, "remarks": None}
    if det is not None:
        c = det.find("contact")
        out["callsign"] = c.get("callsign") if c is not None else None
        out["links"] = [ll_to_enu(*map(float, l.get("point").split(","))) for l in det.findall("link")]
        rf = det.find("__rf")
        out["rf"] = dict(rf.attrib) if rf is not None else {}
        ar = det.find("__argus")
        out["argus"] = dict(ar.attrib) if ar is not None else {}
        rm = det.find("remarks")
        out["remarks"] = rm.text if rm is not None else None
    return out


class Multicast:
    """Send/receive CoT on ATAK's mesh SA group, so a real ATAK phone on the same
    Wi-Fi sees what the simulation and Argus publish. Best effort: a network
    that blocks multicast just means nothing leaves this machine."""

    def __init__(self, group=SA_MULTICAST, listen=False):
        self.group = group
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        if listen:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(("", group[1]))
            mreq = struct.pack("4sl", socket.inet_aton(group[0]), socket.INADDR_ANY)
            self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)

    def send(self, xml):
        try:
            self.sock.sendto(xml.encode(), self.group)
        except OSError:
            pass

    def recv(self):
        data, _ = self.sock.recvfrom(65535)
        return data.decode(errors="replace")
