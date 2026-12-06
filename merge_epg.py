#!/usr/bin/env python3
"""Fetch Today + Tomorrow EPG directly from JioTV's official API into epg.xml.gz
with mitthu786/tvepg as a fallback if Jio's API is unreachable.
"""
import gzip
import json
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

CHANNELS_URL = "https://jiotvapi.cdn.jio.com/apis/v3.0/getMobileChannelList/get/?langId=6&devicetype=phone&os=android&usertype=JIO&version=343"
EPG_URL = "https://jiotvapi.cdn.jio.com/apis/v1.3/getepg/get?channel_id={cid}&offset={offset}"
FALLBACK_URL = "https://raw.githubusercontent.com/mitthu786/tvepg/main/epg.xml.gz"
HEADERS = {"User-Agent": "plaYtv/7.1.5 (Linux;Android 9) ExoPlayerLib/2.11.7"}
IST = timezone(timedelta(hours=5, minutes=30))
OUTPUT_FILE = "epg.xml.gz"


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
cd ~/Downloads/jiotv-epg-merger

cat << 'EOF' > merge_epg.py
#!/usr/bin/env python3
"""Fetch Today + Tomorrow EPG directly from JioTV's official API into epg.xml.gz
with mitthu786/tvepg as a fallback if Jio's API is unreachable.
"""
import gzip
import json
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

CHANNELS_URL = "https://jiotvapi.cdn.jio.com/apis/v3.0/getMobileChannelList/get/?langId=6&devicetype=phone&os=android&usertype=JIO&version=343"
EPG_URL = "https://jiotvapi.cdn.jio.com/apis/v1.3/getepg/get?channel_id={cid}&offset={offset}"
FALLBACK_URL = "https://raw.githubusercontent.com/mitthu786/tvepg/main/epg.xml.gz"
HEADERS = {"User-Agent": "plaYtv/7.1.5 (Linux;Android 9) ExoPlayerLib/2.11.7"}
IST = timezone(timedelta(hours=5, minutes=30))
OUTPUT_FILE = "epg.xml.gz"


def fetch_json(url: str, timeout: int = 15) -> dict | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def fmt_ist(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%Y%m%d%H%M%S +0530")


def parse_times(item: dict) -> tuple[str | None, str | None]:
    se = item.get("startEpoch")
    ee = item.get("endEpoch")
    if se and ee:
        return (
            fmt_ist(datetime.fromtimestamp(int(se) / 1000, tz=timezone.utc)),
            fmt_ist(datetime.fromtimestamp(int(ee) / 1000, tz=timezone.utc)),
        )
    sd = item.get("serverDate")
    dur = int(item.get("duration") or 30)
    if sd:
        dt = datetime.fromisoformat(sd)
        return fmt_ist(dt), fmt_ist(dt + timedelta(minutes=dur))
    return None, None


def fetch_channel_epg(cid: str) -> list[dict]:
    items = []
    for offset in (0, 1):  # Today and Tomorrow
        data = fetch_json(EPG_URL.format(cid=cid, offset=offset), timeout=12)
        if data and isinstance(data.get("epg"), list):
            items.extend(data["epg"])
    return items


def build_from_jio_api() -> ET.Element | None:
    ch_data = fetch_json(CHANNELS_URL, timeout=25)
    channels = (ch_data or {}).get("result") or []
    if not channels:
        return None

    tv = ET.Element("tv")
    tv.set("generator-info-name", "jiotv-direct-api")

    cids = []
    for ch in channels:
        cid = str(ch.get("channel_id") or "").strip()
        cname = str(ch.get("channel_name") or "").strip()
        if not cid:
            continue
        cids.append(cid)
        ch_el = ET.SubElement(tv, "channel", id=cid)
        dn = ET.SubElement(ch_el, "display-name")
        dn.text = cname or cid
        logo = ch.get("logoUrl")
        if logo:
            icon_url = logo if str(logo).startswith("http") else f"https://jiotv.catchup.cdn.jio.com/dare_images/images/{logo}"
            ET.SubElement(ch_el, "icon", src=icon_url)

    seen: set[tuple[str, str]] = set()
    prog_count = 0
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(fetch_channel_epg, cid): cid for cid in cids}
        for fut in as_completed(futures):
            cid = futures[fut]
            for item in fut.result() or []:
                start, stop = parse_times(item)
                title = (item.get("showname") or "").strip()
                if not start or not stop or not title:
                    continue
                k = (cid, start)
                if k in seen:
                    continue
                seen.add(k)

                attrs = {"start": start, "stop": stop, "channel": cid}
                if item.get("srno"):
                    attrs["catchup-id"] = str(item["srno"])
                p_el = ET.SubElement(tv, "programme", **attrs)
                ET.SubElement(p_el, "title").text = title
                desc = (item.get("description") or item.get("episode_desc") or "").strip()
                if desc:
                    ET.SubElement(p_el, "desc").text = desc
                cat = (item.get("showCategory") or "").strip()
                if cat:
                    ET.SubElement(p_el, "category").text = cat
                poster = item.get("episodePoster")
                if poster:
                    p_url = poster if str(poster).startswith("http") else f"https://jiotv.catchup.cdn.jio.com/dare_images/shows/{poster}"
                    ET.SubElement(p_el, "icon", src=p_url)
                prog_count += 1

    print(f"[OK] JioTV API -> Channels: {len(cids)}, Programmes: {prog_count}")
    return tv if prog_count > 100 else None


def main() -> None:
    tv = build_from_jio_api()
    if tv is None:
        print("[WARN] JioTV API failed/blocked; falling back to mitthu786...")
        req = urllib.request.Request(FALLBACK_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = gzip.decompress(resp.read())
        with gzip.open(OUTPUT_FILE, "wb", compresslevel=9) as f:
            f.write(raw)
        print(f"[OK] Wrote fallback {OUTPUT_FILE}")
        return

    xml_bytes = ET.tostring(tv, encoding="utf-8", xml_declaration=True)
    with gzip.open(OUTPUT_FILE, "wb", compresslevel=9) as f:
        f.write(xml_bytes)
    print(f"[OK] Wrote {OUTPUT_FILE} ({len(xml_bytes)} bytes uncompressed)")


if __name__ == "__main__":
    main()
