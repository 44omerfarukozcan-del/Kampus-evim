from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('gizlilik-politikasi/', views.gizlilik_politikasi, name='gizlilik_politikasi'),
    # ---- TEMEL SAYFALAR ----
    path('', views.ana_sayfa, name='ana_sayfa'),
    path('giris/', views.giris_yap, name='giris_yap'),
    path('kayit/', views.kayit_ol, name='kayit_ol'),
    path('eposta-dogrula/', views.eposta_dogrula, name='eposta_dogrula'),
    path('cikis/', views.cikis_yap, name='cikis_yap'),

    # ---- PROFİL VE BELGE YÜKLEME ----
    path('profil/', views.profil_sayfasi, name='profil'),
    path('belge-yukle/', views.belge_yukle, name='belge_yukle'),

    # ---- İLAN İŞLEMLERİ SAYFALARI ----
    path('ilanlar/', views.ilanlar_listesi, name='ilanlar'),
    path('ilan-ekle/', views.ilan_ekle, name='ilan_ekle'),
    path('ilan-detay/<int:id>/', views.ilan_detay, name='ilan_detay'),
    path('ilan-duzenle/<int:id>/', views.ilan_duzenle, name='ilan_duzenle'),
    path('ilan-durum/<int:id>/', views.ilan_durum_degistir, name='ilan_durum_degistir'),
    path('ilan-sil/<int:id>/', views.ilan_sil, name='ilan_sil'),

    # ---- FAVORİLER VE ŞİKAYET/MODERASYON ----
    path('favorilerim/', views.favorilerim, name='favorilerim'),
    path('favori-toggle/<int:ilan_id>/', views.favori_toggle, name='favori_toggle'),
    path('sikayet-et/', views.sikayet_et, name='sikayet_et'),

    # ---- PWA (iPHONE & ANDROID UYGULAMA KURULUMU) ----
    path('manifest.json', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_sw'),

    # ---- YAPAY ZEKA (KAMPÜSAİ) API UÇLARI ----
    path('api/ai/sohbet/', views.ai_sohbet_api, name='ai_sohbet_api'),
    path('api/ai/ilan-metni/', views.ai_ilan_metni_api, name='ai_ilan_metni_api'),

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
