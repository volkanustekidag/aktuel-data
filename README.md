# Aktüel broşür toplayıcı

BİM, A101 ve ŞOK broşürlerini saat başı çeker. Uygulamanın okuyacağı tek dosya olan
`catalogs.json`'ı üretir ve Cloudflare Pages'e yayınlar. **Sunucu yok, aylık maliyet 0.**

```
GitHub Actions (saat başı)  ──►  scraper/scrape.py  ──►  Cloudflare Pages
                                                         ├── catalogs.json   (~25 KB)
                                                         ├── new.json        (yeni gelenler)
                                                         ├── img/sok/...     (ŞOK PDF → WebP)
                                                         └── index.html      (önizleme)
Uygulama  ──►  catalogs.json'ı okur, resimleri BİM/A101 CDN'inden ve bizim Pages'ten yükler
```

## Kaynaklar

| Market | Nereden | Not |
|---|---|---|
| BİM  | `bim.com.tr/Categories/680/afisler.aspx` (düz HTML) | Aktüel / İndirim / Eve Teslim afişleri, resimler `cdn1.bim.com.tr` |
| A101 | `rio.a101.com.tr/.../poster/list` + `poster/get/{id}` (JSON) | www sitesi Cloudflare ile kapalı, JSON servisi açık. 1024 ve 2048 px resim |
| ŞOK  | `kurumsal.sokmarket.com.tr/tr/firsatlar` (düz HTML → PDF) | PDF ~35 MB. Sayfalar 1400 px (~190 KB) + 2200 px HD (~650 KB) WebP'ye çevrilir |

## Dayanıklılık

- Bir market hata verirse o marketin **önceki katalogları ve resimleri korunur**. Uygulama boş kalmaz.
- Hata olduğunda iş kırmızıya döner ve **GitHub e-posta ile haber verir**. `catalogs.json` içindeki `status` alanında da görünür.
- Yayın sadece veri değiştiğinde yapılır (Cloudflare'in aylık 500 yayın sınırının çok altında kalır).
- ŞOK PDF'leri sadece yeni PDF geldiğinde çevrilir (Actions önbelleği).

## Kurulum (bir kerelik, ~15 dk)

1. **Cloudflare** hesabı aç (ücretsiz). Pages projesini workflow kendisi oluşturur;
   adresin `https://<CF_PAGES_PROJECT>.pages.dev` olur.
2. Cloudflare → My Profile → API Tokens → *Create Token* → "Cloudflare Pages: Edit" izni.
   Account ID'yi de dashboard'un sağ tarafından al.
3. GitHub repo → Settings → Secrets and variables → Actions:
   - **Secrets:** `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`
   - **Variables:** `PUBLIC_BASE_URL` = `https://aktuel-data.pages.dev`, `CF_PAGES_PROJECT` = `aktuel-data`
4. Actions sekmesi → "Broşürleri çek" → **Run workflow**. Sonra `https://aktuel-data.pages.dev` adresini aç.

## Yerelde çalıştırma

```bash
python3 -m venv .venv && .venv/bin/pip install -r scraper/requirements.txt
.venv/bin/python scraper/scrape.py --out public --base-url http://localhost:8000
cp web/index.html public/ && (cd public && python3 -m http.server 8000)
```

## catalogs.json yapısı

```jsonc
{
  "version": 1,
  "generatedAt": "2026-12-03T16:50:00+00:00",
  "markets": [{ "id": "bim", "name": "BİM" }, ...],
  "status": { "bim": { "ok": true, "count": 15 }, ... },
  "catalogs": [{
    "id": "a101-FXd2cv08vphACPVJ",       // sabit, bildirim ve favori için kullanılabilir
    "market": "a101",
    "kind": "aktuel",                    // aktuel | indirim | eve-teslim
    "name": "Aldın Aldın · Bu Hafta",
    "dateText": "26 Kasım",
    "validFrom": "2026-11-26",           // tek tarihse validTo null (o günden itibaren)
    "validTo": null,
    "cover": "https://...",
    "pages": [{ "url": "https://...", "hd": "https://..." }],  // hd: yakınlaştırınca
    "source": "https://..."
  }]
}
```
