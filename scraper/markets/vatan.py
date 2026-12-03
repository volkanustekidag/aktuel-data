"""Vatan Bilgisayar  —  https://www.vatanbilgisayar.com/

Vatan broşür/katalog yayınlamıyor ve ayrı bir kampanya listesi sayfası da
yok (/kampanyalar/ ana sayfayı döndürüyor, /brosur ve /katalog 404). Ana
sayfanın üstündeki kampanya slaytlarını (20 civarı afiş) tek bir
"Kampanyalar" kataloğu olarak veriyoruz (kind="kampanya").

Slayt yapısı: <div class="swiper-slide" data-img=...-thumb.jpg><a href=link>
<img data-src=...-web.jpg (1336x380)> <img data-src=...-mob.jpg (700x380)></a>
Afişlerde başlık/alt metin ve geçerlilik tarihi yok; başlık linkten türetilir.
Site ve cdn.vatanbilgisayar.com Cloudflare arkasında; Türkiye'den düz istekle 200.
"""

from __future__ import annotations

import sys


import datetime as dt
import hashlib
import html
import re

from common import catalog, clean, fetch_text

VATAN_URL = "https://www.vatanbilgisayar.com/"


def _title_from_link(link: str) -> str:
    path = link.split("?", 1)[0].rstrip("/")
    slug = path.rsplit("/", 1)[-1].replace(".html", "")
    words = slug.replace("-", " ").strip()
    return words[:1].upper() + words[1:] if words else ""


def _strip_utm(link: str) -> str:
    base, _, query = link.partition("?")
    keep = [kv for kv in query.split("&") if kv and not kv.startswith("utm_")]
    return base + ("?" + "&".join(keep) if keep else "")


def scrape_vatan(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(VATAN_URL)
    i = h.find("homepage-banner")
    if i < 0:
        raise RuntimeError("Vatan: ana sayfa slaytı bulunamadı (sayfa yapısı değişmiş olabilir)")
    j = h.find("swiper-pagination", i)
    seg = h[i:j if j > 0 else i + 200000]
    pages, seen = [], set()
    for s in re.findall(r'<div class="swiper-slide"[^>]*>(.*?)</a>', seg, re.S):
        a = re.search(r'<a href="([^"]+)"', s)
        imgs = re.findall(r'data-src="([^"]+)"', s)
        mob = next((u for u in imgs if re.search(r"mob\d*\.\w+$", u)), None)
        web = next((u for u in imgs if re.search(r"web\d*\.\w+$", u)), None)
        url = mob or web or (imgs[0] if imgs else None)
        if not url or url in seen:
            continue
        seen.add(url)
        link = html.unescape(a.group(1)) if a else ""
        if link.startswith("/"):
            link = VATAN_URL.rstrip("/") + link
        pages.append({
            "url": url,                # 700x380 (telefona uygun)
            "wide": web,               # 1336x380
            "title": clean(_title_from_link(link)),
            "dateText": None,
            "validFrom": None,
            "validTo": None,
            "link": _strip_utm(link) if link else None,
        })
    if not pages:
        raise RuntimeError("Vatan: kampanya afişi bulunamadı (sayfa yapısı değişmiş olabilir)")

    cid = hashlib.sha1("|".join(p["url"] for p in pages).encode()).hexdigest()[:12]
    return [catalog(
        "vatan", cid, "Vatan Kampanyalar", "Güncel kampanyalar", pages,
        kind="kampanya", source=VATAN_URL,
    )]


NAME = "Vatan Bilgisayar"
scrape = scrape_vatan
CATEGORY = "elektronik"
