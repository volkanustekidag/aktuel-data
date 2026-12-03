"""Hakmar AVM (hakmar.com.tr) — Hakmar Express'ten ayrı bölgesel zincir.
WordPress/Elementor: "4-6 Aralık" başlığı + altında tam boy JPEG bağlantıları."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import urllib.parse

from common import catalog, clean, fetch_text, parse_tr_dates

# --------------------------------------------------------------------------- #
# Hakmar AVM (hakmar.com.tr) — Hakmar Express'ten AYRI bölgesel zincir.
# WordPress/Elementor: "4-6 Aralık" başlığı + altında tam boy JPEG bağlantıları.
# --------------------------------------------------------------------------- #

HAKMARAVM_URL = "https://hakmar.com.tr/indirim/"


def scrape_hakmaravm(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(HAKMARAVM_URL)
    parts = re.split(r'<h2 class="elementor-heading-title[^"]*">', h)
    out = []
    for part in parts[1:]:
        title = clean(re.sub(r"<[^>]+>", " ", part.split("</h2>", 1)[0]))
        urls = []
        for u in re.findall(r'<a [^>]*href="(https?://[^"]+/wp-content/uploads/[^"]+\.(?:jpe?g|png|webp))"', part):
            u = urllib.parse.quote(u, safe=":/%")
            if u not in urls:
                urls.append(u)
        vf, vt = parse_tr_dates(title, today)
        if not urls or not (vf or vt):  # tarih başlığı olmayan bloklar broşür değil
            continue
        key = hashlib.sha1(urls[0].encode()).hexdigest()[:12]
        out.append(catalog(
            "hakmaravm", key, "İndirim Bülteni", title,
            [{"url": u} for u in urls],
            kind="indirim", valid_from=vf, valid_to=vt, source=HAKMARAVM_URL,
        ))
    if not out:
        raise RuntimeError("Hakmar AVM: hiç bülten bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


NAME = "Hakmar AVM"
scrape = scrape_hakmaravm
