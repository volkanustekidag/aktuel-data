"""Market aktüel broşürlerini çekip tek bir catalogs.json üretir.

Kullanım:
    python scraper/scrape.py --out public [--previous URL_veya_dosya]

Çıktı:
    public/catalogs.json      -> uygulamanın okuduğu tek dosya
    public/img/sok/...        -> ŞOK PDF'lerinden üretilen sayfa resimleri
    public/new.json           -> bir önceki çalışmaya göre yeni gelen kataloglar

Bir market hata verirse o marketin bir önceki çalıştırmadaki katalogları
korunur (uygulama asla boş kalmaz) ve program 1 koduyla çıkar; böylece
GitHub Actions başarısız olarak işaretlenir ve e-posta ile haber verir.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import sys
import traceback
import urllib.error
import urllib.request

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
TIMEOUT = 60

MARKETS = {
    "bim": "BİM",
    "a101": "A101",
    "sok": "ŞOK",
}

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

    found = []  # (gün, ay|None)
    for m in re.finditer(r"(\d{1,2})\s*(" + "|".join(AYLAR) + r")?", t):
        day = int(m.group(1))
        if not 1 <= day <= 31 or (explicit_year and m.group(1) in str(explicit_year)):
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
# BİM  —  https://www.bim.com.tr/Categories/680/afisler.aspx
# Sayfa düz HTML; afişler "grupN afis='KEY'" bloklarında, tarih başlığıyla.
# --------------------------------------------------------------------------- #

BIM_URL = "https://www.bim.com.tr/Categories/680/afisler.aspx"
BIM_KINDS = {"1": ("aktuel", "Aktüel"), "2": ("indirim", "İndirim"), "3": ("eve-teslim", "Eve Teslim")}


def scrape_bim(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(BIM_URL)
    blocks = re.split(r"(?=<div[^>]*class=\"grup\d\s+afis=)", h)
    out = []
    for b in blocks[1:]:
        m = re.match(r"<div[^>]*class=\"grup(\d)\s+afis='(\d+)'", b)
        if not m:
            continue
        group, key = m.groups()
        title_m = re.search(r'class="subTabArea[^"]*">\s*<span class="text">([^<]+)', b)
        title = clean(title_m.group(1)) if title_m else ""
        urls = []
        found = re.findall(r'class="download"\s+href="([^"]+/uploads/afisler/[^"]+)"', b)
        found += re.findall(r'data-bigimg="([^"]+/uploads/afisler/[^"]+)"', b)
        for u in found:
            if u not in urls:
                urls.append(u)
        if not urls:
            continue
        kind, name = BIM_KINDS.get(group, ("aktuel", "Aktüel"))
        vf, vt = parse_tr_dates(title, today)
        out.append(catalog(
            "bim", key, name, title,
            [{"url": u} for u in urls],
            cover=re.sub(r"/afisler/", "/afisler/k_", urls[0], count=1),
            kind=kind,
            valid_from=vf, valid_to=vt,
            source=f"{BIM_URL}?top=1&Bim_AfisKey={key}",
        ))
    if not out:
        raise RuntimeError("BİM: hiç afiş bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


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


# --------------------------------------------------------------------------- #
# ŞOK  —  https://kurumsal.sokmarket.com.tr/tr/firsatlar
# Broşürler PDF (~35 MB). Telefona uygun olsun diye sayfaları WebP'ye
# çeviriyoruz; aynı PDF daha önce çevrildiyse tekrar çevirmiyoruz.
# --------------------------------------------------------------------------- #

SOK_BASE = "https://kurumsal.sokmarket.com.tr"
SOK_URL = f"{SOK_BASE}/tr/firsatlar"
SOK_WIDTH = 1400
SOK_HD_WIDTH = 2200


def render_pdf(pdf_bytes: bytes, out_dir: str) -> list[str]:
    import fitz  # PyMuPDF
    from PIL import Image

    os.makedirs(out_dir, exist_ok=True)
    names = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for i, page in enumerate(doc, 1):
            zoom = SOK_HD_WIDTH / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            hd = f"{i:02d}-hd.webp"
            sd = f"{i:02d}.webp"
            img.save(os.path.join(out_dir, hd), "WEBP", quality=78, method=4)
            small = img.resize((SOK_WIDTH, round(img.height * SOK_WIDTH / img.width)), Image.LANCZOS)
            small.save(os.path.join(out_dir, sd), "WEBP", quality=78, method=4)
            names.append((sd, hd))
    return names


def scrape_sok(today: dt.date, ctx: dict) -> list[dict]:
    h = fetch_text(SOK_URL)
    out = []
    cards = re.findall(
        r'<a href="(/uploads/pdf/[^"]+\.pdf)"[^>]*class="bc-aktual-card[^"]*">(.*?)</a>',
        h, re.S,
    )
    for pdf_path, body in cards:
        title_m = re.search(r'aktual-card-title[^>]*>(.*?)</h3>', body, re.S)
        date_m = re.search(r'aktual-card-date[^>]*>(.*?)</div>', body, re.S)
        cover_m = re.search(r'<img src="([^"]+)"', body)
        title = clean(re.sub(r"<[^>]+>", " ", title_m.group(1))) if title_m else "Fırsatlar"
        date_txt = clean(date_m.group(1)) if date_m else ""
        pdf_url = SOK_BASE + pdf_path
        key = hashlib.sha1(pdf_path.encode()).hexdigest()[:12]

        rel_dir = f"img/sok/{key}"
        abs_dir = os.path.join(ctx["out"], rel_dir)
        cache_dir = os.path.join(ctx["cache"], "sok", key)
        names = None
        if os.path.isdir(cache_dir) and os.listdir(cache_dir):
            names = sorted(
                (n, n.replace(".webp", "-hd.webp"))
                for n in os.listdir(cache_dir) if not n.endswith("-hd.webp")
            )
        else:
            tmp_dir = cache_dir + ".tmp"
            shutil.rmtree(tmp_dir, ignore_errors=True)
            names = render_pdf(fetch(pdf_url, "application/pdf"), tmp_dir)
            os.replace(tmp_dir, cache_dir)  # yarım kalan çeviri önbelleğe girmesin

        os.makedirs(abs_dir, exist_ok=True)
        for sd, hd in names:
            for n in (sd, hd):
                src, dst = os.path.join(cache_dir, n), os.path.join(abs_dir, n)
                if not os.path.exists(dst):
                    with open(src, "rb") as fi, open(dst, "wb") as fo:
                        fo.write(fi.read())

        base = ctx["base_url"].rstrip("/") + "/" if ctx["base_url"] else ""
        vf, vt = parse_tr_dates(date_txt, today)
        out.append(catalog(
            "sok", key, title, date_txt,
            [{"url": f"{base}{rel_dir}/{sd}", "hd": f"{base}{rel_dir}/{hd}"} for sd, hd in names],
            cover=SOK_BASE + cover_m.group(1) if cover_m else None,
            valid_from=vf, valid_to=vt,
            source=pdf_url,
        ))
    if not out:
        raise RuntimeError("ŞOK: hiç broşür bulunamadı (sayfa yapısı değişmiş olabilir)")
    return out


SCRAPERS = {"bim": scrape_bim, "a101": scrape_a101, "sok": scrape_sok}


# --------------------------------------------------------------------------- #
# Ana akış
# --------------------------------------------------------------------------- #

def ensure_own_assets(catalogs: list[dict], ctx: dict) -> None:
    """Bizim sunduğumuz resimlerin (ŞOK) yeni yayında da bulunmasını sağlar.
    Bir market hata verip eski katalogları korunduğunda, o kataloğun resimleri
    önbellekten ya da şu an yayında olan siteden alınır."""
    base = ctx["base_url"].rstrip("/") + "/"
    if base == "/":
        return
    used_keys = set()
    for c in catalogs:
        for p in c["pages"]:
            for url in (p.get("url"), p.get("hd")):
                if not url or not url.startswith(base):
                    continue
                rel = url[len(base):]                      # img/sok/<key>/<n>
                dst = os.path.join(ctx["out"], rel)
                parts = rel.split("/")
                if len(parts) == 4 and parts[:2] == ["img", "sok"]:
                    used_keys.add(parts[2])
                if os.path.exists(dst):
                    continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                cached = os.path.join(ctx["cache"], "sok", *parts[2:]) if len(parts) == 4 else ""
                if cached and os.path.exists(cached):
                    shutil.copyfile(cached, dst)
                else:
                    with open(dst, "wb") as f:
                        f.write(fetch(url))
    # Artık kullanılmayan ŞOK çevirilerini önbellekten sil
    sok_cache = os.path.join(ctx["cache"], "sok")
    if os.path.isdir(sok_cache):
        for k in os.listdir(sok_cache):
            if k not in used_keys:
                shutil.rmtree(os.path.join(sok_cache, k), ignore_errors=True)


def set_output(name: str, value: str) -> None:
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"{name}={value}\n")

def load_previous(sources: list[str] | None) -> dict:
    """Sırayla dener: önce yayındaki site, olmazsa repodaki başlangıç dosyası."""
    for src in sources or []:
        try:
            if re.match(r"https?://", src):
                data = fetch_json(src)
            else:
                with open(src, encoding="utf-8") as f:
                    data = json.load(f)
            if data.get("catalogs"):
                print(f"[bilgi] önceki veri: {src}")
                return data
        except Exception as e:  # ilk çalıştırmada site yoktur
            print(f"[uyarı] önceki catalogs.json okunamadı ({src}): {e}", file=sys.stderr)
    return {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="public")
    ap.add_argument("--cache", default=".cache")
    ap.add_argument("--previous", nargs="*",
                    help="önceki catalogs.json kaynakları (URL ya da dosya), sırayla denenir")
    ap.add_argument("--base-url", default=os.environ.get("PUBLIC_BASE_URL", ""),
                    help="ŞOK resimlerinin yayınlanacağı adres, ör. https://kullanici.github.io/aktuel-data")
    ap.add_argument("--only", nargs="*", choices=list(SCRAPERS))
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()  # Türkiye saati
    prev = load_previous(args.previous)
    ctx = {"out": args.out, "cache": args.cache, "base_url": args.base_url,
           "prev": prev.get("catalogs", []), "warnings": []}
    prev_by_market: dict[str, list] = {}
    for c in prev.get("catalogs", []):
        prev_by_market.setdefault(c["market"], []).append(c)

    catalogs, status, failed = [], {}, []
    for market in args.only or SCRAPERS:
        try:
            got = SCRAPERS[market](today, ctx)
            catalogs += got
            status[market] = {"ok": True, "count": len(got)}
            print(f"[ok] {market}: {len(got)} katalog, {sum(len(c['pages']) for c in got)} sayfa")
        except Exception as e:
            traceback.print_exc()
            failed.append(market)
            kept = prev_by_market.get(market, [])
            catalogs += kept
            status[market] = {"ok": False, "error": str(e)[:300], "keptPrevious": len(kept)}
            print(f"[HATA] {market}: {e} — önceki {len(kept)} katalog korundu", file=sys.stderr)

    catalogs.sort(key=lambda c: (c["market"], c.get("validFrom") or "", c["id"]))
    try:
        ensure_own_assets(catalogs, ctx)
    except Exception as e:
        traceback.print_exc()
        failed.append("assets")
        print(f"[HATA] resimler hazırlanamadı: {e}", file=sys.stderr)
    data = {
        "version": 1,
        "generatedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "markets": [{"id": k, "name": v} for k, v in MARKETS.items()],
        "status": status,
        "warnings": ctx["warnings"],
        "catalogs": catalogs,
    }
    with open(os.path.join(args.out, "catalogs.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    prev_ids = {c["id"] for c in prev.get("catalogs", [])}
    new = [
        {"id": c["id"], "market": c["market"], "name": c["name"],
         "dateText": c["dateText"], "cover": c["cover"]}
        for c in catalogs if c["id"] not in prev_ids
    ] if prev else []
    with open(os.path.join(args.out, "new.json"), "w", encoding="utf-8") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)

    for w in ctx["warnings"]:
        print(f"::warning::{w}")
    changed = not prev or prev.get("catalogs") != catalogs
    set_output("changed", "true" if changed else "false")
    set_output("new_count", str(len(new)))
    print(f"Toplam {len(catalogs)} katalog. Yeni: {len(new)}. Değişti: {changed}. "
          f"Hatalı: {failed or 'yok'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
