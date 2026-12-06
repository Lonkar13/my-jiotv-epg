#!/usr/bin/env python3
"""Merge mitthu786/tvepg (primary) and GaneshT2305/india-epg (gap/future-day fallback)
into a single epg.xml.gz keyed by JioTV numeric channel IDs without overlapping shows.
"""
import gzip
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

MITTHU_URL = "https://raw.githubusercontent.com/mitthu786/tvepg/main/epg.xml.gz"
GANESH_URL = "https://GaneshT2305.github.io/india-epg/epg.xml.gz"
OUTPUT_FILE = "epg.xml.gz"


def fetch_xml(url: str) -> ET.Element | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
        if url.endswith(".gz") or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return ET.fromstring(raw)
    except Exception as exc:
        print(f"[WARN] Failed to fetch {url}: {exc}")
        return None


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def parse_start_date(start_attr: str) -> str:
    return (start_attr or "")[:8]


def merge(mitthu_root: ET.Element | None, ganesh_root: ET.Element | None) -> ET.Element:
    tv = ET.Element("tv")
    tv.set("generator-info-name", "jiotv-epg-merger")

    channels: dict[str, ET.Element] = {}
    name_to_id: dict[str, str] = {}
    mitthu_covered: set[tuple[str, str]] = set()
    seen_programmes: set[tuple[str, str]] = set()
    programmes: list[ET.Element] = []

    cutoff = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%d")

    # 1. Load primary (mitthu786) channels and programmes
    if mitthu_root is not None:
        for ch in mitthu_root.findall("channel"):
            cid = ch.get("id", "").strip()
            if not cid:
                continue
            channels[cid] = ch
            for dn in ch.findall("display-name"):
                key = norm_name(dn.text or "")
                if not key:
                    continue
                # Prefer numeric JioTV channel IDs over OTT IDs (e.g. sun195491)
                if key not in name_to_id or (cid.isdigit() and not name_to_id[key].isdigit()):
                    name_to_id[key] = cid

        for prog in mitthu_root.findall("programme"):
            cid = prog.get("channel", "").strip()
            start = prog.get("start", "").strip()
            day = parse_start_date(start)
            if not cid or not start or day < cutoff:
                continue
            mitthu_covered.add((cid, day))
            k = (cid, start)
            if k not in seen_programmes:
                seen_programmes.add(k)
                programmes.append(prog)

    # 2. Only use GaneshT2305 for (channel, day) pairs NOT already covered by mitthu786
    if ganesh_root is not None:
        ganesh_to_target: dict[str, str] = {}
        for ch in ganesh_root.findall("channel"):
            gid = ch.get("id", "").strip()
            if not gid:
                continue
            target_id = None
            for dn in ch.findall("display-name"):
                key = norm_name(dn.text or "")
                if key in name_to_id:
                    target_id = name_to_id[key]
                    break
            if target_id is None:
                target_id = gid
                if gid not in channels:
                    channels[gid] = ch
            ganesh_to_target[gid] = target_id

        for prog in ganesh_root.findall("programme"):
            gid = prog.get("channel", "").strip()
            start = prog.get("start", "").strip()
            day = parse_start_date(start)
            if not gid or not start or day < cutoff:
                continue
            target_id = ganesh_to_target.get(gid, gid)
            if (target_id, day) in mitthu_covered:
                continue
            k = (target_id, start)
            if k not in seen_programmes:
                seen_programmes.add(k)
                prog.set("channel", target_id)
                programmes.append(prog)

    for ch in channels.values():
        tv.append(ch)
    for prog in programmes:
        tv.append(prog)

    print(f"[OK] Channels: {len(channels)}, Programmes: {len(programmes)}")
    return tv


def main() -> None:
    mitthu_root = fetch_xml(MITTHU_URL)
    ganesh_root = fetch_xml(GANESH_URL)
    if mitthu_root is None and ganesh_root is None:
        raise SystemExit("Both EPG sources failed; keeping previous epg.xml.gz")

    merged = merge(mitthu_root, ganesh_root)
    xml_bytes = ET.tostring(merged, encoding="utf-8", xml_declaration=True)
    with gzip.open(OUTPUT_FILE, "wb", compresslevel=9) as f:
        f.write(xml_bytes)
    print(f"[OK] Wrote {OUTPUT_FILE} ({len(xml_bytes)} bytes uncompressed)")


if __name__ == "__main__":
    main()
