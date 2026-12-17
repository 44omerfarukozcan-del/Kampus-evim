import hashlib
import time
from urllib.parse import urlparse

from .models import ZiyaretGunlugu

HARIC_ONEKLER = (
    '/admin',
    '/static/',
    '/media/',
    '/favicon',
    '/manifest.json',
    '/sw.js',
    '/robots.txt',
    '/api/',
    '/ai/',
    '/mesaj-kontrol/',
)

BOT_ANAHTARLARI = (
    'googlebot', 'bingbot', 'yandexbot', 'duckduckbot', 'baiduspider',
    'slurp', 'facebookexternalhit', 'twitterbot', 'whatsapp', 'telegrambot',
    'uptimerobot', 'headlesschrome', 'lighthouse', 'pingdom', 'ahrefsbot',
    'semrushbot', 'mj12bot', 'crawler', 'spider',
)


def _istemci_ip_al(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if xff:
        ip = xff.split(',')[0].strip()
    else:
        ip = request.META.get('REMOTE_ADDR', '').strip()
    return ip


def _ip_maskele(ip):
    """KVKK uyumu için IP adresinin son bölümünü maskeler."""
    if not ip:
        return ''
    if '.' in ip:
        parcalar = ip.split('.')
        if len(parcalar) == 4:
            return f"{parcalar[0]}.{parcalar[1]}.{parcalar[2]}.***"
    if ':' in ip:
        parcalar = ip.split(':')
        return ':'.join(parcalar[:3]) + ':***'
    return '***'


def _cihaz_ve_tarayici(ua):
    low = (ua or '').lower()
    if any(b in low for b in BOT_ANAHTARLARI):
        return None, None

    if 'iphone' in low or 'ipad' in low or 'ipod' in low:
        cihaz = 'iPhone / iOS'
    elif 'android' in low:
        cihaz = 'Android'
    elif 'mobile' in low:
        cihaz = 'Mobil'
    else:
        cihaz = 'Masaüstü'

    if 'edg/' in low or 'edge/' in low:
        tarayici = 'Edge'
    elif 'opr/' in low or 'opera' in low:
        tarayici = 'Opera'
    elif 'firefox/' in low:
        tarayici = 'Firefox'
    elif 'chrome/' in low or 'crios/' in low:
        tarayici = 'Chrome'
    elif 'safari/' in low:
        tarayici = 'Safari'
    else:
        tarayici = 'Diğer'

    return cihaz, tarayici


def _sayfa_etiketi(path):
    if path == '/' or path == '':
        return 'Ana Sayfa'
    if path.startswith('/ilanlar'):
        return 'İlanlar & Harita'
    if path.startswith('/ilan-detay/'):
        parca = path.strip('/').split('/')
        return f"İlan Detayı #{parca[-1]}" if len(parca) >= 2 else 'İlan Detayı'
    if path.startswith('/ilan-ekle'):
        return 'İlan Ver'
    if path.startswith('/kayit'):
        return 'Kayıt Ol'
    if path.startswith('/giris'):
        return 'Giriş Yap'
    if path.startswith('/profil'):
        return 'Profil'
    if path.startswith('/favoriler'):
        return 'Favoriler'
    if path.startswith('/mesaj') or path.startswith('/sohbet'):
        return 'Mesajlar & Sohbet'
    if path.startswith('/belge'):
        return 'Adli Sicil Yükleme'
    if path.startswith('/gizlilik'):
        return 'KVKK & Gizlilik'
    return path[:60]


class ZiyaretTakipMiddleware:
    """
    Hafif ve KVKK dostu ziyaretçi / üye aktivite günlüğü middleware'i.
    Sadece 200 dönen HTML sayfa isteklerini kaydeder; aynı sayfada 60 sn tekrarını engeller.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        try:
            if request.method != 'GET' or response.status_code != 200:
                return response

            path = request.path or '/'
            if any(path.startswith(p) for p in HARIC_ONEKLER):
                return response

            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return response

            ctype = response.get('Content-Type', '')
            if 'text/html' not in ctype:
                return response

            ua = request.META.get('HTTP_USER_AGENT', '')
            cihaz, tarayici = _cihaz_ve_tarayici(ua)
            if cihaz is None:
                return response

            # Aynı oturumda aynı sayfa için 60 saniye tekrar engeli
            simdi = int(time.time())
            son_kayitlar = request.session.get('_ke_son_ziyaretler', {})
            son_zaman = son_kayitlar.get(path, 0)
            if simdi - son_zaman < 60:
                return response

            son_kayitlar[path] = simdi
            # Oturumu şişirmemek için son 25 sayfayı tut
            if len(son_kayitlar) > 25:
                son_kayitlar = dict(list(son_kayitlar.items())[-25:])
            request.session['_ke_son_ziyaretler'] = son_kayitlar

            ham_ip = _istemci_ip_al(request)
            ip_ozet = _ip_maskele(ham_ip)

            oturum_kodu = request.session.session_key or ''
            if not oturum_kodu:
                oturum_kodu = hashlib.sha256(f"{ham_ip}|{ua[:80]}".encode('utf-8')).hexdigest()[:16]
            else:
                oturum_kodu = oturum_kodu[:16]

            referer = request.META.get('HTTP_REFERER', '')
            yonlendiren = ''
            if referer:
                parsed = urlparse(referer)
                host = request.get_host().split(':')[0]
                if parsed.netloc and parsed.netloc.split(':')[0] != host:
                    yonlendiren = f"{parsed.netloc}{parsed.path}"[:250]

            kullanici = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None

            ZiyaretGunlugu.objects.create(
                kullanici=kullanici,
                oturum_anahtari=oturum_kodu,
                sayfa=path[:255],
                sayfa_basligi=_sayfa_etiketi(path),
                cihaz=cihaz,
                tarayici=tarayici,
                ip_ozet=ip_ozet,
                yonlendiren=yonlendiren,
            )
        except Exception:
            # Ziyaret günlüğü hatası hiçbir zaman siteyi kesintiye uğratmamalı
            pass

        return response
