"""Hakmar Express aktüel broşürleri.

Kaynak: https://www.hakmarexpress.com.tr/kataloglar  (Next.js, Cloudflare YOK)
Sayfanın RSC verisinde (self.__next_f.push) her katalog düz bir JSON nesnesi:
  {"id":352,"header":"3 Aralık 2026","groupName":"Perşembe Aktüel Ürünler",
   "previewImage":".../content/catalog/3.webp",
   "targetUrl":".../content/catalog/<uuid>.pdf",
   "isEnabled":true,"startedAt":"...","endedAt":"..."}
Broşürler herkese açık S3'te PDF (eticaret.s3.us-east-1.amazonaws.com); sayfaları
ŞOK'taki gibi WebP'ye çeviriyoruz (önbellekli).

"""

from __future__ import annotations

import datetime as dt
import json
import re

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch, fetch_json, fetch_text, parse_tr_dates, pdf_key, pdf_pages, tr_lower

HAKMAR_BASE = "https://www.hakmarexpress.com.tr"
HAKMAR_URL = f"{HAKMAR_BASE}/kataloglar"

# groupName -> (kind, kısa ad)
HAKMAR_GROUPS = {
    "salı aktüel ürünler": ("aktuel", "Salı Aktüel"),
    "perşembe aktüel ürünler": ("aktuel", "Perşembe Aktüel"),
    "haftanın fırsatları": ("indirim", "Haftanın Fırsatları"),
}




def hakmar_items(h: str) -> list[dict]:
    """Next.js RSC parçalarını çözüp targetUrl içeren katalog nesnelerini döndürür."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', h)
    payload = "".join(json.loads(c) for c in chunks) or h.replace('\\"', '"')
    items, seen = [], set()
    for raw in re.findall(r'\{[^{}]*"targetUrl":[^{}]*\}', payload):
        try:
            it = json.loads(raw)
        except ValueError:
            continue
        if it.get("id") in seen or not str(it.get("targetUrl", "")).lower().endswith(".pdf"):
            continue
        seen.add(it.get("id"))
        items.append(it)
    return items


def scrape_hakmar(today: dt.date, ctx: dict) -> list[dict]:
    items = hakmar_items(fetch_text(HAKMAR_URL))
    out = []
    for it in items:
        if not it.get("isEnabled", True):
            continue
        ended = (it.get("endedAt") or "")[:10]
        if ended and ended < today.isoformat():
            continue
        header = clean(it.get("header"))
        group = clean(it.get("groupName"))
        kind, name = HAKMAR_GROUPS.get(tr_lower(group), ("aktuel", group or "Katalog"))
        pdf_url = it["targetUrl"]
        pages = pdf_pages("hakmar", pdf_url, ctx)
        if not pages:
            continue
        vf, vt = parse_tr_dates(header, today)
        out.append(catalog(
            "hakmar", str(it["id"]), name, header, pages,
            kind=kind,
            cover=it.get("previewImage") or None,
            valid_from=vf, valid_to=vt,
            source=pdf_url,
        ))
    if not out:
        raise RuntimeError("Hakmar: hiç katalog bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Hakmar Express"
scrape = scrape_hakmar
