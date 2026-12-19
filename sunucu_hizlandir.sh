#!/usr/bin/env bash
# ==============================================================================
# KampüsEvim — Cenuta Ubuntu Sunucu Maksimum Hız & Sıfır Harici CDN Scripti
# 1) Bootstrap CSS/JS + Bootstrap Icons'ı doğrudan Türkiye sunucusuna (/static/vendor/) indirir
# 2) Nginx Gzip + HTTP/2 hızlandırması
# 3) Tüm ilan/profil/poster görsellerini mobil için progressive JPEG olarak sıkıştırır
# 4) Gunicorn --preload + keep-alive optimizasyonu + canlı TTFB hız ölçümü
# ==============================================================================
set -euo pipefail

APP_DIR="/home/ubuntu/Kampus-evim"
if [ ! -d "$APP_DIR" ]; then
    APP_DIR="/var/www/kampusevim"
fi

echo "📦 1/5 — Bootstrap 5.3.2 & Bootstrap Icons 1.11.3 yerel Türkiye sunucusuna indiriliyor (0 CDN gecikmesi)..."
VENDOR_DIR="$APP_DIR/staticfiles/vendor"
mkdir -p "$VENDOR_DIR/fonts"
curl -fsSL "https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" -o "$VENDOR_DIR/bootstrap.min.css"
curl -fsSL "https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js" -o "$VENDOR_DIR/bootstrap.bundle.min.js"
curl -fsSL "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css" -o "$VENDOR_DIR/bootstrap-icons.min.css"
curl -fsSL "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff2" -o "$VENDOR_DIR/fonts/bootstrap-icons.woff2"
curl -fsSL "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/fonts/bootstrap-icons.woff" -o "$VENDOR_DIR/fonts/bootstrap-icons.woff"
chmod -R a+rX "$VENDOR_DIR"
echo "   ✅ Yerel CSS/JS/İkon paketleri hazır ($(du -sh "$VENDOR_DIR" | awk '{print $1}'))"

echo "⚡ 2/5 — Nginx Gzip ve HTTP/2 hızlandırması açılıyor..."
sudo tee /etc/nginx/conf.d/kampusevim_turbo.conf > /dev/null <<'EOF'
gzip_vary on;
gzip_proxied any;
gzip_comp_level 5;
gzip_min_length 256;
gzip_types
    text/plain
    text/css
    text/xml
    text/javascript
    application/javascript
    application/x-javascript
    application/json
    application/xml
    image/svg+xml
    font/woff2;
EOF

NGINX_SITE="/etc/nginx/sites-available/kampusevim"
if [ -f "$NGINX_SITE" ]; then
    sudo sed -i 's/listen 443 ssl;/listen 443 ssl http2;/g' "$NGINX_SITE"
    sudo sed -i 's/listen \[::\]:443 ssl;/listen [::]:443 ssl http2;/g' "$NGINX_SITE"
fi

echo "🖼️ 3/5 — Tüm ilan, galeri, profil ve poster görselleri mobil hız için optimize ediliyor..."
"$APP_DIR/venv/bin/python" - <<'PYEOF'
from pathlib import Path
from PIL import Image

media_dir = Path("/home/ubuntu/Kampus-evim/media")
if not media_dir.exists():
    media_dir = Path("/var/www/kampusevim/media")

toplam_once = 0
toplam_sonra = 0
islenen = 0

for alt in ("ilan_resimleri", "ilanlar", "ilan_galeri", "profil_resimleri", "tanitim"):
    klasor = media_dir / alt
    if not klasor.exists():
        continue
    for yol in klasor.rglob("*"):
        if yol.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        try:
            eski_boyut = yol.stat().st_size
            if eski_boyut < 70 * 1024:
                continue
            with Image.open(yol) as im:
                im.load()
                max_kenar = 1200 if alt != "profil_resimleri" else 420
                if max(im.size) > max_kenar:
                    im.thumbnail((max_kenar, max_kenar), Image.Resampling.LANCZOS)
                if yol.suffix.lower() in (".jpg", ".jpeg"):
                    if im.mode not in ("RGB", "L"):
                        im = im.convert("RGB")
                    im.save(yol, "JPEG", quality=80, optimize=True, progressive=True)
                elif yol.suffix.lower() == ".png":
                    im.save(yol, "PNG", optimize=True)
            yeni_boyut = yol.stat().st_size
            toplam_once += eski_boyut
            toplam_sonra += yeni_boyut
            islenen += 1
        except Exception:
            pass

print(f"   ✅ {islenen} görsel optimize edildi ({toplam_once/1024/1024:.2f} MB -> {toplam_sonra/1024/1024:.2f} MB)")
PYEOF

echo "⚙️ 4/5 — Gunicorn (SQLite kilitlenmez 3 worker + otomatik yenileme) ve önbellek yenileniyor..."
SVC_FILE="/etc/systemd/system/kampusevim.service"
if [ -f "$SVC_FILE" ]; then
    sudo sed -i 's|--preload ||g' "$SVC_FILE"
    sudo sed -i 's|--workers 4 --threads 2 --timeout 60|--workers 3 --threads 1 --timeout 30 --max-requests 500 --max-requests-jitter 50|g' "$SVC_FILE"
fi

mkdir -p "$APP_DIR/.ke_cache"
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl restart kampusevim
sudo systemctl reload nginx

echo "🔎 5/5 — Isıtma ve hız testi yapılıyor..."
sleep 2
curl -s https://xn--kampsevim-t9a.com/ > /dev/null || true
curl -o /dev/null -s -w "⏱️ Sunucu Yanıtı (TTFB): %{time_starttransfer}s | Toplam İndirme: %{time_total}s | HTTP: %{http_code}\n" https://xn--kampsevim-t9a.com/
curl -o /dev/null -s -w "🗺️ Sitemap: HTTP %{http_code}\n" https://xn--kampsevim-t9a.com/sitemap.xml
curl -o /dev/null -s -w "🤖 Robots: HTTP %{http_code}\n" https://xn--kampsevim-t9a.com/robots.txt
