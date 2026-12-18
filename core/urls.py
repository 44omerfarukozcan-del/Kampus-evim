from django.http import HttpResponse
from django.urls import path
from django.contrib.auth import views as auth_views
from . import views, admin_views, api_views

urlpatterns = [
    path('gizlilik-politikasi/', views.gizlilik_politikasi, name='gizlilik_politikasi'),
    path('cocuk-guvenligi/', views.cocuk_guvenligi, name='cocuk_guvenligi'),
    # ---- TEMEL SAYFALAR ----
    path('', views.ana_sayfa, name='ana_sayfa'),
    path('giris/', views.giris_yap, name='giris_yap'),
    path('kayit/', views.kayit_ol, name='kayit_ol'),
    path('eposta-dogrula/', views.eposta_dogrula, name='eposta_dogrula'),
    path('telefon-dogrula/', views.telefon_dogrula, name='telefon_dogrula'),
    path('cikis/', views.cikis_yap, name='cikis_yap'),

    # ---- PROFİL, BAŞVURU DURUMU & KORUMALI BELGELER ----
    path('profil/', views.profil_sayfasi, name='profil'),
    path('hesap-sil/', views.hesap_sil, name='hesap_sil'),
    path('basvuru-durumu/', views.basvuru_durumu, name='basvuru_durumu'),
    path('ogrenci-belgesi-yukle/', views.ogrenci_belgesi_yukle, name='ogrenci_belgesi_yukle'),
    path('belge-yukle/', views.belge_yukle, name='belge_yukle'),
    path('belge-indir/<str:tur>/<int:pk>/', admin_views.korumali_belge_goruntule, name='korumali_belge_goruntule'),

    # ---- ÖZEL YÖNETİCİ PANELİ & 2FA ----
    path('yonetim/', admin_views.yonetim_dashboard, name='yonetim_dashboard'),
    path('yonetim/2fa/', admin_views.yonetim_2fa, name='yonetim_2fa'),
    path('yonetim/belge/<str:tur>/<int:pk>/', admin_views.yonetim_belge_karar, name='yonetim_belge_karar'),
    path('yonetim/kullanici/<int:pk>/', admin_views.yonetim_kullanici_islem, name='yonetim_kullanici_islem'),
    path('yonetim/ilan/<int:pk>/', admin_views.yonetim_ilan_islem, name='yonetim_ilan_islem'),
    path('yonetim/itiraz/<int:pk>/', admin_views.yonetim_itiraz_karar, name='yonetim_itiraz_karar'),
    path('yonetim/sikayet/<int:pk>/', admin_views.yonetim_sikayet_coz, name='yonetim_sikayet_coz'),

    # ---- İLAN İŞLEMLERİ SAYFALARI ----
    path('ilanlar/', views.ilanlar_listesi, name='ilanlar'),
    path('ilan-ekle/', views.ilan_ekle, name='ilan_ekle'),
    path('ilan-detay/<int:id>/', views.ilan_detay, name='ilan_detay'),
    path('ilan-duzenle/<int:id>/', views.ilan_duzenle, name='ilan_duzenle'),
    path('ilan-durum/<int:id>/', views.ilan_durum_degistir, name='ilan_durum_degistir'),
    path('ilan-yenile/<int:id>/', views.ilan_yenile, name='ilan_yenile'),
    path('ilan-sil/<int:id>/', views.ilan_sil, name='ilan_sil'),

    # ---- FAVORİLER, ŞİKAYET & ENGELLEME ----
    path('favorilerim/', views.favorilerim, name='favorilerim'),
    path('favori-toggle/<int:ilan_id>/', views.favori_toggle, name='favori_toggle'),
    path('sikayet-et/', views.sikayet_et, name='sikayet_et'),
    path('engelle/<int:kullanici_id>/', views.kullanici_engelle, name='kullanici_engelle'),

    # ---- PWA (iPHONE & ANDROID UYGULAMA KURULUMU), TWA & GOOGLE SEO ----
    path('manifest.json', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_sw'),
    path('.well-known/assetlinks.json', views.android_assetlinks, name='android_assetlinks'),
    path('robots.txt', views.robots_txt, name='robots_txt'),
    path('sitemap.xml', views.sitemap_xml, name='sitemap_xml'),
    path(
        'google95c2aa29a42083d0.html',
        lambda r: HttpResponse(
            'google-site-verification: google95c2aa29a42083d0.html',
            content_type='text/html; charset=utf-8',
        ),
        name='google_site_verification',
    ),

    # ---- GENEL REST API v1, GEOJSON & ETKİLEŞİMLİ DOKÜMANTASYON ----
    path('api/docs/', api_views.api_dokumantasyon, name='api_docs'),
    path('api/v1/openapi.json', api_views.api_openapi_schema, name='api_openapi_schema'),
    path('api/v1/health/', api_views.api_health, name='api_health'),
    path('api/v1/ilanlar/', api_views.api_ilanlar_listesi, name='api_ilanlar_listesi'),
    path('api/v1/ilanlar/<int:id>/', api_views.api_ilan_detay, name='api_ilan_detay'),
    path('api/v1/harita/', api_views.api_harita_geojson, name='api_harita_geojson'),
    path('api/v1/istatistikler/', api_views.api_istatistikler, name='api_istatistikler'),

    # ---- YAPAY ZEKA (KAMPÜSAİ) API UÇLARI ----
    path('api/ai/sohbet/', views.ai_sohbet_api, name='ai_sohbet_api'),
    path('api/ai/ilan-metni/', views.ai_ilan_metni_api, name='ai_ilan_metni_api'),
    path('api/ai/konum-bul/', views.ai_konum_bul_api, name='ai_konum_bul_api'),

    # ---- DM (ÖZEL MESAJLAŞMA) SAYFALARI ----
    path('mesajlar/', views.mesajlar_kutusu, name='mesajlar_kutusu'),
    path('mesajlar/<int:kullanici_id>/', views.sohbet_detay, name='sohbet_detay'),

    # ---- ŞİFRE SIFIRLAMA SAYFALARI ----
    path('sifre-sifirla/', views.GuvenliPasswordResetView.as_view(), name='password_reset'),
    path('sifre-sifirla/basarili/', auth_views.PasswordResetDoneView.as_view(
        template_name='core/sifre_sifirla_basarili.html'
    ), name='password_reset_done'),
    path('sifre-sifirla-onay/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='core/sifre_sifirla_onay.html'
    ), name='password_reset_confirm'),
    path('sifre-sifirla-tamamlandi/', auth_views.PasswordResetCompleteView.as_view(
        template_name='core/sifre_sifirla_tamam.html'
    ), name='password_reset_complete'),
]
