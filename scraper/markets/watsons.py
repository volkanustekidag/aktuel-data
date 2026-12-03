"""Watsons Türkiye  —  https://katalog.watsons.com.tr/

www.watsons.com.tr Akamai arkasında (tarayıcı başlıkları olmadan 403), ama
aylık katalog Publitas'ta, kendi alan adında (katalog.watsons.com.tr ->
CloudFront). Kök adres her zaman güncel kataloğa yönlenir
(ör. /aralik-katalog-2026/). Publitas her yayın için açık bir
<yayın>/spreads.json verir: sayfa resimleri 200..2400 px genişliğinde hazır.
Resimler view.publitas.com'da (S3/CloudFront), referer gerektirmez.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import re
import urllib.request

from common import AYLAR, TIMEOUT, UA, catalog, clean, fetch_json, parse_tr_dates, tr_lower

WATSONS_URL = "https://katalog.watsons.com.tr/"
PUBLITAS_IMG = "https://view.publitas.com"


def month_range(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """'Aralık Katalog 2026' -> ('2026-12-01', '2026-12-31'). Gün yazıyorsa
    parse_tr_dates'e bırakır."""
    vf, vt = parse_tr_dates(re.sub(r"20\d\d", "", text), today)
    if vf and vt:
        return vf, vt
    t = tr_lower(text)
    month = next((n for name, n in AYLAR.items() if name in t), None)
    if not month:
        return None, None
    y = re.search(r"(20\d\d)", t)
    year = int(y.group(1)) if y else min(
        (today.year - 1, today.year, today.year + 1),
        key=lambda yy: abs((dt.date(yy, month, 15) - today).days),
    )
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1).isoformat(), dt.date(year, month, last).isoformat()


def _fetch_with_url(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "tr-TR,tr;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")


def _js_str(h: str, key: str) -> str | None:
    m = re.search(r'"%s"\s*:\s*("(?:[^"\\]|\\.)*")' % re.escape(key), h)
    return json.loads(m.group(1)) if m else None


def scrape_watsons(today: dt.date, ctx: dict) -> list[dict]:
    final_url, h = _fetch_with_url(WATSONS_URL)
    slug = _js_str(h, "slug") or final_url.rstrip("/").rsplit("/", 1)[-1]
    base = f"{WATSONS_URL}{slug}/"
    title = clean(_js_str(h, "publicationOriginalTitle") or _js_str(h, "publicationTitle") or slug)
    pdf = _js_str(h, "downloadPdfUrl")
    pid_m = re.search(r"view\.publitas\.com/\d+/(\d+)/", h)
    pid = pid_m.group(1) if pid_m else slug

    spreads = fetch_json(base + "spreads.json")
    pages = []
    for spread in spreads:
        for p in spread.get("pages", []):
            imgs = p.get("images") or {}
            url = imgs.get("at1600") or imgs.get("at1200") or imgs.get("at2000")
            if not url:
                continue
            hd = imgs.get("at2400") or imgs.get("at2000") or url
            pages.append((p.get("number") or 0, {
                "url": PUBLITAS_IMG + url,
                "hd": PUBLITAS_IMG + hd,
            }))
    pages = [p for _, p in sorted(pages, key=lambda x: x[0])]
    if not pages:
        raise RuntimeError("Watsons: katalogda sayfa bulunamadı (Publitas yapısı değişmiş olabilir)")

    first = spreads[0]["pages"][0]["images"]
    cover = PUBLITAS_IMG + (first.get("at800") or first.get("at600") or first.get("at1600"))
    vf, vt = month_range(title, today)
    return [{**catalog(
        "watsons", pid, "Watsons " + re.sub(r"(?i)^watsons\s*[-–]\s*", "", title), title, pages,
        kind="katalog", cover=cover, valid_from=vf, valid_to=vt, source=base,
    ), "pdf": pdf}]


NAME = "Watsons"
scrape = scrape_watsons
CATEGORY = "kozmetik"
