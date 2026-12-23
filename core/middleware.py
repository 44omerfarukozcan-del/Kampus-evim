import hashlib
import ipaddress
import json
import threading
import time
import urllib.request
from urllib.parse import urlparse

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.db import connection, connections

from .models import ZiyaretGunlugu

_GEO_SEMAPHORE = threading.BoundedSemaphore(2)

HARIC_ONEKLER = (
    '/admin',
    '/static/',
    '/media/',
    '/favicon',
    '/manifest.json',
    '/sw.js',
    '/robots.txt',
    '/api/ai/',
    '/api/v1/',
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
        ip = (request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or '').strip()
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


def _ozel_ip_mi(ip):
    if not ip:
        return True
    try:
        addr = ipaddress.ip_address(ip)
        return addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local
    except ValueError:
        return True


def _ip_konum_sorgula(ip):
    """Gerçek genel IP adresinden ülke/şehir bilgisini 24 saat önbellekli olarak çözer."""
    if _ozel_ip_mi(ip):
        return 'Yerel Ağ', 'Yerel', 'LO'

    cache_key = f'ke_geo_ip_{ip}'
    onbellek = cache.get(cache_key)
    if onbellek:
        return onbellek

    sonuc = ('Bilinmiyor', 'Bilinmiyor', '')
    # 1) ip-api.com (Türkçe ülke/şehir desteği, hızlı)
    try:
        req = urllib.request.Request(
            f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,regionName,city&lang=tr",
            headers={'User-Agent': 'KampusEvim-GeoLog/1.0'},
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            veri = json.loads(resp.read().decode('utf-8', errors='ignore'))
            if veri.get('status') == 'success':
                ulke = (veri.get('country') or 'Bilinmiyor')[:80]
                sehir = (veri.get('city') or veri.get('regionName') or 'Bilinmiyor')[:80]
                kod = (veri.get('countryCode') or '')[:8]
                sonuc = (ulke, sehir, kod)
                cache.set(cache_key, sonuc, 60 * 60 * 24)
                return sonuc
    except Exception:
        pass

    # 2) Yedek: ipwho.is (HTTPS)
    try:
        req = urllib.request.Request(
            f"https://ipwho.is/{ip}",
            headers={'User-Agent': 'KampusEvim-GeoLog/1.0'},
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            veri = json.loads(resp.read().decode('utf-8', errors='ignore'))
            if veri.get('success'):
                ulke = (veri.get('country') or 'Bilinmiyor')[:80]
                sehir = (veri.get('city') or veri.get('region') or 'Bilinmiyor')[:80]
                kod = (veri.get('country_code') or '')[:8]
                sonuc = (ulke, sehir, kod)
                cache.set(cache_key, sonuc, 60 * 60 * 24)
                return sonuc
    except Exception:
        pass

    cache.set(cache_key, sonuc, 60 * 15)
    return sonuc


def _arka_planda_ziyaret_kaydet(kayit_verisi, ham_ip, konum_hazir):
    """Ziyaret kaydını ve gerekirse IP konumunu arka planda kaydeder (0 ms yanıt gecikmesi)."""
    if not _GEO_SEMAPHORE.acquire(blocking=False):
        return
    try:
        if not konum_hazir and ham_ip:
            ulke, sehir, kod = _ip_konum_sorgula(ham_ip)
            kayit_verisi['ulke'] = ulke
            kayit_verisi['sehir'] = sehir
            kayit_verisi['ulke_kodu'] = kod
        ZiyaretGunlugu.objects.create(**kayit_verisi)
    except Exception:
        pass
    finally:
        try:
            connections.close_all()
        except Exception:
            pass
        _GEO_SEMAPHORE.release()


def tek_cihaz_oturum_kaydet(sender, request, user, **kwargs):
    """
    user_logged_in sinyali: Bir hesaba yeni bir cihazdan giriş yapıldığında
    önceki cihazdaki aktif Django oturumunu veritabanından anında siler.
    """
    try:
        if not request or not user:
            return
        if not request.session.session_key:
            request.session.save()
        yeni_key = request.session.session_key or ''
        eski_key = getattr(user, 'aktif_oturum_anahtari', '') or ''
        if eski_key and yeni_key and eski_key != yeni_key:
            Session.objects.filter(session_key=eski_key).delete()
        if yeni_key and eski_key != yeni_key:
            user.__class__.objects.filter(pk=user.pk).update(aktif_oturum_anahtari=yeni_key)
            user.aktif_oturum_anahtari = yeni_key
    except Exception:
        pass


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
    if path.startswith('/ilan-duzenle'):
        return 'İlan Düzenle'
    if path.startswith('/kayit'):
        return 'Kayıt Ol'
    if path.startswith('/giris'):
        return 'Giriş Yap'
    if path.startswith('/profil'):
        return 'Profil'
    if path.startswith('/basvuru-durumu'):
        return 'Başvuru Durumu'
    if path.startswith('/favoriler'):
        return 'Favoriler'
    if path.startswith('/mesaj') or path.startswith('/sohbet'):
        return 'Mesajlar & Sohbet'
    if path.startswith('/ogrenci-belgesi'):
        return 'Öğrenci Belgesi Yükleme'
    if path.startswith('/belge'):
        return 'Adli Sicil Yükleme'
    if path.startswith('/yonetim'):
        return 'Yönetim Paneli'
    if path.startswith('/api/docs'):
        return 'REST API Dokümantasyon'
    if path.startswith('/gizlilik'):
        return 'KVKK & Gizlilik'
    return path[:60]


class ZiyaretTakipMiddleware:
    """
    1) Tek cihaz oturum kilidi kontrolü (başka cihazdan giriş yapıldıysa eski oturumu kapatır).
    2) Hafif, KVKK dostu ve coğrafi konumlu (Ülke / Şehir / Bölüm) ziyaretçi günlüğü.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 1) Tek Cihaz Oturum Kilidi Kontrolü
        try:
            user = getattr(request, 'user', None)
            if user and user.is_authenticated:
                aktif_key = getattr(user, 'aktif_oturum_anahtari', '') or ''
                mevcut_key = request.session.session_key or ''
                if aktif_key and mevcut_key and aktif_key != mevcut_key:
                    logout(request)
                    messages.warning(
                        request,
                        "🔒 Hesabınıza başka bir cihazdan giriş yapıldığı için bu oturum güvenlik amacıyla kapatıldı."
                    )
        except Exception:
            pass

        response = self.get_response(request)

        # 2) Ziyaretçi & Ülke/Şehir/Bölüm Günlüğü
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

            ham_ip = _istemci_ip_al(request)
            ip_ozet = _ip_maskele(ham_ip)

            oturum_kodu = request.session.session_key or ''
            if not oturum_kodu:
                oturum_kodu = hashlib.sha256(f"{ham_ip}|{ua[:80]}".encode('utf-8')).hexdigest()[:16]
            else:
                oturum_kodu = oturum_kodu[:16]

            # Aynı ziyaretçi/oturum için aynı sayfada 60 sn tekrar engeli (cache üzerinden -> oturum DB yazma kilidi YOK!)
            ziyaret_cache_key = f"ke_vis_{hashlib.md5(f'{oturum_kodu}:{path}'.encode('utf-8')).hexdigest()[:16]}"
            if cache.get(ziyaret_cache_key):
                return response
            cache.set(ziyaret_cache_key, 1, 60)

            referer = request.META.get('HTTP_REFERER', '')
            yonlendiren = ''
            if referer:
                parsed = urlparse(referer)
                host = request.get_host().split(':')[0]
                if parsed.netloc and parsed.netloc.split(':')[0] != host:
                    yonlendiren = f"{parsed.netloc}{parsed.path}"[:250]

            kullanici = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None

            # Önbellekte veya yerel IP ise anında yaz; değilse arka planda çöz (0 ms gecikme!)
            onbellek_konum = None
            if _ozel_ip_mi(ham_ip):
                onbellek_konum = ('Yerel Ağ', 'Yerel', 'LO')
            else:
                onbellek_konum = cache.get(f'ke_geo_ip_{ham_ip}')

            ulke, sehir, kod = onbellek_konum if onbellek_konum else ('', '', '')

            kayit_verisi = {
                'kullanici_id': kullanici.id if kullanici else None,
                'oturum_anahtari': oturum_kodu,
                'sayfa': path[:255],
                'sayfa_basligi': _sayfa_etiketi(path),
                'cihaz': cihaz,
                'tarayici': tarayici,
                'ulke': ulke,
                'sehir': sehir,
                'ulke_kodu': kod,
                'ip_ozet': ip_ozet,
                'yonlendiren': yonlendiren,
            }
            if connection.in_atomic_block:
                ZiyaretGunlugu.objects.create(**kayit_verisi)
            else:
                threading.Thread(
                    target=_arka_planda_ziyaret_kaydet,
                    args=(kayit_verisi, ham_ip, bool(onbellek_konum)),
                    daemon=True,
                ).start()
        except Exception:
            pass

        return response
