"""Yeni broşürler için Firebase Cloud Messaging bildirimi gönderir.

scrape.py'den sonra çalışır:
    python scraper/notify.py --out public --previous <yayındaki catalogs.json> [--dry-run]

- Uygulama, favori marketler için `market_<id>` konusuna (topic) abone olur.
- Yeni broşür (public/new.json) bekleyenler listesine eklenir.
- Gönderim kuralları: Türkiye saatiyle 08:00-22:00 arası, aynı markete en fazla
  ~günde 1 bildirim. Gece gelenler sabah gönderilir. 3 günden eski bekleyenler atılır.
- Durum (bekleyenler, son gönderim zamanı) catalogs.json içindeki `notifyState`
  alanında saklanır; bir sonraki çalıştırma yayındaki siteden okur.
- Kimlik: FCM_SERVICE_ACCOUNT ortam değişkeni (servis hesabı JSON). Yoksa sadece
  ne gönderileceğini yazar (dry-run).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import fetch_json  # noqa: E402

TR = dt.timezone(dt.timedelta(hours=3))
QUIET_START, QUIET_END = 22, 8          # 22:00-08:00 arası gönderme
MIN_GAP = dt.timedelta(hours=20)        # aynı markete en fazla ~günde 1
PENDING_MAX_AGE = dt.timedelta(days=3)
SKIP_KINDS = {"kampanya"}               # afiş derlemeleri sık değişir, bildirim değeri düşük


def load_state(sources: list[str]) -> dict:
    for src in sources:
        try:
            data = fetch_json(src) if src.startswith("http") else json.load(open(src, encoding="utf-8"))
        except Exception:
            continue
        st = data.get("notifyState")
        if isinstance(st, dict):
            return {"pending": st.get("pending") or {}, "lastSent": st.get("lastSent") or {}}
    return {"pending": {}, "lastSent": {}}


def fcm_session():
    raw = os.environ.get("FCM_SERVICE_ACCOUNT")
    if not raw:
        return None, None
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession

    info = json.loads(raw)
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/firebase.messaging"])
    return AuthorizedSession(creds), info["project_id"]


def build_message(market_id: str, market_name: str, cats: list[dict]) -> dict:
    first = cats[0]
    if len(cats) == 1:
        label = first["name"] if market_id != "bim" else {"indirim": "İndirim", "eve-teslim": "Eve Teslim"}.get(first["kind"], "Aktüel")
        body = f"Yeni broşür: {label} · {first['dateText']}".strip(" ·")
    else:
        body = f"{len(cats)} yeni broşür yayında"
    msg = {
        "topic": f"market_{market_id}",
        "notification": {"title": market_name, "body": body},
        "data": {"market": market_id, "catalogId": first["id"]},
        "android": {"priority": "normal", "notification": {"tag": f"market_{market_id}"}},
        "apns": {"headers": {"apns-collapse-id": f"market_{market_id}"},
                 "payload": {"aps": {"sound": "default"}}},
    }
    if first.get("cover"):
        msg["android"]["notification"]["image"] = first["cover"]
    return msg


def send_test(market: str, validate_only: bool, token: str | None = None) -> int:
    session, project = fcm_session()
    if session is None:
        print("FCM_SERVICE_ACCOUNT yok", file=sys.stderr)
        return 1
    msg = {
        "notification": {"title": "Aktüeller · deneme", "body": f"{market} için deneme bildirimi"},
        "data": {"market": market},
    }
    if token:
        msg["token"] = token  # tek cihaza: APNs/FCM hatası ayrıntılı döner
    else:
        msg["topic"] = f"market_{market}"
    r = session.post(f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
                     json={"message": msg, "validate_only": validate_only}, timeout=30)
    try:
        err = r.json().get("error", {})
        codes = [d.get("errorCode") for d in err.get("details", []) if d.get("errorCode")]
        info = f"status={err.get('status')} codes={codes} msg={err.get('message', '')[:200].replace(project, '<proje>')}"
    except Exception:
        info = ""
    print(f"[test] {r.status_code} {info if r.status_code != 200 else 'OK'}")
    return 0 if r.status_code == 200 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="public")
    ap.add_argument("--previous", nargs="*", default=[])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--test-market", help="sadece bu markete deneme bildirimi gönder (durumu değiştirmez)")
    ap.add_argument("--validate-only", action="store_true", help="FCM'e doğrulat, gerçekten gönderme")
    ap.add_argument("--token", help="konu yerine tek bir cihaz jetonuna gönder (hata ayıklama)")
    args = ap.parse_args()

    if args.test_market:
        return send_test(args.test_market, args.validate_only, args.token)

    cat_path = os.path.join(args.out, "catalogs.json")
    data = json.load(open(cat_path, encoding="utf-8"))
    new = json.load(open(os.path.join(args.out, "new.json"), encoding="utf-8"))
    state = load_state(args.previous)
    before = json.dumps(state, sort_keys=True)

    now = dt.datetime.now(TR)
    by_id = {c["id"]: c for c in data["catalogs"]}
    names = {m["id"]: m["name"] for m in data["markets"]}

    # 1) Yeni gelenleri bekleyenlere ekle
    for n in new:
        c = by_id.get(n["id"])
        if not c or c.get("kind") in SKIP_KINDS:
            continue
        state["pending"].setdefault(c["market"], {})[c["id"]] = now.isoformat(timespec="seconds")

    # 2) Artık olmayan ya da çok eski bekleyenleri at
    for m in list(state["pending"]):
        keep = {cid: t for cid, t in state["pending"][m].items()
                if cid in by_id and now - dt.datetime.fromisoformat(t) <= PENDING_MAX_AGE}
        if keep:
            state["pending"][m] = keep
        else:
            del state["pending"][m]

    # 3) Gönder
    quiet = now.hour >= QUIET_START or now.hour < QUIET_END
    session, project = (None, None) if args.dry_run else fcm_session()
    sent = 0
    for m, ids in sorted(state["pending"].items()):
        last = state["lastSent"].get(m)
        if quiet:
            print(f"[bildirim] {m}: sessiz saat, {len(ids)} bekliyor")
            continue
        if last and now - dt.datetime.fromisoformat(last) < MIN_GAP:
            print(f"[bildirim] {m}: son gönderim {last}, {len(ids)} bekliyor")
            continue
        cats = sorted((by_id[i] for i in ids), key=lambda c: c.get("validFrom") or "", reverse=True)
        msg = build_message(m, names.get(m, m), cats)
        if session is None:
            print(f"[bildirim] (gönderilmedi, dry-run) {json.dumps(msg, ensure_ascii=False)}")
            continue
        r = session.post(f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
                         json={"message": msg}, timeout=30)
        if r.status_code == 200:
            print(f"[bildirim] gönderildi: {m} — {msg['notification']['body']}")
            state["lastSent"][m] = now.isoformat(timespec="seconds")
            del state["pending"][m]
            sent += 1
        else:
            print(f"[bildirim] HATA {m}: {r.status_code} {r.text[:300]}", file=sys.stderr)

    data["notifyState"] = state
    with open(cat_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    changed = json.dumps(state, sort_keys=True) != before
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")
    print(f"[bildirim] gönderilen: {sent}, bekleyen market: {len(state['pending'])}, durum değişti: {changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
