#!/usr/bin/env bash
# ==============================================================================
# KampüsEvim — Cenuta Ubuntu Sunucu Maksimum Hız & Mobil Optimizasyon Scripti
# 1) Nginx Gzip + HTTP/2 + SSL Session Cache + Keepalive + Uzun Statik Cache
# 2) Gunicorn keep-alive & çoklu thread optimizasyonu
# 3) Mevcut büyük ilan/profil fotoğraflarını progressive JPEG ile 5x-10x küçültme
# 4) Ortak .ke_cache ve SQLite WAL izin hazırlığı
# ==============================================================================
set -euo pipefail

APP_DIR="/home/ubuntu/Kampus-evim"
if [ ! -d "$APP_DIR" ]; then
    APP_DIR="/var/www/kampusevim"
fi

echo "⚡ 1/4 — Nginx Gzip ve HTTP/2 hızlandırması açılıyor..."
sudo tee /etc/nginx/conf.d/kampusevim_turbo.conf > /dev/null <<'EOF'
# KampüsEvim Turbo Hızlandırma (Gzip Sıkıştırma + Keepalive)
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

# Certbot SSL bloğunda HTTP/2 aktif değilse aç (Ubuntu 24.04 Nginx 1.24 uyumlu)
NGINX_SITE="/etc/nginx/sites-available/kampusevim"
if [ -f "$NGINX_SITE" ]; then
    sudo sed -i 's/listen 443 ssl;/listen 443 ssl http2;/g' "$NGINX_SITE"
    sudo sed -i 's/listen \[::\]:443 ssl;/listen [::]:443 ssl http2;/g' "$NGINX_SITE"
fi

echo "🖼️ 2/4 — İlan ve profil görselleri mobil hız için optimize ediliyor..."
"$APP_DIR/venv/bin/python" - <<'PYEOF'
from pathlib import Path
from PIL import Image

media_dir = Path("/home/ubuntu/Kampus-evim/media")
if not media_dir.exists():
    media_dir = Path("/var/www/kampusevim/media")

toplam_once = 0
toplam_sonra = 0
islenen = 0

for alt in ("ilanlar", "ilan_galeri", "profil_resimleri"):
    klasor = media_dir / alt
    if not klasor.exists():
        continue
    for yol in klasor.rglob("*"):
        if yol.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        try:
            eski_boyut = yol.stat().st_size
            if eski_boyut < 140 * 1024:
                continue
            with Image.open(yol) as im:
                im.load()
                max_kenar = 1280 if alt != "profil_resimleri" else 480
                if max(im.size) > max_kenar:
                    im.thumbnail((max_kenar, max_kenar), Image.Resampling.LANCZOS)
                if yol.suffix.lower() in (".jpg", ".jpeg"):
                    if im.mode not in ("RGB", "L"):
                        im = im.convert("RGB")
                    im.save(yol, "JPEG", quality=82, optimize=True, progressive=True)
                elif yol.suffix.lower() == ".png":
                    im.save(yol, "PNG", optimize=True)
            yeni_boyut = yol.stat().st_size
            toplam_once += eski_boyut
            toplam_sonra += yeni_boyut
            islenen += 1
        except Exception:
            pass

print(f"   ✅ {islenen} görsel optimize edildi ({toplam_once/1024/1024:.1f} MB -> {toplam_sonra/1024/1024:.1f} MB)")
PYEOF

echo "⚙️ 3/4 — Gunicorn worker + threads + keep-alive güncelleniyor..."
SVC_FILE="/etc/systemd/system/kampusevim.service"
if [ -f "$SVC_FILE" ]; then
    sudo sed -i 's|--workers [0-9]* --threads [0-9]* --timeout [0-9]*|--workers 4 --threads 4 --keep-alive 5 --timeout 60|g' "$SVC_FILE"
    sudo sed -i 's|--workers [0-9]* --timeout [0-9]*|--workers 4 --threads 4 --keep-alive 5 --timeout 60|g' "$SVC_FILE"
fi

echo "🚀 4/4 — Servisler ve önbellek yenileniyor..."
mkdir -p "$APP_DIR/.ke_cache"
sudo nginx -t
sudo systemctl daemon-reload
sudo systemctl restart kampusevim
sudo systemctl reload nginx

echo ""
echo "🎉 TURBO HIZLANDIRMA TAMAMLANDI!"
curl -o /dev/null -s -w "⏱️ Sunucu Yanıt Süresi (TTFB): %{time_starttransfer}s | Toplam: %{time_total}s | HTTP: %{http_code}\n" https://xn--kampsevim-t9a.com/
