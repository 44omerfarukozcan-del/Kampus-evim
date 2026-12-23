import os
import socket
from pathlib import Path

# BASE_DIR
BASE_DIR = Path(__file__).resolve().parent.parent

# .env dosyasını oku (GitHub'a gönderilmeden gizli anahtarları yükler)
_env_dosyasi = BASE_DIR / '.env'
if _env_dosyasi.exists():
    for _satir in _env_dosyasi.read_text(encoding='utf-8').splitlines():
        _satir = _satir.strip()
        if _satir and not _satir.startswith('#') and '=' in _satir:
            _k, _v = _satir.split('=', 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

# GÜVENLİK ANAHTARI (.env'den okunur)
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-kampusevim-yerel-gelistirme-anahtari')

# CANLIYA ALMA & GÜVENLİK AYARLARI (DHCP / Dinamik Ağ Uyumlu — Sabit IP Bağımlılığı Yok)
DEBUG = os.environ.get('DJANGO_DEBUG', 'False').lower() in ('1', 'true', 'yes')


def _dinamik_yerel_ipler():
    """DHCP ile sunucuya atanan yerel ağ IP'lerini otomatik tespit eder (sabit IP gerektirmez)."""
    ipler = []
    try:
        hostname = socket.gethostname()
        ipler.append(hostname)
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and ip not in ipler:
                ipler.append(ip)
    except Exception:
        pass
    return ipler


ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get(
        'ALLOWED_HOSTS',
        'omerozcnn.pythonanywhere.com,xn--kampsevim-t9a.com,www.xn--kampsevim-t9a.com,kampüsevim.com,www.kampüsevim.com,localhost,127.0.0.1,testserver'
    ).split(',') if h.strip()
]
for _dinamik_host in _dinamik_yerel_ipler():
    if _dinamik_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_dinamik_host)
if os.environ.get('DHCP_DYNAMIC_HOST', '0').lower() in ('1', 'true', 'yes') and '*' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append('*')

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get(
        'CSRF_TRUSTED_ORIGINS',
        'https://omerozcnn.pythonanywhere.com,https://xn--kampsevim-t9a.com,https://www.xn--kampsevim-t9a.com,https://kampüsevim.com,https://www.kampüsevim.com,http://xn--kampsevim-t9a.com,http://www.xn--kampsevim-t9a.com'
    ).split(',') if o.strip()
]
for _zorunlu_origin in (
    'https://xn--kampsevim-t9a.com',
    'https://www.xn--kampsevim-t9a.com',
    'https://kampüsevim.com',
    'https://www.kampüsevim.com',
):
    if _zorunlu_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_zorunlu_origin)

CSRF_FAILURE_VIEW = 'core.views.csrf_hatasi_gorunumu'
CSRF_COOKIE_AGE = 60 * 60 * 24 * 30  # 30 gün (mobilde sekme açık kalsa da token bozulmaz)
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# HTTPS zorunluluğu canlı ortamda ortam değişkeni (FORCE_HTTPS=1) ile aktifleştirilir
if os.environ.get('FORCE_HTTPS', '0').lower() in ('1', 'true', 'yes'):
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

# UYGULAMALAR
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Kendi Uygulamamız
    'core',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.gzip.GZipMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'core.middleware.ZiyaretTakipMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': DEBUG,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.analitik_ayarlari',
            ],
            **(
                {}
                if DEBUG
                else {
                    'loaders': [
                        ('django.template.loaders.cached.Loader', [
                            'django.template.loaders.filesystem.Loader',
                            'django.template.loaders.app_directories.Loader',
                        ]),
                    ],
                }
            ),
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# VERİTABANI (SQLite WAL + her istek sonrası kilidi anında bırakan güvenli bağlantı yönetimi)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'CONN_MAX_AGE': 0,
        'OPTIONS': {
            'timeout': 20,
        },
    }
}

# ORTAK ÖNBELLEK (Tüm Gunicorn worker'ları aynı önbelleği paylaşır -> 2FA/kod çakışması sıfır!)
_CACHE_DIR = BASE_DIR / '.ke_cache'
try:
    _CACHE_DIR.mkdir(exist_ok=True)
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
            'LOCATION': str(_CACHE_DIR),
            'TIMEOUT': 600,
            'OPTIONS': {'MAX_ENTRIES': 10000, 'CULL_FREQUENCY': 4},
        }
    }
except Exception:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        }
    }

# Oturumları önbellek destekli DB ile oku -> yoğunlukta SQLite okuma yükü düşer, kalıcılık korunur
SESSION_ENGINE = 'django.contrib.sessions.backends.cached_db'

# 1-5. HAFTA: ÖZEL KULLANICI MODELİMİZ (.edu.tr İÇİN)
AUTH_USER_MODEL = 'core.Kullanici'

# ŞİFRE DOĞRULAYICILAR
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',},
]

# DİL VE SAAT DİLİMİ (TÜRKİYE İÇİN AYARLI)
LANGUAGE_CODE = 'tr'
TIME_ZONE = 'Europe/Istanbul'
USE_I18N = True
USE_TZ = True

# STATİK DOSYALAR (CSS, JavaScript, Resimler)
STATIC_URL = 'static/'
# 10. HAFTA: CANLI SUNUCUNUN (PYTHONANYWHERE) STATİK DOSYALARI BULABİLMESİ İÇİN EKLENDİ
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

# MEDYA DOSYALARI (Herkese açık ilan/profil görselleri)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# HASSAS BELGELER (Adli sicil ve öğrenci belgeleri herkese açık /media/ dışında saklanır)
PRIVATE_UPLOAD_ROOT = os.path.join(BASE_DIR, 'private_uploads')

# VARSAYILAN KİMLİK ALANI TİPİ
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- E-POSTA (SMTP) AYARLARI (Gizli şifre .env / ortam değişkeninden okunur) ---
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 6
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', 'kampusevim55@gmail.com')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'KampüsEvim <kampusevim55@gmail.com>')
SITE_URL = os.environ.get('SITE_URL', 'https://omerozcnn.pythonanywhere.com')

# --- YAPAY ZEKA (KAMPÜSAİ / GEMİNİ API) AYARLARI ---
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')

# --- GOOGLE ANALYTICS 4 (GA4) & SEARCH CONSOLE SEO ---
GA_MEASUREMENT_ID = os.environ.get('GA_MEASUREMENT_ID', 'G-4SKMCYRPY3')
GOOGLE_SITE_VERIFICATION = os.environ.get('GOOGLE_SITE_VERIFICATION', '')

# --- ANDROID GOOGLE PLAY TWA (DIGITAL ASSET LINKS) ---
ANDROID_APP_PACKAGE = os.environ.get('ANDROID_APP_PACKAGE', 'com.xn__kampsevim_t9a.twa')
ANDROID_SHA256_FINGERPRINTS = [
    fp.strip() for fp in os.environ.get(
        'ANDROID_SHA256_FINGERPRINTS',
        'B8:91:1E:0A:DC:FB:6D:CD:EB:6D:AC:87:8A:DB:4A:A9:C0:B8:5E:64:48:9F:2C:52:30:59:D3:A7:9B:39:53:1F,'
        'A3:4B:05:87:02:F1:24:42:16:36:5A:09:94:4F:DF:DA:50:79:0C:77:C3:F0:A9:FC:7C:91:3C:69:E5:E2:80:8F'
    ).split(',') if fp.strip()
]

# --- WHATSAPP CLOUD API & DOĞRULAMA HATTI (.env) ---
WHATSAPP_OTP_ACTIVE = os.environ.get('WHATSAPP_OTP_ACTIVE', '0').lower() in ('1', 'true', 'yes')
WHATSAPP_SENDER_NUMBER = os.environ.get('WHATSAPP_SENDER_NUMBER', '905015795083')
WHATSAPP_API_TOKEN = os.environ.get('WHATSAPP_API_TOKEN', '')
WHATSAPP_PHONE_ID = os.environ.get('WHATSAPP_PHONE_ID', '')
ADMIN_2FA_REQUIRED = os.environ.get('ADMIN_2FA_REQUIRED', '1').lower() in ('1', 'true', 'yes')