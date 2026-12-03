"""MediaMarkt Türkiye  —  https://www.mediamarkt.com.tr/tr/campaign/kampanyalar

Teknosa'nın yerine. (teknosa.com tamamen Cloudflare WAF arkasında: Türkiye'den
bile robots.txt dahil her istek 403 "Attention Required"; Teknosa ayrıca düzenli
broşür yayınlamıyor.)

MediaMarkt broşür/katalog yayınlamıyor; kampanyalar sayfasındaki kampanya
afişlerini (teaser banner) tek bir "Kampanyalar" kataloğu olarak veriyoruz.
Veri sayfadaki window.__PRELOADED_STATE__ içindeki "GraphqlStandardTeaser"
nesnelerinden alınır (başlık, rozet/üst yazı = tarih, link, resimler).
Resimler cms-images.mmst.eu (Contentful + CloudFront), referer istemez.
Site Cloudflare arkasında ama Türkiye'den düz istekle 200 dönüyor.
"""

from __future__ import annotations

import sys


import datetime as dt
import hashlib
import json
import re

from common import catalog, clean, fetch_text, parse_tr_dates

MM_URL = "https://www.mediamarkt.com.tr/tr/campaign/kampanyalar"
# Kampanya olmayan tanıtım kutuları
MM_SKIP = ("/download-app", "/myaccount/", "/b2b")


def mm_dates(texts: list[str], today: dt.date) -> tuple[str | None, str | None, str]:
    """'Son Gün 3 Ocak' -> bitiş, '1-31 Aralık' -> aralık."""
    for t in texts:
        t = clean(t)
        if not re.search(r"\d", t) or "%" in t:
            continue
        vf, vt = parse_tr_dates(t, today)
        if "son gün" in t.lower() and vf and not vt:
            vf, vt = None, vf
        if vf or vt:
            return vf, vt, t
    return None, None, ""


def scrape_mediamarkt(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(MM_URL).replace(":undefined", ":null")
    dec = json.JSONDecoder()
    teasers, seen = [], set()
    for m in re.finditer(r'"Graphql\w*Teaser:(\w+)"\s*:', h):
        if m.group(1) in seen:
            continue
        seen.add(m.group(1))
        try:
            teasers.append(dec.raw_decode(h, m.end())[0])
        except ValueError:
            continue

    pages = []
    for t in teasers:
        link = clean(t.get("link"))
        if any(s in link for s in MM_SKIP):
            continue
        app = ((t.get("image") or {}).get("mediaContainerApp") or {})
        mobile = (app.get("mobile") or {}).get("url")
        desktop = (app.get("desktop") or {}).get("url")
        if not (mobile or desktop):
            continue
        title = clean(" ".join(x for x in (t.get("headline"), t.get("contentText")) if x))
        vf, vt, date_txt = mm_dates([t.get("overline") or ""] + list(t.get("badges") or []), today)
        if vt and vt < today.isoformat():
            continue
        pages.append({
            "url": mobile or desktop,          # 660x370 (telefona uygun)
            "wide": desktop,                   # 889x352
            "title": title,
            "dateText": date_txt or None,
            "validFrom": vf,
            "validTo": vt,
            "link": link or None,
            "_id": t.get("id"),
        })
    if not pages:
        raise RuntimeError("MediaMarkt: kampanya afişi bulunamadı (sayfa yapısı değişmiş olabilir)")

    key = hashlib.sha1("|".join(p.pop("_id") or p["url"] for p in pages).encode()).hexdigest()[:12]
    ends = sorted(p["validTo"] for p in pages if p["validTo"])
    return [catalog(
        "mediamarkt", key, "MediaMarkt Kampanyalar", "Güncel kampanyalar", pages,
        kind="kampanya", valid_from=None, valid_to=ends[-1] if ends else None, source=MM_URL,
    )]


NAME = "MediaMarkt"
scrape = scrape_mediamarkt
CATEGORY = "elektronik"
