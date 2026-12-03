"""Metro Türkiye (toptan) — broşürler.

www.metro-tr.com Akamai Bot Manager arkasında (curl'e bile 403/challenge).
Ama sitenin "Promosyonlar" sayfası katalog listesini METRO'nun ortak
katalog servisinden (components.me-catalogues.metronom.com/api/catalog-filter)
çekiyor; broşürler de Publitas'ta (brosurler.metro-tr.com = Publitas grubu
"metro-kataloglar"). Her ikisi de açık JSON:
  1) catalog-filter -> geçerlilik tarihli katalog listesi (sitedeki filtreyle aynı)
  2) api.publitas.com/v1/groups/<grup>/publications/<slug>.json -> sayfa yolları
  3) view.publitas.com/<yol>-at1600.jpg -> sayfa resmi (S3 + CloudFront)
"""

from __future__ import annotations

import datetime as dt
import sys
import urllib.parse

from common import *  # noqa: F401,F403
from common import AYLAR, catalog, clean, fetch_json

# Sitedeki katalog bileşeninin data-filter değeri (metro-tr.com/promosyonlar-ve-urunler/promosyonlar)
METRO_LIST_API = (
    "https://components.me-catalogues.metronom.com/api/catalog-filter?resolution=600"
    "&feeds=metro-kataloglar&collection_id=6470&metatags%5B%5D=channel%3Dwebsite"
)
METRO_PUB_API = "https://api.publitas.com/v1/groups/{group}/publications/{slug}.json"
METRO_IMG = "https://view.publitas.com{path}-at{size}.jpg"
# Bitiş tarihi olmayan (sürekli) kataloglardan sadece son günlerde yayınlananları al
METRO_UNDATED_MAX_AGE = 30

AY_ADLARI = {v: k.capitalize() for k, v in AYLAR.items()}


def metro_date(s: str | None) -> dt.date | None:
    try:
        return dt.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def metro_date_text(vf: dt.date | None, vt: dt.date | None) -> str:
    def f(d: dt.date, year: bool) -> str:
        return f"{d.day} {AY_ADLARI[d.month]}" + (f" {d.year}" if year else "")
    if vf and vt:
        return f"{f(vf, vf.year != vt.year)} - {f(vt, True)}"
    if vt:
        return f"{f(vt, True)} tarihine kadar"
    if vf:
        return f"{f(vf, True)} itibarıyla"
    return ""


def scrape_metro(today: dt.date, ctx: dict) -> list[dict]:
    items = fetch_json(METRO_LIST_API).get("items", [])
    out = []
    for it in items:
        vf, vt = metro_date(it.get("validFrom")), metro_date(it.get("validTo"))
        if vt and vt < today:
            continue
        if not vt:
            # Smart Chef, Endüstriyel Temizlik gibi aylardır duran ürün katalogları aktüel değil
            start = vf or metro_date(it.get("visibleFrom"))
            if not start or (today - start).days > METRO_UNDATED_MAX_AGE:
                continue
        group, slug = it.get("groupSlug") or "metro-kataloglar", it.get("slug")
        if not slug:
            continue
        pub = fetch_json(METRO_PUB_API.format(group=group, slug=urllib.parse.quote(slug)))
        paths = [p for s in pub.get("spreads", []) for p in s.get("pages", []) if p]
        sizes = pub.get("sizes", {})
        sd = "1600" if "at1600" in sizes or not sizes else "1200"
        hd = "2400" if "at2400" in sizes or not sizes else sd
        pages = [{"url": METRO_IMG.format(path=p, size=sd),
                  "hd": METRO_IMG.format(path=p, size=hd)} for p in paths]
        if not pages:
            continue
        name = clean(it.get("name")) or clean((pub.get("config") or {}).get("publicationTitle"))
        pdf = (pub.get("config") or {}).get("downloadPdfUrl")
        out.append({**catalog(
            "metro", f"{it['id']}-{vf.isoformat() if vf else 'x'}", name,
            metro_date_text(vf, vt), pages,
            kind="aktuel" if vt else "katalog",
            cover=METRO_IMG.format(path=paths[0], size="600"),
            valid_from=vf.isoformat() if vf else None,
            valid_to=vt.isoformat() if vt else None,
            source=clean(it.get("url")) or None,
        ), "pdf": f"https://view.publitas.com{pdf}" if pdf else None})
    if not out:
        raise RuntimeError("Metro: hiç güncel katalog bulunamadı (servis değişmiş olabilir)")
    out.sort(key=lambda c: (c["kind"], c["validFrom"] or ""))
    return out


NAME = "Metro"
scrape = scrape_metro
CATEGORY = "toptan"
