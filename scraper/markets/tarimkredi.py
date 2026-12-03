"""Tarım Kredi Kooperatif Market (Koop Market) haftalık kampanya bültenleri.

Doğru alan adı: https://www.tkkoop.com.tr  (tarimkredi.com.tr DNS'te yok;
tarimkredi.org.tr kooperatifin kurumsal sitesi, broşür yok).
Ana sayfadaki "koop_firsat_yeni" bloğunda her kampanya için:
  tarih ("1 Aralık - 7 Aralık"), /haftalik-kampanyalar/<slug> bağlantısı ve
  "BÜLTENİ İNDİR" -> /assets/images/kampanya/<ad>_<zaman>.pdf
PDF'i ŞOK'taki gibi WebP sayfalara çeviriyoruz (önbellekli).
Site F5 BIG-IP (TS* çerezleri) arkasında; Cloudflare yok.
"""

from __future__ import annotations

import datetime as dt
import re

from common import *  # noqa: F401,F403
from common import catalog, clean, fetch, fetch_json, fetch_text, parse_tr_dates, pdf_key, pdf_pages, tr_lower

TK_BASE = "https://www.tkkoop.com.tr"
TK_URL = f"{TK_BASE}/"


def scrape_tarimkredi(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(TK_URL)
    # Menüdeki adlar: <a href=".../haftalik-kampanyalar/kat-kat-firsat" title="Kat Kat Fırsat">
    names = {
        slug: clean(title)
        for slug, title in re.findall(
            r'href="[^"]*/haftalik-kampanyalar/([\w-]+)"\s+title="([^"]+)"', h)
        if not re.fullmatch(r"[a-z0-9-]+", title)
    }
    out, seen = [], set()
    for block in re.split(r'<div class="yeni_2aa">', h)[1:]:
        pdf_m = re.search(r'href="([^"]+/assets/images/kampanya/[^"]+\.pdf)"', block)
        if not pdf_m:
            continue
        pdf_url = pdf_m.group(1)
        if pdf_url.startswith("/"):
            pdf_url = TK_BASE + pdf_url
        if pdf_url in seen:
            continue
        seen.add(pdf_url)
        date_m = re.search(r'class="yeni_2a3"[^>]*>(.*?)</div>', block, re.S)
        date_txt = clean(re.sub(r"<[^>]+>", " ", date_m.group(1))) if date_m else ""
        slug_m = re.search(r'/haftalik-kampanyalar/([\w-]+)"', block)
        slug = slug_m.group(1) if slug_m else ""
        name = names.get(slug) or (slug.replace("-", " ").title() if slug else "Haftalık Kampanya")
        key = pdf_key(pdf_url)
        pages = pdf_pages("tarimkredi", pdf_url, ctx, key=key)
        if not pages:
            continue
        vf, vt = parse_tr_dates(date_txt, today)
        out.append(catalog(
            "tarimkredi", key, name, date_txt, pages,
            kind="indirim",
            valid_from=vf, valid_to=vt,
            source=pdf_url,
        ))
    if not out:
        raise RuntimeError("Tarım Kredi: hiç bülten bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Tarım Kredi"
scrape = scrape_tarimkredi
