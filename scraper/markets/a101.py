from __future__ import annotations

import datetime as dt
import re
import urllib.error

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch_json, fetch_text, parse_tr_dates, tr_lower, AYLAR

# --------------------------------------------------------------------------- #
# A101  —  www.a101.com.tr Cloudflare arkasında, ama sitenin kullandığı
# rio.a101.com.tr JSON servisi açık.
# --------------------------------------------------------------------------- #

A101_API = "https://rio.a101.com.tr/dbmk89vnr/CALL/poster"
A101_Q = "__culture=tr-TR&__platform=web"


A101_NAMES = {
    "aldin-aldin-bu-hafta-brosuru": "Aldın Aldın · Bu Hafta",
    "aldin-aldin-gelecek-hafta-brosuru": "Aldın Aldın · Gelecek Hafta",
    "afisler-aldin-aldin-ekstra-bu-hafta-brosuru": "Ekstra Aldın Aldın",
    "afisler-haftanin-yildizlari": "Haftanın Yıldızları",
    "afisler-tazenin-yildizlari": "Tazenin Yıldızları",
    "afisler-10tl-ve-uzeri-alisverislerinizde": "10 TL ve Üzeri",
    "afisler-arti": "A101 Artı",
    "afisler-pati-bu-hafta-brosuru": "A101 Pati",
}


def a101_name(item: dict) -> str:
    slug = (clean(item.get("link")).rstrip("/").rsplit("/", 1) or [""])[-1]
    if slug in A101_NAMES:
        return A101_NAMES[slug]
    # seoTitle başında eski tarihler kalabiliyor: "22-25 Ekim Tazenin Yıldızları"
    name = re.sub(
        r"^[\d\s\-–]+(" + "|".join(AYLAR) + r")?\s*(tarihinden itibaren)?\s*",
        "", tr_lower(clean(item.get("seoTitle"))),
    )
    return name.title() if name else "A101 Afiş"


def a101_img(url: str, size: int) -> str:
    return re.sub(r"_\d+x\d+(\.\w+)$", rf"_{size}x{size}\1", url)


def a101_detail(pid: str) -> dict | None:
    # Bazı afişler bazı ülkelerden (ör. GitHub'ın ABD sunucuları) 403 dönebiliyor.
    # Farklı platform parametreleriyle bir kez daha dene.
    for q in (A101_Q, "__culture=tr-TR&__platform=ios", "__culture=tr-TR&__platform=android"):
        try:
            return fetch_json(f"{A101_API}/get/default/{pid}?{q}")
        except urllib.error.HTTPError as e:
            if e.code not in (403, 429, 500, 502, 503):
                raise
    return None


def a101_from_previous(pid: str, name: str, title: str, ctx: dict) -> dict | None:
    """Detayı alınamayan afiş için önceki çalıştırmadan sayfa bul:
    1) aynı afiş (aynı id, aynı tarih), 2) aynı aileden aynı tarihli afiş.
    A101 'Gelecek Hafta' broşürünü bir hafta önce yayınladığı için, ertesi hafta
    'Bu Hafta'ya geçtiğinde sayfaları zaten elimizde oluyor."""
    family = name.split(" · ")[0]
    prev = [c for c in ctx.get("prev", []) if c["market"] == "a101" and c["dateText"] == title]
    for c in prev:
        if c["id"] == f"a101-{pid}":
            return c
    for c in prev:
        if c["name"].split(" · ")[0] == family:
            return c
    return None


def scrape_a101(today: dt.date, ctx: dict) -> list[dict]:
    items = fetch_json(f"{A101_API}/list/default?{A101_Q}").get("items", [])
    out = []
    for it in items:
        if not it.get("enabled", True):
            continue
        pid = it["id"]
        title = clean(it.get("title"))
        name = a101_name(it)
        detail_api = f"{A101_API}/get/default/{pid}?{A101_Q}"
        detail = a101_detail(pid)
        if detail is None:
            old = a101_from_previous(pid, name, title, ctx)
            if old:
                out.append({**old, "id": f"a101-{pid}", "name": name,
                            "detailApi": detail_api, "stale": True})
                ctx["warnings"].append(f"A101 '{name}' alınamadı, önceki sayfalar kullanıldı")
            else:
                # Sayfasız ekle: uygulama detailApi'den telefondan kendisi çeker
                cover = (it.get("mobile") or {}).get("image") or (it.get("web") or {}).get("image")
                vf, vt = parse_tr_dates(title, today)
                out.append({**catalog("a101", pid, name, title, [],
                                      cover=a101_img(cover, 1024) if cover else None,
                                      valid_from=vf, valid_to=vt,
                                      source=clean(it.get("link")) or None),
                            "detailApi": detail_api, "stale": True})
                ctx["warnings"].append(f"A101 '{name}' ({title}) alınamadı, sayfalar uygulamada çekilecek")
            continue
        pages = []
        for p in detail.get("pages", []):
            img = p.get("image")
            if not img:
                continue
            pages.append({
                "url": a101_img(img, 1024),
                "hd": a101_img(img, 2048),
                "validFrom": (p.get("start") or "")[:10] or None,
                "validTo": (p.get("end") or "")[:10] or None,
            })
        if not pages:
            continue
        vf, vt = parse_tr_dates(title, today)
        cover = (it.get("mobile") or {}).get("image") or (it.get("web") or {}).get("image")
        out.append({**catalog(
            "a101", pid, name, title, pages,
            cover=a101_img(cover, 1024) if cover else None,
            valid_from=vf, valid_to=vt,
            source=clean(it.get("link")) or None,
        ), "detailApi": detail_api})
    if not out:
        raise RuntimeError("A101: hiç afiş bulunamadı (servis değişmiş olabilir)")
    return out


NAME = "A101"
# A101 servisi Türkiye dışına sık sık kapalı; uygulama sayfaları telefondan
# tazelediği için uzun süre sessiz kalabiliriz.
FAIL_AFTER_DAYS = 14
scrape = scrape_a101
