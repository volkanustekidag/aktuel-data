"""Tüm market çekicilerinin ortak yardımcıları."""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import urllib.error
import urllib.request

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 60

AYLAR = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
}

# --------------------------------------------------------------------------- #
# Yardımcılar
# --------------------------------------------------------------------------- #

def fetch(url: str, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": accept,
            "Accept-Language": "tr-TR,tr;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def fetch_text(url: str) -> str:
    return fetch(url, "text/html,application/xhtml+xml").decode("utf-8", "replace")


def fetch_json(url: str):
    return json.loads(fetch(url, "application/json"))


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


def tr_lower(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def parse_tr_dates(text: str, today: dt.date) -> tuple[str | None, str | None]:
    """'02 Aralık Çarşamba', '28 Kasım - 4 Aralık', '1 - 31 Aralık',
    '28 Kasım - 1 Aralık 2026' gibi ifadelerden (başlangıç, bitiş) çıkarır."""
    t = tr_lower(text)
    year_m = re.search(r"(20\d\d)", t)
    explicit_year = int(year_m.group(1)) if year_m else None
    t = re.sub(r"\b20\d\d\b", " ", t)  # yılı çıkar: "26 Kasım 2026" -> gün 26 kaybolmasın

    found = []  # (gün, ay|None)
    for m in re.finditer(r"(\d{1,2})\s*(" + "|".join(AYLAR) + r")?", t):
        day = int(m.group(1))
        if not 1 <= day <= 31:
            continue
        found.append((day, AYLAR.get(m.group(2)) if m.group(2) else None))
    if not found:
        return None, None

    # Ayı olmayan günler bir sonraki ayı alır: "1 - 31 Aralık"
    filled = []
    next_month = None
    for day, month in reversed(found):
        month = month or next_month
        next_month = month
        filled.append((day, month))
    filled.reverse()
    if any(m is None for _, m in filled):
        return None, None

    def to_date(day: int, month: int) -> dt.date | None:
        if explicit_year:
            year = explicit_year
        else:
            # Yıl yazmıyorsa bugüne en yakın yılı seç (Aralık/Ocak geçişi)
            year = min(
                (today.year - 1, today.year, today.year + 1),
                key=lambda y: abs((dt.date(y, month, min(day, 28)) - today).days),
            )
        try:
            return dt.date(year, month, day)
        except ValueError:
            return None

    if len(filled) == 1:  # "02 Aralık Çarşamba" -> o günden itibaren
        start = to_date(*filled[0])
        return (start.isoformat() if start else None, None)

    # Yılı bitiş tarihine göre seç, başlangıç aynı yıl ya da bir önceki yıl
    end = to_date(*filled[-1])
    if not end:
        return None, None
    try:
        start = dt.date(end.year, filled[0][1], filled[0][0])
    except ValueError:
        return None, end.isoformat()
    if start > end:  # "28 Aralık - 3 Ocak"
        start = start.replace(year=start.year - 1)
    return start.isoformat(), end.isoformat()


def catalog(market, cid, name, date_text, pages, *, kind="aktuel", cover=None,
            valid_from=None, valid_to=None, source=None):
    pages = [p for p in pages if p]
    return {
        "id": f"{market}-{cid}",
        "market": market,
        "kind": kind,
        "name": name,
        "dateText": date_text,
        "validFrom": valid_from,
        "validTo": valid_to,
        "cover": cover or (pages[0]["url"] if pages else None),
        "pages": pages,
        "source": source,
    }


# --------------------------------------------------------------------------- #
# PDF broşürler: sayfaları WebP'ye çevirip kendi sitemizden sunarız.
# Aynı PDF bir kez çevrilir (önbellek), sonra sadece kopyalanır.
# --------------------------------------------------------------------------- #

PDF_WIDTH = 1400
PDF_HD_WIDTH = 2200


def render_pdf(pdf_bytes: bytes, out_dir: str, max_pages: int = 60) -> list[tuple[str, str]]:
    import fitz  # PyMuPDF
    from PIL import Image

    os.makedirs(out_dir, exist_ok=True)
    names = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc, 1):
            if i > max_pages:
                break
            zoom = PDF_HD_WIDTH / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            hd = f"{i:02d}-hd.webp"
            sd = f"{i:02d}.webp"
            img.save(os.path.join(out_dir, hd), "WEBP", quality=78, method=4)
            small = img.resize((PDF_WIDTH, round(img.height * PDF_WIDTH / img.width)), Image.LANCZOS)
            small.save(os.path.join(out_dir, sd), "WEBP", quality=78, method=4)
            names.append((sd, hd))
    return names


def pdf_key(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()[:12]


def pdf_pages(market: str, pdf_url: str, ctx: dict, *, key: str | None = None,
              pdf_bytes: bytes | None = None) -> list[dict]:
    """PDF'i (gerekirse) indirip sayfalarını img/<market>/<key>/ altına koyar,
    uygulamanın kullanacağı sayfa listesini döner."""
    key = key or pdf_key(pdf_url)
    rel_dir = f"img/{market}/{key}"
    abs_dir = os.path.join(ctx["out"], rel_dir)
    cache_dir = os.path.join(ctx["cache"], market, key)
    if os.path.isdir(cache_dir) and os.listdir(cache_dir):
        names = sorted(
            (n, n.replace(".webp", "-hd.webp"))
            for n in os.listdir(cache_dir) if not n.endswith("-hd.webp")
        )
    else:
        tmp_dir = cache_dir + ".tmp"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        names = render_pdf(pdf_bytes or fetch(pdf_url, "application/pdf"), tmp_dir)
        os.replace(tmp_dir, cache_dir)  # yarım kalan çeviri önbelleğe girmesin

    os.makedirs(abs_dir, exist_ok=True)
    for sd, hd in names:
        for n in (sd, hd):
            dst = os.path.join(abs_dir, n)
            if not os.path.exists(dst):
                shutil.copyfile(os.path.join(cache_dir, n), dst)

    base = ctx["base_url"].rstrip("/") + "/" if ctx["base_url"] else ""
    return [{"url": f"{base}{rel_dir}/{sd}", "hd": f"{base}{rel_dir}/{hd}"} for sd, hd in names]
