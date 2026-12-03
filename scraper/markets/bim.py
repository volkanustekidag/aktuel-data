from __future__ import annotations

import datetime as dt
import re
import urllib.error

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch_json, fetch_text, parse_tr_dates, tr_lower, AYLAR

# --------------------------------------------------------------------------- #
# BİM  —  https://www.bim.com.tr/Categories/680/afisler.aspx
# Sayfa düz HTML; afişler "grupN afis='KEY'" bloklarında, tarih başlığıyla.
# --------------------------------------------------------------------------- #

BIM_URL = "https://www.bim.com.tr/Categories/680/afisler.aspx"
BIM_KINDS = {"1": ("aktuel", "Aktüel"), "2": ("indirim", "İndirim"), "3": ("eve-teslim", "Eve Teslim")}


def scrape_bim(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(BIM_URL)
    blocks = re.split(r"(?=<div[^>]*class=\"grup\d\s+afis=)", h)
    out = []
    for b in blocks[1:]:
        m = re.match(r"<div[^>]*class=\"grup(\d)\s+afis='(\d+)'", b)
        if not m:
            continue
        group, key = m.groups()
        title_m = re.search(r'class="subTabArea[^"]*">\s*<span class="text">([^<]+)', b)
        title = clean(title_m.group(1)) if title_m else ""
        urls = []
        found = re.findall(r'class="download"\s+href="([^"]+/uploads/afisler/[^"]+)"', b)
        found += re.findall(r'data-bigimg="([^"]+/uploads/afisler/[^"]+)"', b)
        for u in found:
            if u not in urls:
                urls.append(u)
        if not urls:
            continue
        kind, name = BIM_KINDS.get(group, ("aktuel", "Aktüel"))
        vf, vt = parse_tr_dates(title, today)
        out.append(catalog(
            "bim", key, name, title,
            [{"url": u} for u in urls],
            cover=re.sub(r"/afisler/", "/afisler/k_", urls[0], count=1),
            kind=kind,
            valid_from=vf, valid_to=vt,
            source=f"{BIM_URL}?top=1&Bim_AfisKey={key}",
        ))
    if not out:
        raise RuntimeError("BİM: hiç afiş bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "BİM"
scrape = scrape_bim
