#!/usr/bin/env bash
# ==============================================================================
# KampüsEvim — AWS Lightsail (Ubuntu 24.04) Tek Komutla Otomatik Kurulum Scripti
# Alan Adı: kampüsevim.com (Punycode: xn--kampsevim-t9a.com)
# ==============================================================================
set -euo pipefail

APP_DIR="/home/ubuntu/Kampus-evim"
DOMAIN="xn--kampsevim-t9a.com"
REPO_URL="https://github.com/44omerfarukozcan-del/Kampus-evim.git"

echo "🚀 1/6 — Sistem güncelleniyor ve Python / Nginx / Certbot kuruluyor..."
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
    git python3-venv python3-pip nginx certbot python3-certbot-nginx

echo "📦 2/6 — KampüsEvim GitHub deposu çekiliyor..."
if [ -d "$APP_DIR/.git" ]; then
    cd "$APP_DIR"
    git pull origin main
else
    git clone "$REPO_URL" "$APP_DIR"
    cd "$APP_DIR"
fi

echo "🐍 3/6 — Sanal ortam (venv) ve Django bağımlılıkları kuruluyor..."
if [ ! -d "$APP_DIR/venv" ]; then
    python3 -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install -q --upgrade pip
"$APP_DIR/venv/bin/pip" install -q django gunicorn pillow pypdf

echo "🔐 4/6 — .env ortam yapılandırması hazırlanıyor..."
if [ ! -f "$APP_DIR/.env" ]; then
    RAND_KEY=$("$APP_DIR/venv/bin/python" -c "import secrets; print(secrets.token_urlsafe(50))")
    cat > "$APP_DIR/.env" <<EOF
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=${RAND_KEY}
SITE_URL=https://${DOMAIN}
ALLOWED_HOSTS=${DOMAIN},www.${DOMAIN},localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://${DOMAIN},https://www.${DOMAIN},http://${DOMAIN},http://www.${DOMAIN}
FORCE_HTTPS=0
EMAIL_HOST_USER=kampusevim55@gmail.com
EMAIL_HOST_PASSWORD=${EMAIL_PASS:-}
GEMINI_API_KEY=${GEMINI_KEY:-}
GA_MEASUREMENT_ID=G-4SKMCYRPY3
WHATSAPP_OTP_ACTIVE=0
ADMIN_2FA_REQUIRED=1
EOF
    chmod 600 "$APP_DIR/.env"
fi

echo "🗄️ 5/6 — Veritabanı göçleri (migrate) ve statik dosyalar hazırlanıyor..."
mkdir -p "$APP_DIR/private_uploads" "$APP_DIR/backups"
chmod 700 "$APP_DIR/private_uploads"
"$APP_DIR/venv/bin/python" manage.py migrate --noinput
"$APP_DIR/venv/bin/python" manage.py collectstatic --noinput

# Demo ilanlar henüz yoksa otomatik yükle
if [ -f "$APP_DIR/demo_verileri_yukle.py" ]; then
    ILAN_SAYI=$("$APP_DIR/venv/bin/python" manage.py shell -c "from core.models import Ilan; print(Ilan.objects.count())" 2>/dev/null || echo "0")
    if [ "$ILAN_SAYI" = "0" ]; then
        echo "🏠 15 gerçekçi Samsun demo ilanı yükleniyor..."
        "$APP_DIR/venv/bin/python" demo_verileri_yukle.py || true
    fi
fi

echo "⚙️ 6/6 — Gunicorn (systemd) ve Nginx ters vekil yapılandırılıyor..."
sudo usermod -aG ubuntu www-data
chmod 750 /home/ubuntu
chmod -R a+rX "$APP_DIR/staticfiles" "$APP_DIR/media"

sudo tee /etc/systemd/system/kampusevim.service > /dev/null <<EOF
[Unit]
Description=KampusEvim Django Gunicorn Sunucusu
After=network.target

[Service]
User=ubuntu
Group=www-data
UMask=007
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/venv/bin/gunicorn --access-logfile - --workers 3 --timeout 60 --bind unix:${APP_DIR}/kampusevim.sock config.wsgi:application
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable kampusevim
sudo systemctl restart kampusevim

sudo tee /etc/nginx/sites-available/kampusevim > /dev/null <<EOF
server {
    listen 80;
    server_name ${DOMAIN} www.${DOMAIN} _;

    client_max_body_size 25M;

    location = /favicon.ico { access_log off; log_not_found off; }

    location /static/ {
        alias ${APP_DIR}/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /media/ {
        alias ${APP_DIR}/media/;
        expires 7d;
        add_header Cache-Control "public";
    }

    location /private_uploads/ {
        deny all;
        return 403;
    }

    location / {
        include proxy_params;
        proxy_pass http://unix:${APP_DIR}/kampusevim.sock;
        proxy_read_timeout 60s;
    }
}
EOF

sudo ln -sf /etc/nginx/sites-available/kampusevim /etc/nginx/sites-enabled/kampusevim
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx

echo ""
echo "✅ KURULUM BAŞARIYLA TAMAMLANDI!"
echo "🔎 Sağlık testi:"
curl -s http://127.0.0.1/api/v1/health/ || true
echo ""
echo ""
echo "🔒 GoDaddy DNS ayarlarını yaptıktan ~5 dk sonra ÜCRETSİZ HTTPS (SSL) açmak için şu komutu çalıştırın:"
echo "   sudo certbot --nginx -d ${DOMAIN} -d www.${DOMAIN} --non-interactive --agree-tos -m kampusevim55@gmail.com --redirect"
echo "   sed -i 's/^FORCE_HTTPS=0/FORCE_HTTPS=1/' ${APP_DIR}/.env && sudo systemctl restart kampusevim"
