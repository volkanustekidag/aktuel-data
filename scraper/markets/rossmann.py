"""Rossmann Türkiye  —  https://www.rossmann.com.tr/kataloglar

Rossmann her ay 3-4 katalog yayınlar (Güzellik/Makyaj, Kişisel Bakım,
Ev ve Yaşam, + dönemsel: Yılbaşı, Temizlik Festivali...). /kataloglar sayfası
(Magento/Hyvä, Cloudflare arkasında ama Türkiye'den düz istekle 200) her
katalog için bir iPaper iframe'i ve altında <p> başlık içerir:
    https://viewer.ipaper.io/rossmann-tr/2026/12-aralik/aralik-guzellik-katalogu/-/embedded/...
iPaper görüntüleyicisi (viewer.ipaper.io -> katalog.rossmann.com.tr) HTML'inde
og:description ("1 Aralık 2026 - 3 Ocak 2027 ...") ve sayfa listesi var.

Sayfa resimleri (cdn.ipaper.io/.../Pages/<n>/Zoom.jpg) ~26 saatlik imzalı
token istiyor; uygulamaya doğrudan veremeyiz. Bunun yerine iPaper'ın açık
PDF indirme adresi (<katalog>/GetPDF.ashx -> cdn.ipaper.io imzalı Download.pdf)
kullanılır ve sayfalar common.pdf_pages ile WebP'ye çevrilip önbelleklenir.
(PDF'ler büyük: 40-70 MB; her katalog yalnızca bir kez indirilir.)

/kataloglar sayfası açılamazsa (ör. Cloudflare ABD IP'sine challenge verirse)
bu ayın standart katalog adresleri tahmin edilerek denenir.
"""

from __future__ import annotations

import sys


import calendar
import datetime as dt
import html
import json
import re
import urllib.request

from common import AYLAR, TIMEOUT, UA, catalog, clean, fetch_text, pdf_key, pdf_pages, tr_lower

ROSSMANN_URL = "https://www.rossmann.com.tr/kataloglar"
IPAPER_BASE = "https://viewer.ipaper.io/rossmann-tr/"
AY_SLUG = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz",
           "agustos", "eylul", "ekim", "kasim", "aralik"]
# /kataloglar açılamazsa denenecek her ay yayınlanan kataloglar
GUESS_SLUGS = ["guzellik-katalogu", "kisisel-bakim-katalogu", "ev-ve-yasam-katalogu",
               "yilbasi-katalogu"]

_AY_RE = "|".join(AYLAR)


def rossmann_dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """'1 Aralık 2026 - 3 Ocak 2027', '30 Ekim - 30 Kasım 2026',
    '30 Ekim–22 Kasım 2026 tarihleri arasında' -> (başlangıç, bitiş)."""
    t = tr_lower(clean(text))
    m = re.search(
        r"(\d{1,2})\s*(%s)?\s*(20\d\d)?\s*[-–—]\s*(\d{1,2})\s*(%s)\s*(20\d\d)?" % (_AY_RE, _AY_RE), t)
    if not m:
        return None, None
    d1, m1, y1, d2, m2, y2 = m.groups()
    mon2 = AYLAR[m2]
    mon1 = AYLAR[m1] if m1 else mon2
    if y2:
        year2 = int(y2)
    else:
        year2 = min((today.year - 1, today.year, today.year + 1),
                    key=lambda y: abs((dt.date(y, mon2, 15) - today).days))
    try:
        end = dt.date(year2, mon2, int(d2))
        start = dt.date(int(y1) if y1 else year2, mon1, int(d1))
    except ValueError:
        return None, None
    if start > end and not y1:
        start = start.replace(year=start.year - 1)
    return start.isoformat(), end.isoformat()


def _path_month_end(path: str) -> str | None:
    """'2026/11-kasim/...' -> '2026-11-30' (tarih yazmayan kataloglar için)."""
    m = re.match(r"(20\d\d)/(\d{1,2})-", path)
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    if not 1 <= mo <= 12:
        return None
    return dt.date(y, mo, calendar.monthrange(y, mo)[1]).isoformat()


def _js_value(h: str, key: str):
    m = re.search(r'"%s"\s*:\s*' % re.escape(key), h)
    if not m:
        return None
    try:
        return json.JSONDecoder().raw_decode(h, m.end())[0]
    except ValueError:
        return None


def _open(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "tr-TR,tr;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def _list_from_page() -> list[tuple[str, str]]:
    """/kataloglar -> [(ipaper yolu '2026/12-aralik/aralik-...-katalogu', başlık)]"""
    h = fetch_text(ROSSMANN_URL)
    out, seen = [], set()
    for m in re.finditer(
            r'<iframe[^>]+src="https://viewer\.ipaper\.io/rossmann-tr/([^"]+?)/-/embedded[^"]*"', h):
        path = m.group(1).strip("/")
        if path in seen:
            continue
        seen.add(path)
        tail = h[m.end():m.end() + 1500]
        t = re.search(r"<p[^>]*>(.*?)</p>", tail, re.S)
        out.append((path, clean(re.sub(r"<[^>]+>", " ", t.group(1))) if t else ""))
    return out


def _guess_list(today: dt.date) -> list[tuple[str, str]]:
    out = []
    for d in (today, today.replace(day=1) - dt.timedelta(days=1)):
        ay = AY_SLUG[d.month - 1]
        for s in GUESS_SLUGS:
            out.append((f"{d.year}/{d.month:02d}-{ay}/{ay}-{s}", ""))
    return out


def scrape_rossmann(today: dt.date, ctx: dict) -> list[dict]:
    guessed = False
    try:
        items = _list_from_page()
    except Exception as e:  # Cloudflare vs.
        ctx["warnings"].append(f"Rossmann: /kataloglar açılamadı ({e}); adres tahmini deneniyor")
        items, guessed = _guess_list(today), True
    if not items:
        raise RuntimeError("Rossmann: /kataloglar sayfasında iPaper kataloğu bulunamadı")

    out = []
    for path, title in items:
        try:
            final_url, h = _open(IPAPER_BASE + path + "/")
        except Exception:
            if guessed:
                continue
            raise
        guid_m = re.search(r"cdn\.ipaper\.io/iPaper/Papers/([0-9a-f-]{36})/", h)
        pages = _js_value(h, "pages") or []
        if not guid_m or not pages:
            if guessed:
                continue
            raise RuntimeError(f"Rossmann: iPaper yapısı değişmiş olabilir ({path})")
        desc_m = re.search(r'<meta property="og:description" content="([^"]*)"', h)
        desc = html.unescape(desc_m.group(1)) if desc_m else ""
        vf, vt = rossmann_dates(desc, today)
        if not vt:
            vt = _path_month_end(path)
        if vt and vt < today.isoformat():
            continue  # süresi geçmiş
        name = title or clean(_js_value(h, "pageTitle") or path.rsplit("/", 1)[-1])
        if not re.search(r"(?i)rossmann", name):
            name = "Rossmann " + name
        date_txt = ""
        dm = re.search(r"\d{1,2}\s*\w*\s*(?:20\d\d)?\s*[-–—]\s*\d{1,2}\s+\w+(?:\s+20\d\d)?", desc)
        if dm:
            date_txt = clean(dm.group(0))
        guid = guid_m.group(1)
        key = pdf_key(f"{guid}:{len(pages)}")
        base = final_url if final_url.endswith("/") else final_url + "/"
        pdf_url = base + "GetPDF.ashx"
        out.append(catalog(
            "rossmann", key, name, date_txt or name,
            pdf_pages("rossmann", pdf_url, ctx, key=key),
            valid_from=vf, valid_to=vt, source=base,
        ))
    if not out:
        raise RuntimeError("Rossmann: güncel katalog bulunamadı")
    return out


NAME = "Rossmann"
scrape = scrape_rossmann
CATEGORY = "kozmetik"
