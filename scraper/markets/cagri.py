"""Çağrı Market — https://www.cagri.com/guncel-katalog

Site Next.js (App Router) + Cloudflare. Katalog listesi sunucuda render edilip
RSC yükünün (self.__next_f.push) içine react-query durumu olarak gömülüyor:
  {"count":N,"data":[{"name","start_time","end_time","image","file",...}]}
"file" PDF'in, "image" kapağın images.cagri.com (Cloudflare CDN) yolu.
PDF'ler common.pdf_pages ile WebP'ye çevrilir.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

from common import catalog, clean, fetch_text, parse_tr_dates, pdf_key, pdf_pages, tr_lower, AYLAR

CAGRI_URL = "https://www.cagri.com/guncel-katalog"
CAGRI_CDN = "https://images.cagri.com/"
AY_ADLARI = {v: k.capitalize() for k, v in AYLAR.items()}


def _rsc_payload(h: str) -> str:
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', h)
    return "".join(json.loads('"' + c + '"') for c in chunks)


def _tr_date(s: str | None) -> dt.date | None:
    """'2026-12-01T21:00:00.000Z' (UTC) -> Türkiye saatiyle tarih (UTC+3)."""
    try:
        t = dt.datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t + dt.timedelta(hours=3)).date()


def scrape_cagri(today: dt.date, ctx: dict) -> list[dict]:
    s = _rsc_payload(fetch_text(CAGRI_URL))
    dec = json.JSONDecoder()
    items, seen = [], set()
    for m in re.finditer(r'\{"count":\d+,"data":\[', s):
        try:
            obj, _ = dec.raw_decode(s, m.start())
        except ValueError:
            continue
        for d in obj.get("data") or []:
            if isinstance(d, dict) and d.get("file") and d.get("id") not in seen:
                seen.add(d.get("id"))
                items.append(d)

    out = []
    for d in sorted(items, key=lambda d: d.get("sequence") or 0):
        if d.get("active") is False:
            continue
        name = clean(d.get("name"))
        start, end = _tr_date(d.get("start_time")), _tr_date(d.get("end_time"))
        if end and end < today:
            continue
        # Ad "4-10 Aralık-Haftanın Ürünleri" gibi; tarihler adda daha doğru
        # (start_time yayın anı, kampanyadan bir iki gün önce olabiliyor).
        low = tr_lower(name)
        m = re.match(r"^(.*\b(?:" + "|".join(AYLAR) + r"))\s*[-–]\s*(.+)$", low)
        if m:
            date_part, title = clean(name[:m.end(1)]), clean(name[m.start(2):])
            vf, vt = parse_tr_dates(date_part, today)
        else:
            date_part, title, vf, vt = "", name, None, None
        vf = vf or (start.isoformat() if start else None)
        vt = vt or (end.isoformat() if end else None)
        if not date_part and vf and vt:
            a, b = dt.date.fromisoformat(vf), dt.date.fromisoformat(vt)
            date_part = f"{a.day} {AY_ADLARI[a.month]} - {b.day} {AY_ADLARI[b.month]}"
        pdf_url = CAGRI_CDN + d["file"].lstrip("/")
        key = pdf_key(d["file"])
        out.append(catalog(
            "cagri", key, title or "Katalog", date_part,
            pdf_pages("cagri", pdf_url, ctx, key=key),
            cover=CAGRI_CDN + d["image"].lstrip("/") if d.get("image") else None,
            valid_from=vf, valid_to=vt,
            source=pdf_url,
        ))
    if not out:
        raise RuntimeError("Çağrı: hiç katalog bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Çağrı"
scrape = scrape_cagri
CATEGORY = "market"
