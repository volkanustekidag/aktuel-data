"""Market aktüel broşürlerini çekip tek bir catalogs.json üretir.

Kullanım:
    python scraper/scrape.py --out public [--previous URL_veya_dosya]

Çıktı:
    public/catalogs.json      -> uygulamanın okuduğu tek dosya
    public/img/<market>/...   -> PDF'lerinden üretilen sayfa resimleri
    public/new.json           -> bir önceki çalışmaya göre yeni gelen kataloglar

Bir market hata verirse o marketin bir önceki çalıştırmadaki katalogları
korunur (uygulama asla boş kalmaz) ve program 1 koduyla çıkar; böylece
GitHub Actions başarısız olarak işaretlenir ve e-posta ile haber verir.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import os
import re
import shutil
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import fetch, fetch_json  # noqa: E402

# Sıra uygulamadaki sekme sırasıdır. Yeni market: markets/<id>.py ekle
# (NAME ve scrape(today, ctx) tanımlasın) ve buraya id'sini yaz.
# Bir market bu kadar gündür hiç çekilemiyorsa iş kırmızıya döner (e-posta gelir).
FAIL_AFTER_DAYS = 3

MARKET_IDS = [
    # süpermarket
    "bim", "a101", "sok", "migros", "hakmar", "hakmaravm", "tarimkredi", "onur",
    "happycenter", "cagri",
    # toptan
    "metro", "bizim",
    # kozmetik
    "gratis", "watsons", "rossmann", "flormar",
    # ev & yapı
    "bauhaus", "tekzen", "karaca",
    # elektronik
    "mediamarkt",
]


def load_markets() -> dict:
    mods = {}
    for mid in MARKET_IDS:
        mods[mid] = importlib.import_module(f"markets.{mid}")
    return mods


# --------------------------------------------------------------------------- #
# Ana akış
# --------------------------------------------------------------------------- #

def ensure_own_assets(catalogs: list[dict], ctx: dict) -> None:
    """Bizim sunduğumuz resimlerin (PDF marketleri) yeni yayında da bulunmasını sağlar.
    Bir market hata verip eski katalogları korunduğunda, o kataloğun resimleri
    önbellekten ya da şu an yayında olan siteden alınır."""
    base = ctx["base_url"].rstrip("/") + "/"
    if base == "/":
        return
    used = set()  # (market, key)
    for c in catalogs:
        for p in c["pages"]:
            for url in (p.get("url"), p.get("hd")):
                if not url or not url.startswith(base):
                    continue
                rel = url[len(base):]                      # img/<market>/<key>/<n>
                dst = os.path.join(ctx["out"], rel)
                parts = rel.split("/")
                if len(parts) == 4 and parts[0] == "img":
                    used.add((parts[1], parts[2]))
                if os.path.exists(dst):
                    continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                cached = os.path.join(ctx["cache"], *parts[1:]) if len(parts) == 4 else ""
                if cached and os.path.exists(cached):
                    shutil.copyfile(cached, dst)
                else:
                    with open(dst, "wb") as f:
                        f.write(fetch(url))
    # Artık kullanılmayan PDF çevirilerini önbellekten sil
    if os.path.isdir(ctx["cache"]):
        for m in os.listdir(ctx["cache"]):
            mdir = os.path.join(ctx["cache"], m)
            if not os.path.isdir(mdir):
                continue
            for k in os.listdir(mdir):
                if (m, k) not in used:
                    shutil.rmtree(os.path.join(mdir, k), ignore_errors=True)


def set_output(name: str, value: str) -> None:
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"{name}={value}\n")

def load_previous(sources: list[str] | None) -> dict:
    """Önceki veriyi kaynaklardan birleştirir: her market için ilk kaynakta
    (yayındaki site) olan kullanılır; orada olmayan market (ör. yeni eklenen)
    sonraki kaynaktan (seed) alınır."""
    merged: dict = {}
    have: set[str] = set()
    for src in sources or []:
        try:
            if re.match(r"https?://", src):
                data = fetch_json(src)
            else:
                with open(src, encoding="utf-8") as f:
                    data = json.load(f)
        except Exception as e:  # ilk çalıştırmada site yoktur
            print(f"[uyarı] önceki catalogs.json okunamadı ({src}): {e}", file=sys.stderr)
            continue
        cats = data.get("catalogs") or []
        if not cats:
            continue
        if not merged:
            merged = {**data, "catalogs": [], "status": {}}
            print(f"[bilgi] önceki veri: {src}")
        new = {c["market"] for c in cats} - have
        if new and merged.get("catalogs"):
            print(f"[bilgi] {src} kaynağından eklenen marketler: {sorted(new)}")
        merged["catalogs"] += [c for c in cats if c["market"] in new]
        for m in new:
            if m in (data.get("status") or {}):
                merged["status"][m] = data["status"][m]
        have |= new
    return merged


LOGO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "logos")


def market_info(mid: str, mod, base_url: str) -> dict:
    # Kategori: market | toptan | kozmetik | ev | elektronik | diger
    info = {"id": mid, "name": mod.NAME, "category": getattr(mod, "CATEGORY", "market")}
    if base_url and os.path.exists(os.path.join(LOGO_DIR, f"{mid}.png")):
        info["logo"] = f"{base_url.rstrip('/')}/logos/{mid}.png"
    return info


def gather_last_ok(sources: list[str] | None) -> dict[str, str]:
    """Her market için bilinen en son başarılı çekim zamanı (tüm önceki kaynaklardan)."""
    best: dict[str, str] = {}
    for src in sources or []:
        try:
            if re.match(r"https?://", src):
                data = fetch_json(src)
            else:
                with open(src, encoding="utf-8") as f:
                    data = json.load(f)
        except Exception:
            continue
        for m, st in (data.get("status") or {}).items():
            t = (st or {}).get("lastOk")
            if t and t > best.get(m, ""):
                best[m] = t
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="public")
    ap.add_argument("--cache", default=".cache")
    ap.add_argument("--previous", nargs="*",
                    help="önceki catalogs.json kaynakları (URL ya da dosya), sırayla denenir")
    ap.add_argument("--base-url", default=os.environ.get("PUBLIC_BASE_URL", ""),
                    help="ŞOK resimlerinin yayınlanacağı adres, ör. https://kullanici.github.io/aktuel-data")
    ap.add_argument("--only", nargs="*", choices=MARKET_IDS)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()  # Türkiye saati
    prev = load_previous(args.previous)
    ctx = {"out": args.out, "cache": args.cache, "base_url": args.base_url,
           "prev": prev.get("catalogs", []), "warnings": []}
    prev_by_market: dict[str, list] = {}
    for c in prev.get("catalogs", []):
        prev_by_market.setdefault(c["market"], []).append(c)

    now_iso = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    prev_status = prev.get("status", {})
    last_ok_seen = gather_last_ok(args.previous)
    catalogs, status, failed = [], {}, []
    for market in args.only or MARKET_IDS:
        try:
            got = MODULES[market].scrape(today, ctx)
            catalogs += got
            status[market] = {"ok": True, "count": len(got), "lastOk": now_iso}
            print(f"[ok] {market}: {len(got)} katalog, {sum(len(c['pages']) for c in got)} sayfa")
        except Exception as e:
            traceback.print_exc()
            last_ok = last_ok_seen.get(market)
            # Geçici hatada (son başarı 3 günden yeni ve elde veri var) sadece uyarı;
            # böylece saatte bir hata e-postası gelmez.
            hard = not last_ok or not prev_by_market.get(market) or (
                dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(last_ok)
                > dt.timedelta(days=getattr(MODULES[market], "FAIL_AFTER_DAYS", FAIL_AFTER_DAYS)))
            if hard:
                failed.append(market)
            else:
                ctx["warnings"].append(f"{market}: geçici hata ({e}); önceki veri kullanıldı")
            kept = prev_by_market.get(market, [])
            # Telefondan tazelenebilen kataloglar (A101 detailApi) için uygulamaya
            # "sayfaları kendin çek" de: böylece içerik eski kalmaz.
            kept = [{**c, "stale": True} if c.get("detailApi") else c for c in kept]
            catalogs += kept
            status[market] = {"ok": False, "error": str(e)[:300], "keptPrevious": len(kept),
                              "lastOk": last_ok}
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
        "markets": [market_info(k, m, args.base_url) for k, m in MODULES.items()],
        "status": status,
        "warnings": ctx["warnings"],
        "catalogs": catalogs,
        # Bildirim durumu notify.py tarafından güncellenir; o adım çalışmazsa kaybolmasın.
        **({"notifyState": prev["notifyState"]} if prev.get("notifyState") else {}),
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


MODULES = load_markets()

if __name__ == "__main__":
    sys.exit(main())
