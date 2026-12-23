"""
KampüsEvim Genel REST API v1 + GeoJSON Harita API + OpenAPI 3.0 Şeması & Etkileşimli Dokümantasyon.
Mobil uygulamalar (iOS/Android), üniversite entegrasyonları ve Postman/Swagger testleri için standart JSON çıktısı üretir.
Hiçbir kişisel/gizli veri (e-posta, telefon, adli sicil/öğrenci PDF) dışarıya açılmaz.
"""
import math
import socket
from django.db import connection
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import Ilan, Kullanici, SicilBelgesi, OgrenciBelgesi
from .verification import tam_onayli_ogrenci_mi

ILCE_MERKEZ_KOORD = {
    'Atakum': (41.3315, 36.2650),
    'İlkadım': (41.2867, 36.3300),
    'Canik': (41.2735, 36.3655),
    '19 Mayıs (Ballıca)': (41.4882, 36.0775),
    'Tekkeköy': (41.2140, 36.4580),
    'Diğer': (41.2928, 36.3313),
}


def _api_json(veri, status=200):
    """UTF-8, CORS-uyumlu standart REST JSON yanıtı döndürür."""
    resp = JsonResponse(veri, status=status, json_dumps_params={'ensure_ascii': False})
    resp['Access-Control-Allow-Origin'] = '*'
    resp['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
    resp['X-API-Version'] = '1.0'
    return resp


def _yayindaki_ilanlar():
    simdi = timezone.now()
    return (
        Ilan.objects.filter(is_active=True, yayin_durumu='Yayında')
        .filter(Q(son_yayin_tarihi__isnull=True) | Q(son_yayin_tarihi__gte=simdi))
        .select_related('kullanici', 'kullanici__profil', 'kullanici__sicilbelgesi', 'kullanici__ogrenci_belgesi')
        .prefetch_related('ek_fotograflar')
    )


def _ilan_serialize(request, ilan, detayli=False):
    uye_mi = tam_onayli_ogrenci_mi(getattr(request, 'user', None))
    if uye_mi:
        lat = ilan.enlem
        lng = ilan.boylam
        if lat is None or lng is None:
            lat, lng = ILCE_MERKEZ_KOORD.get(ilan.ilce, (41.2928, 36.3313))
    else:
        # Hibrit gizlilik: anonim API isteklerinde tam bina koordinatı yerine yalnızca ilçe merkezi döner
        lat, lng = ILCE_MERKEZ_KOORD.get(ilan.ilce, (41.2928, 36.3313))

    kapak_url = request.build_absolute_uri(ilan.ilan_resmi.url) if ilan.ilan_resmi else None
    try:
        profil = ilan.kullanici.profil
        guven_skoru = profil.guven_skoru
        bolum = profil.bolum or ''
    except Exception:
        guven_skoru = 0
        bolum = ''

    try:
        sicil_onayli = bool(ilan.kullanici.sicilbelgesi.onay_durumu)
    except Exception:
        sicil_onayli = False

    try:
        ogrenci_onayli = bool(ilan.kullanici.ogrenci_belgesi.onay_durumu)
    except Exception:
        ogrenci_onayli = False

    veri = {
        'id': ilan.id,
        'baslik': ilan.baslik,
        'ilan_turu': ilan.ilan_turu,
        'ilce': ilan.ilce,
        'mahalle': (ilan.mahalle or '') if uye_mi else '',
        'kampus_yakinligi': ilan.kampus_yakinligi,
        'oda_sayisi': ilan.oda_sayisi,
        'evde_yasayan_kisi': ilan.evde_yasayan_kisi,
        'fiyat_tl': float(ilan.fiyat),
        'depozito_tl': float(ilan.depozito) if ilan.depozito is not None else None,
        'aidat_tl': float(ilan.aidat) if ilan.aidat is not None else None,
        'esya_durumu': ilan.esya_durumu,
        'faturalar_dahil': ilan.faturalar_dahil,
        'konum': {
            'enlem': round(float(lat), 6 if uye_mi else 4),
            'boylam': round(float(lng), 6 if uye_mi else 4),
            'tam_konum_gizli': not uye_mi,
            'google_haritalar_url': (
                f"https://www.google.com/maps?q={float(lat):.6f},{float(lng):.6f}" if uye_mi else None
            ),
        },
        'kapak_fotograf_url': kapak_url,
        'ilan_url': request.build_absolute_uri(reverse('ilan_detay', args=[ilan.id])),
        'sahip': {
            'kullanici_adi': ilan.kullanici.username if uye_mi else 'Doğrulanmış Öğrenci',
            'bolum': bolum if uye_mi else '',
            'guven_skoru': guven_skoru,
            'sicil_onayli': sicil_onayli,
            'ogrenci_belgesi_onayli': ogrenci_onayli,
        },
        'olusturulma_tarihi': ilan.olusturulma_tarihi.isoformat(),
    }

    if detayli:
        galeri = []
        if kapak_url:
            galeri.append(kapak_url)
        for ef in ilan.ek_fotograflar.all():
            if ef.resim:
                galeri.append(request.build_absolute_uri(ef.resim.url))
        veri['aciklama'] = ilan.aciklama
        veri['galeri_fotograflari'] = galeri
        veri['kalan_gun'] = ilan.kalan_gun
        veri['sorular'] = (
            [
                {
                    'id': s.id,
                    'soran': s.soran.username,
                    'soru': s.soru_metni,
                    'cevap': s.cevap_metni or None,
                    'tarih': s.olusturulma_tarihi.isoformat(),
                }
                for s in ilan.sorular.select_related('soran').order_by('-olusturulma_tarihi')[:20]
            ]
            if uye_mi
            else []
        )

    return veri


@require_GET
def api_health(request):
    """Sistem sağlık durumu ve dinamik ağ (DHCP uyumlu) bilgisi."""
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        db_ok = False

    return _api_json({
        'durum': 'ok' if db_ok else 'hata',
        'servis': 'KampüsEvim REST API',
        'versiyon': '1.0',
        'veritabani': 'bagli' if db_ok else 'hata',
        'ag_yapisi': {
            'dinamik_host_destegi': True,
            'aktif_host': request.get_host(),
            'sunucu_adi': socket.gethostname(),
            'not': 'Uygulama sabit (static) IP bagimliligi olmadan DHCP ve bulut ortamlarinda dinamik calisir.',
        },
        'zaman': timezone.now().isoformat(),
    }, status=200 if db_ok else 503)


@require_GET
def api_ilanlar_listesi(request):
    """Yayındaki öğrenci ilanlarını filtreli ve sayfalı JSON olarak döndürür."""
    qs = _yayindaki_ilanlar().order_by('-olusturulma_tarihi')

    ilce = request.GET.get('ilce', '').strip()
    kampus = request.GET.get('kampus', '').strip()
    ilan_turu = request.GET.get('ilan_turu', '').strip()
    oda_sayisi = request.GET.get('oda_sayisi', '').strip()
    q = request.GET.get('q', '').strip()
    min_fiyat = request.GET.get('min_fiyat', '').strip()
    max_fiyat = request.GET.get('max_fiyat', '').strip()
    esyali = request.GET.get('esyali', '').strip().lower()
    faturalar_dahil = request.GET.get('faturalar_dahil', '').strip().lower()
    siralama = request.GET.get('siralama', 'yeni').strip()

    if ilce:
        qs = qs.filter(ilce__icontains=ilce)
    if kampus:
        qs = qs.filter(kampus_yakinligi__icontains=kampus)
    if ilan_turu:
        qs = qs.filter(ilan_turu__icontains=ilan_turu)
    if oda_sayisi:
        qs = qs.filter(oda_sayisi__icontains=oda_sayisi)
    if q:
        qs = qs.filter(Q(baslik__icontains=q) | Q(aciklama__icontains=q) | Q(mahalle__icontains=q) | Q(ilce__icontains=q))
    if min_fiyat.isdigit():
        qs = qs.filter(fiyat__gte=int(min_fiyat))
    if max_fiyat.isdigit():
        qs = qs.filter(fiyat__lte=int(max_fiyat))
    if esyali in ('1', 'true', 'evet'):
        qs = qs.filter(esya_durumu=True)
    if faturalar_dahil in ('1', 'true', 'evet'):
        qs = qs.filter(faturalar_dahil=True)

    if siralama == 'fiyat_artan':
        qs = qs.order_by('fiyat')
    elif siralama == 'fiyat_azalan':
        qs = qs.order_by('-fiyat')

    try:
        sayfa = max(1, int(request.GET.get('sayfa', 1)))
    except ValueError:
        sayfa = 1
    try:
        limit = min(50, max(1, int(request.GET.get('limit', 20))))
    except ValueError:
        limit = 20

    toplam = qs.count()
    toplam_sayfa = max(1, math.ceil(toplam / limit))
    bas = (sayfa - 1) * limit
    dilim = list(qs[bas:bas + limit])

    return _api_json({
        'ok': True,
        'toplam': toplam,
        'sayfa': sayfa,
        'limit': limit,
        'toplam_sayfa': toplam_sayfa,
        'sonuclar': [_ilan_serialize(request, i, detayli=False) for i in dilim],
    })


@require_GET
def api_ilan_detay(request, id):
    """Tek bir yayındaki ilanın tüm herkese açık detaylarını JSON döndürür."""
    ilan = get_object_or_404(_yayindaki_ilanlar(), id=id)
    return _api_json({
        'ok': True,
        'ilan': _ilan_serialize(request, ilan, detayli=True),
    })


@require_GET
def api_harita_geojson(request):
    """Tüm yayındaki Samsun ilanlarını standart GeoJSON FeatureCollection formatında döndürür."""
    features = []
    for ilan in _yayindaki_ilanlar().order_by('-olusturulma_tarihi'):
        lat = ilan.enlem
        lng = ilan.boylam
        if lat is None or lng is None:
            lat, lng = ILCE_MERKEZ_KOORD.get(ilan.ilce, (41.2928, 36.3313))
        features.append({
            'type': 'Feature',
            'geometry': {
                'type': 'Point',
                'coordinates': [round(float(lng), 6), round(float(lat), 6)],
            },
            'properties': {
                'id': ilan.id,
                'baslik': ilan.baslik,
                'ilce': ilan.ilce,
                'mahalle': ilan.mahalle or '',
                'kampus': ilan.kampus_yakinligi,
                'oda_sayisi': ilan.oda_sayisi,
                'fiyat_tl': float(ilan.fiyat),
                'url': request.build_absolute_uri(reverse('ilan_detay', args=[ilan.id])),
            },
        })

    return _api_json({
        'type': 'FeatureCollection',
        'toplam_pin': len(features),
        'features': features,
    })


@require_GET
def api_istatistikler(request):
    """Canlı platform ve ilçe bazlı kira ortalamaları özet istatistiklerini döndürür."""
    aktif_qs = _yayindaki_ilanlar()
    ilce_ozet = list(
        aktif_qs.values('ilce')
        .annotate(ilan_sayisi=Count('id'), ortalama_kira=Avg('fiyat'))
        .order_by('-ilan_sayisi')
    )
    for row in ilce_ozet:
        row['ortalama_kira_tl'] = round(float(row.pop('ortalama_kira') or 0), 2)

    return _api_json({
        'ok': True,
        'platform': {
            'aktif_ilan': aktif_qs.count(),
            'dogrulanmis_ogrenci': Kullanici.objects.filter(is_active=True, eposta_dogrulandi=True).count(),
            'onayli_ogrenci_belgesi': OgrenciBelgesi.objects.filter(onay_durumu=True).count(),
            'onayli_adli_sicil': SicilBelgesi.objects.filter(onay_durumu=True).count(),
        },
        'ilceler': ilce_ozet,
        'zaman': timezone.now().isoformat(),
    })


@require_GET
def api_openapi_schema(request):
    """Standart OpenAPI 3.0.3 JSON şeması (Swagger / Postman uyumlu)."""
    base = request.build_absolute_uri('/').rstrip('/')
    schema = {
        'openapi': '3.0.3',
        'info': {
            'title': 'KampüsEvim REST API',
            'version': '1.0.0',
            'description': "Samsun'daki üniversite öğrencileri için güvenli ev arkadaşı platformu resmi REST & GeoJSON API servisi.",
        },
        'servers': [{'url': base, 'description': 'Aktif KampüsEvim Sunucusu'}],
        'paths': {
            '/api/v1/health/': {
                'get': {
                    'summary': 'Sistem & Dinamik Ağ (DHCP) Sağlık Kontrolü',
                    'responses': {'200': {'description': 'Sistem ve veritabanı sağlıklı'}},
                }
            },
            '/api/v1/ilanlar/': {
                'get': {
                    'summary': 'Yayındaki İlanları Listele ve Filtrele',
                    'parameters': [
                        {'name': 'ilce', 'in': 'query', 'schema': {'type': 'string'}, 'description': 'Örn: Atakum, İlkadım, Canik'},
                        {'name': 'max_fiyat', 'in': 'query', 'schema': {'type': 'integer'}, 'description': 'Maksimum aylık kira (TL)'},
                        {'name': 'oda_sayisi', 'in': 'query', 'schema': {'type': 'string'}, 'description': 'Örn: 2+1, 3+1'},
                        {'name': 'esyali', 'in': 'query', 'schema': {'type': 'boolean'}},
                        {'name': 'faturalar_dahil', 'in': 'query', 'schema': {'type': 'boolean'}},
                        {'name': 'q', 'in': 'query', 'schema': {'type': 'string'}, 'description': 'Serbest kelime araması'},
                        {'name': 'sayfa', 'in': 'query', 'schema': {'type': 'integer', 'default': 1}},
                    ],
                    'responses': {'200': {'description': 'Sayfalanmış ilan JSON listesi'}},
                }
            },
            '/api/v1/ilanlar/{id}/': {
                'get': {
                    'summary': 'Tek İlan Detayı',
                    'parameters': [{'name': 'id', 'in': 'path', 'required': True, 'schema': {'type': 'integer'}}],
                    'responses': {'200': {'description': 'İlan detayı, galeri, konum ve sorular'}},
                }
            },
            '/api/v1/harita/': {
                'get': {
                    'summary': 'Samsun İlanları GeoJSON Harita Akışı',
                    'responses': {'200': {'description': 'RFC 7946 GeoJSON FeatureCollection'}},
                }
            },
            '/api/v1/istatistikler/': {
                'get': {
                    'summary': 'Canlı Platform & İlçe Kira İstatistikleri',
                    'responses': {'200': {'description': 'Canlı özet sayılar ve ilçe ortalamaları'}},
                }
            },
        },
    }
    return _api_json(schema)


@require_GET
def api_dokumantasyon(request):
    """Hoca ve geliştiriciler için etkileşimli canlı REST API test & dokümantasyon sayfası."""
    ornek_ilan = _yayindaki_ilanlar().order_by('-olusturulma_tarihi').first()
    return render(request, 'core/api_docs.html', {
        'base_url': request.build_absolute_uri('/').rstrip('/'),
        'ornek_ilan_id': ornek_ilan.id if ornek_ilan else 1,
    })
