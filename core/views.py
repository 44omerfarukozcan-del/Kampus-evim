import json
import random
import re
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db.models import Q, Count
from django.http import JsonResponse, Http404, HttpResponse
from django.utils import timezone
from django.urls import reverse

from .models import (
    Kullanici, Ilan, IlanFotograf, OgrenciBelgesi, SicilBelgesi,
    KullaniciProfili, IlanSoru, Mesaj, Engelleme, Favori, Sikayet, Itiraz
)
from .forms import (
    KullaniciKayitFormu, OgrenciBelgesiForm, SicilBelgesiForm,
    ProfilGuncellemeFormu, IlanForm, IlanSoruForm, MesajForm,
    SikayetForm, ItirazForm
)
from .emails import (
    yeni_mesaj_maili_gonder, yeni_soru_maili_gonder,
    soru_cevap_maili_gonder, dogrulama_kodu_maili_gonder,
    basvuru_durumu_maili_gonder
)
from .ai_engine import ai_sohbet_yanitla, ai_ilan_metni_uret, ai_uyum_ozeti_uret, ai_konum_bul
from .security import (
    gorsel_magic_dogrula, dosya_sha256_hesapla,
    giris_engelli_mi, giris_hata_kaydet, giris_hata_temizle
)
from .verification import (
    whatsapp_otp_gonder, whatsapp_otp_dogrula,
    ogrenci_belgesi_analiz_et, sicil_belgesi_analiz_et,
    hesap_durumu_guncelle, ilan_risk_analizi_yap, mesaj_guvenlik_kontrolu,
    dis_iletisim_ihlali_tespit_et, tam_onayli_ogrenci_mi, telefon_normalize
)

# --- YARDIMCI: İLÇE VARSAYILAN HARİTA KOORDİNATLARI (SAMSUN) ---
ILCE_KOORDINATLARI = {
    'Atakum': (41.3315, 36.2650),
    'İlkadım': (41.2867, 36.3300),
    'Canik': (41.2735, 36.3655),
    '19 Mayıs (Ballıca)': (41.4882, 36.0775),
    'Tekkeköy': (41.2140, 36.4580),
    'Diğer': (41.2928, 36.3313),
}


def _yayindaki_ilanlar_qs():
    """Sadece aktif, yönetici onaylı ve süresi dolmamış ilanları döner."""
    simdi = timezone.now()
    return Ilan.objects.filter(
        is_active=True,
        yayin_durumu='Yayında',
    ).filter(
        Q(son_yayin_tarihi__isnull=True) | Q(son_yayin_tarihi__gte=simdi)
    )


def _kullanici_favori_idleri(user):
    if user.is_authenticated:
        return set(Favori.objects.filter(kullanici=user).values_list('ilan_id', flat=True))
    return set()


def _profil_getir(user):
    try:
        return user.profil
    except KullaniciProfili.DoesNotExist:
        profil, _ = KullaniciProfili.objects.get_or_create(kullanici=user)
        return profil


# --- ANA SAYFA (CANLI İSTATİSTİKLER & VİTRİN İLANLARI) ---
def ana_sayfa(request):
    son_ilanlar = list(
        _yayindaki_ilanlar_qs()
        .select_related('kullanici', 'kullanici__profil')
        .prefetch_related('ek_fotograflar')
        .order_by('-olusturulma_tarihi')[:6]
    )

    kullanici_profili = _profil_getir(request.user) if request.user.is_authenticated else None

    for ilan in son_ilanlar:
        ilan_sahibi_profili = _profil_getir(ilan.kullanici)
        ilan.sahip_profili = ilan_sahibi_profili
        if kullanici_profili:
            if ilan.kullanici != request.user:
                ilan.eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili, ilan=ilan)
            else:
                ilan.eslesme_puani = 100

    istatistikler = cache.get('ke_ana_sayfa_istatistik')
    if istatistikler is None:
        istatistikler = {
            'toplam_ogrenci': Kullanici.objects.filter(is_active=True).count(),
            'onayli_sicil': SicilBelgesi.objects.filter(onay_durumu=True).count(),
            'aktif_ilan': _yayindaki_ilanlar_qs().count(),
            'toplam_etkilesim': IlanSoru.objects.count() + Mesaj.objects.count(),
        }
        cache.set('ke_ana_sayfa_istatistik', istatistikler, 60)

    return render(request, 'core/ana_sayfa.html', {
        'son_ilanlar': son_ilanlar,
        'istatistikler': istatistikler,
        'favori_ilan_idleri': _kullanici_favori_idleri(request.user),
        'ilce_secenekleri': Ilan.ILCE_SECENEKLERI,
    })


# --- TÜM İLANLAR (GELİŞMİŞ FİLTRE + HARİTA GÖRÜNÜMÜ) ---
def ilanlar_listesi(request):
    aktif_ilanlar = (
        _yayindaki_ilanlar_qs()
        .select_related('kullanici', 'kullanici__profil')
        .prefetch_related('ek_fotograflar')
        .order_by('-olusturulma_tarihi')
    )

    arama_kelimesi = request.GET.get('q', '').strip()
    ilan_turu = request.GET.get('ilan_turu', '').strip()
    ilce = request.GET.get('ilce', '').strip()
    kampus = request.GET.get('kampus', '').strip()
    max_fiyat = request.GET.get('max_fiyat', '').strip()
    sigara = request.GET.get('sigara', '').strip()
    evcil_hayvan = request.GET.get('evcil_hayvan', '').strip()
    uyku_duzeni = request.GET.get('uyku_duzeni', '').strip()
    temizlik = request.GET.get('temizlik', '').strip()
    misafir = request.GET.get('misafir', '').strip()
    sadece_esyali = request.GET.get('esyali', '').strip()
    siralama = request.GET.get('siralama', '').strip()

    if arama_kelimesi:
        aktif_ilanlar = aktif_ilanlar.filter(
            Q(baslik__icontains=arama_kelimesi) |
            Q(aciklama__icontains=arama_kelimesi) |
            Q(ilce__icontains=arama_kelimesi) |
            Q(mahalle__icontains=arama_kelimesi) |
            Q(kampus_yakinligi__icontains=arama_kelimesi)
        )
    if ilan_turu:
        aktif_ilanlar = aktif_ilanlar.filter(ilan_turu=ilan_turu)
    if ilce:
        aktif_ilanlar = aktif_ilanlar.filter(ilce=ilce)
    if kampus:
        aktif_ilanlar = aktif_ilanlar.filter(kampus_yakinligi=kampus)
    if max_fiyat:
        try:
            aktif_ilanlar = aktif_ilanlar.filter(fiyat__lte=float(max_fiyat))
        except ValueError:
            pass
    if sigara:
        aktif_ilanlar = aktif_ilanlar.filter(kullanici__profil__sigara_kullanimi=sigara)
    if evcil_hayvan:
        aktif_ilanlar = aktif_ilanlar.filter(kullanici__profil__evcil_hayvan=evcil_hayvan)
    if uyku_duzeni:
        aktif_ilanlar = aktif_ilanlar.filter(kullanici__profil__uyku_duzeni=uyku_duzeni)
    if temizlik:
        aktif_ilanlar = aktif_ilanlar.filter(kullanici__profil__temizlik_aliskanligi=temizlik)
    if misafir:
        aktif_ilanlar = aktif_ilanlar.filter(kullanici__profil__misafir_tercihi=misafir)
    if sadece_esyali == '1':
        aktif_ilanlar = aktif_ilanlar.filter(esya_durumu=True)

    if siralama == 'fiyat_artan':
        aktif_ilanlar = aktif_ilanlar.order_by('fiyat')
    elif siralama == 'fiyat_azalan':
        aktif_ilanlar = aktif_ilanlar.order_by('-fiyat')

    ilan_listesi = list(aktif_ilanlar)
    uye_mi = tam_onayli_ogrenci_mi(request.user)
    kullanici_profili = _profil_getir(request.user) if uye_mi else None

    harita_verisi = []
    for ilan in ilan_listesi:
        ilan_sahibi_profili = _profil_getir(ilan.kullanici)
        ilan.sahip_profili = ilan_sahibi_profili if uye_mi else None
        if kullanici_profili:
            if ilan.kullanici != request.user:
                ilan.eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili, ilan=ilan)
            else:
                ilan.eslesme_puani = 100

        if uye_mi:
            lat = ilan.enlem
            lng = ilan.boylam
            if lat is None or lng is None:
                lat, lng = ILCE_KOORDINATLARI.get(ilan.ilce, (41.2928, 36.3313))
            mahalle_goster = ilan.mahalle or ''
        else:
            # Hibrit gizlilik: üye olmayan ziyaretçilere gerçek bina/sokak koordinatı sızdırılmaz
            merkez_lat, merkez_lng = ILCE_KOORDINATLARI.get(ilan.ilce, (41.2928, 36.3313))
            ofset_lat = (((ilan.id * 37) % 11) - 5) * 0.0016
            ofset_lng = (((ilan.id * 53) % 11) - 5) * 0.0020
            lat = round(merkez_lat + ofset_lat, 4)
            lng = round(merkez_lng + ofset_lng, 4)
            mahalle_goster = ''

        harita_verisi.append({
            'id': ilan.id,
            'baslik': ilan.baslik,
            'ilce': ilan.ilce,
            'mahalle': mahalle_goster,
            'kampus': ilan.kampus_yakinligi,
            'ilan_turu': ilan.ilan_turu,
            'oda_sayisi': ilan.oda_sayisi,
            'fiyat': int(ilan.fiyat),
            'url': reverse('ilan_detay', args=[ilan.id]),
            'resim': ilan.ilan_resmi.url if ilan.ilan_resmi else '',
            'lat': lat,
            'lng': lng,
            'konum_gizli': not uye_mi,
        })

    if siralama == 'uyum' and uye_mi:
        ilan_listesi.sort(key=lambda x: getattr(x, 'eslesme_puani', 0) or 0, reverse=True)

    toplam_ilan_sayisi = len(ilan_listesi)
    sayfalayici = Paginator(ilan_listesi, 18)
    sayfa_obj = sayfalayici.get_page(request.GET.get('sayfa') or 1)
    sorgu_kopya = request.GET.copy()
    sorgu_kopya.pop('sayfa', None)

    return render(request, 'core/ilanlar.html', {
        'ilanlar': sayfa_obj.object_list,
        'sayfa_obj': sayfa_obj,
        'toplam_ilan_sayisi': toplam_ilan_sayisi,
        'sayfa_sorgu': sorgu_kopya.urlencode(),
        'favori_ilan_idleri': _kullanici_favori_idleri(request.user),
        'ilce_secenekleri': Ilan.ILCE_SECENEKLERI,
        'kampus_secenekleri': Ilan.KAMPUS_SECENEKLERI,
        'harita_verisi_json': json.dumps(harita_verisi[:200], ensure_ascii=False),
        'konum_gizli': not uye_mi,
    })


# --- KAYIT VE ZORUNLU BELGE + E-POSTA DOĞRULAMA ---
@never_cache
@ensure_csrf_cookie
def kayit_ol(request):
    if request.method == 'POST':
        form = KullaniciKayitFormu(request.POST, request.FILES)
        if form.is_valid():
            kullanici = form.save(commit=False)
            kullanici.is_active = True
            kod = str(random.randint(100000, 999999))
            kullanici.dogrulama_kodu = kod
            kullanici.hesap_durumu = 'E-posta bekleniyor'
            girilen_tel = telefon_normalize(form.cleaned_data.get('telefon_numarasi', ''))
            if girilen_tel:
                kullanici.telefon_numarasi_dogrulama = girilen_tel
            kullanici.save()

            profil, _ = KullaniciProfili.objects.get_or_create(kullanici=kullanici)
            if girilen_tel and not profil.telefon_numarasi:
                profil.telefon_numarasi = girilen_tel
                profil.telefon_gizli = True
                profil.save(update_fields=['telefon_numarasi', 'telefon_gizli'])

            # Kayıt anında zorunlu Güncel Öğrenci Belgesi (PDF) kaydı & AI doğrulaması
            ogrenci_dosya = request.FILES['ogrenci_belgesi']
            ogrenci_dosya.seek(0)
            ogrenci_bayt = ogrenci_dosya.read()
            ogrenci_dosya.seek(0)
            ogrenci_belge = OgrenciBelgesi.objects.create(
                kullanici=kullanici,
                dosya=ogrenci_dosya,
                icerik_temizlendi=False,
            )
            ogrenci_belgesi_analiz_et(ogrenci_belge, ogrenci_bayt, request=request)

            # Kayıt anında zorunlu Adli Sicil Belgesi (PDF) kaydı & AI doğrulaması
            sicil_dosya = request.FILES['sicil_belgesi']
            sicil_dosya.seek(0)
            sicil_bayt = sicil_dosya.read()
            sicil_dosya.seek(0)
            sicil_belge = SicilBelgesi.objects.create(
                kullanici=kullanici,
                private_dosya=sicil_dosya,
                icerik_temizlendi=False,
            )
            sicil_belgesi_analiz_et(sicil_belge, sicil_bayt, request=request)

            mail_gitti = dogrulama_kodu_maili_gonder(request, kullanici, kod)

            if mail_gitti:
                request.session['dogrulanacak_kullanici_id'] = kullanici.id
                messages.info(request, "📧 Öğrenci ve adli sicil belgeleriniz alındı! Şimdi üniversite e-postanıza gelen 6 haneli kodu girin.")
                return redirect('eposta_dogrula')
            else:
                kullanici.eposta_dogrulandi = True
                kullanici.save(update_fields=['eposta_dogrulandi'])
                hesap_durumu_guncelle(kullanici, request=request, bildirim_gonder=False)
                login(request, kullanici, backend='django.contrib.auth.backends.ModelBackend')
                messages.success(request, "🎉 Hesabınız oluşturuldu ve belgeleriniz yapay zekâ incelemesine alındı!")
                return redirect('basvuru_durumu')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"⚠️ {error}")
    else:
        form = KullaniciKayitFormu()
    return render(request, 'core/kayit_ol.html', {'form': form})


@never_cache
def eposta_dogrula(request):
    kullanici_id = request.session.get('dogrulanacak_kullanici_id')
    if not kullanici_id:
        return redirect('kayit_ol')

    kullanici = get_object_or_404(Kullanici, id=kullanici_id)
    kod_cache_key = f"ke_eposta_kodlar_{kullanici.id}"

    if request.method == 'POST':
        if 'kodu_tekrar_gonder' in request.POST:
            yeni_kod = str(random.randint(100000, 999999))
            eski_kod = kullanici.dogrulama_kodu
            kullanici.dogrulama_kodu = yeni_kod
            kullanici.save(update_fields=['dogrulama_kodu'])
            gecerli = list(cache.get(kod_cache_key) or [])
            for k in (eski_kod, yeni_kod):
                if k and k not in gecerli:
                    gecerli.append(k)
            cache.set(kod_cache_key, gecerli[-3:], 60 * 15)
            if dogrulama_kodu_maili_gonder(request, kullanici, yeni_kod):
                messages.info(request, "📧 Yeni 6 haneli doğrulama kodu e-postanıza gönderildi.")
            else:
                messages.warning(request, "⚠️ E-posta şu an gönderilemedi, lütfen biraz sonra tekrar deneyin.")
            return redirect('eposta_dogrula')

        kullanici.refresh_from_db(fields=['dogrulama_kodu'])
        girilen_kod = re.sub(r'\D', '', request.POST.get('kod') or '')
        gecerli_kodlar = set(cache.get(kod_cache_key) or [])
        if kullanici.dogrulama_kodu:
            gecerli_kodlar.add(kullanici.dogrulama_kodu)
        if len(girilen_kod) == 6 and girilen_kod in gecerli_kodlar:
            kullanici.is_active = True
            kullanici.eposta_dogrulandi = True
            kullanici.dogrulama_kodu = ''
            kullanici.save(update_fields=['is_active', 'eposta_dogrulandi', 'dogrulama_kodu'])
            cache.delete(kod_cache_key)
            hesap_durumu_guncelle(kullanici, request=request, bildirim_gonder=False)
            request.session.pop('dogrulanacak_kullanici_id', None)
            login(request, kullanici, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, "🎉 E-postanız doğrulandı! Sıradaki adım: Öğrenci belgesi ve adli sicil doğrulaması.")
            return redirect('basvuru_durumu')
        else:
            messages.error(request, "⚠️ Hatalı kod girdiniz! Lütfen e-postanızdaki 6 haneli kodu kontrol edip tekrar deneyin.")

    return render(request, 'core/eposta_dogrula.html', {'email': kullanici.email})


# --- WHATSAPP 6 HANELİ OTP DOĞRULAMA (YAKINDA AKTİF) ---
@login_required(login_url='/giris/')
def telefon_dogrula(request):
    aktif = getattr(settings, 'WHATSAPP_OTP_ACTIVE', False)
    test_kodu = None
    if aktif and request.method == 'POST':
        if 'kod_gonder' in request.POST:
            tel = request.POST.get('telefon', '').strip() or request.user.telefon_numarasi_dogrulama
            ok, msg, kanal, kod = whatsapp_otp_gonder(request.user, tel, request=request)
            if ok:
                messages.info(request, msg)
                test_kodu = kod
            else:
                messages.error(request, f"⚠️ {msg}")
        elif 'kodu_dogrula' in request.POST:
            girilen = request.POST.get('kod', '').strip()
            ok, msg = whatsapp_otp_dogrula(request.user, girilen, request=request)
            if ok:
                messages.success(request, msg)
                return redirect('basvuru_durumu')
            messages.error(request, msg)

    kalan_sn = 0
    if aktif and request.user.whatsapp_kod_son_tarih and request.user.whatsapp_kod:
        kalan_sn = max(0, int((request.user.whatsapp_kod_son_tarih - timezone.now()).total_seconds()))

    return render(request, 'core/telefon_dogrula.html', {
        'aktif': aktif,
        'telefon': request.user.telefon_numarasi_dogrulama or _profil_getir(request.user).telefon_numarasi or '',
        'kalan_sn': kalan_sn,
        'test_kodu': test_kodu,
    })


# --- ÖĞRENCİ BELGESİ YÜKLEME & AI/PDF DOĞRULAMA ---
@login_required(login_url='/giris/')
def ogrenci_belgesi_yukle(request):
    mevcut = OgrenciBelgesi.objects.filter(kullanici=request.user).first()
    if request.method == 'POST':
        form = OgrenciBelgesiForm(request.POST, request.FILES, instance=mevcut)
        if form.is_valid():
            dosya = request.FILES['dosya']
            dosya.seek(0)
            ham_bayt = dosya.read()
            dosya.seek(0)

            belge = form.save(commit=False)
            belge.kullanici = request.user
            belge.icerik_temizlendi = False
            belge.save()

            ogrenci_belgesi_analiz_et(belge, ham_bayt, request=request)
            if belge.onay_durumu:
                messages.success(request, "✅ Öğrenci belgeniz doğrulandı ve otomatik onaylandı!")
            else:
                messages.info(request, "📋 Öğrenci belgeniz korumalı alana yüklendi, OCR/AI ön incelemesi yapıldı ve yönetici onay kuyruğuna aktarıldı.")
            return redirect('basvuru_durumu')
        else:
            for _, errs in form.errors.items():
                for err in errs:
                    messages.error(request, f"⚠️ {err}")
    else:
        form = OgrenciBelgesiForm(instance=mevcut)
    return render(request, 'core/ogrenci_belgesi_yukle.html', {'form': form, 'mevcut_belge': mevcut})


# --- BAŞVURU DURUMU PANELİ & İTİRAZ SİSTEMİ ---
@login_required(login_url='/giris/')
def basvuru_durumu(request):
    if request.method == 'POST' and 'itiraz_gonder' in request.POST:
        itiraz_form = ItirazForm(request.POST)
        if itiraz_form.is_valid():
            it = itiraz_form.save(commit=False)
            it.kullanici = request.user
            it.save()
            messages.success(request, "🛡️ İtirazınız alındı. Yönetici ekibimiz insan incelemesiyle değerlendirip size e-posta gönderecektir.")
            return redirect('basvuru_durumu')
    else:
        itiraz_form = ItirazForm()

    ogrenci_belgesi = OgrenciBelgesi.objects.filter(kullanici=request.user).first()
    sicil_belgesi = SicilBelgesi.objects.filter(kullanici=request.user).first()
    itirazlar = Itiraz.objects.filter(kullanici=request.user).order_by('-tarih')[:10]

    whatsapp_aktif = getattr(settings, 'WHATSAPP_OTP_ACTIVE', False)
    adimlar = [
        {
            'no': 1, 'baslik': '.edu.tr E-Posta Doğrulaması',
            'tamam': request.user.eposta_dogrulandi,
            'yakinda': False,
            'durum': 'Doğrulandı' if request.user.eposta_dogrulandi else 'Bekleniyor',
            'url': reverse('eposta_dogrula') if not request.user.eposta_dogrulandi else '',
            'buton': 'E-postayı Doğrula',
        },
        {
            'no': 2, 'baslik': 'Güncel e-Devlet Öğrenci Belgesi (PDF)',
            'tamam': bool(ogrenci_belgesi and ogrenci_belgesi.onay_durumu),
            'yakinda': False,
            'durum': ogrenci_belgesi.durum if ogrenci_belgesi else 'Yüklenmedi',
            'url': reverse('ogrenci_belgesi_yukle'),
            'buton': 'Belge Yükle / Güncelle',
        },
        {
            'no': 3, 'baslik': 'Adli Sicil & Arşiv Kaydı Belgesi (PDF)',
            'tamam': bool(sicil_belgesi and sicil_belgesi.onay_durumu),
            'yakinda': False,
            'durum': sicil_belgesi.durum if sicil_belgesi else 'Yüklenmedi',
            'url': reverse('belge_yukle'),
            'buton': 'Sicil Yükle / Güncelle',
        },
        {
            'no': 4, 'baslik': 'WhatsApp / SMS Telefon Doğrulaması',
            'tamam': request.user.telefon_dogrulandi if whatsapp_aktif else False,
            'yakinda': not whatsapp_aktif,
            'durum': ('Doğrulandı' if request.user.telefon_dogrulandi else 'Bekleniyor') if whatsapp_aktif else 'Yakında Aktif Olacak',
            'url': reverse('telefon_dogrula') if whatsapp_aktif else '',
            'buton': 'Telefonu Doğrula' if not request.user.telefon_dogrulandi else 'Güncelle',
            'aciklama': '' if whatsapp_aktif else 'Kurumsal hat entegrasyonu sonrası ilerleyen sürümde aktif edilecektir. Şu an hesap onayı için zorunlu değildir.',
        },
    ]

    return render(request, 'core/basvuru_durumu.html', {
        'adimlar': adimlar,
        'ogrenci_belgesi': ogrenci_belgesi,
        'sicil_belgesi': sicil_belgesi,
        'itiraz_form': itiraz_form,
        'itirazlar': itirazlar,
    })


# --- GİRİŞ VE ÇIKIŞ (BRUTE-FORCE KORUMALI & DOĞRULAMA KONTROLLÜ) ---
@never_cache
@ensure_csrf_cookie
def giris_yap(request):
    if request.method == 'POST':
        girilen_bilgi = request.POST.get('username', '').strip()
        sifre = request.POST.get('password', '').strip()

        engelli, kalan_sn = giris_engelli_mi(request, girilen_bilgi)
        if engelli:
            dakika = max(1, (kalan_sn + 59) // 60)
            messages.error(request, f"🔒 Çok fazla hatalı giriş denemesi! Güvenlik nedeniyle yaklaşık {dakika} dakika sonra tekrar deneyin.")
            return render(request, 'core/giris_yap.html', {'form': AuthenticationForm()})

        kullanici = Kullanici.objects.filter(
            Q(username__iexact=girilen_bilgi) | Q(email__iexact=girilen_bilgi)
        ).first()

        if kullanici:
            if not kullanici.is_active or kullanici.hesap_durumu == 'Askıya alındı':
                messages.error(request, "⚠️ Bu hesap yönetici tarafından askıya alınmış veya kapatılmıştır. Destek hattı ile iletişime geçin.")
            elif kullanici.check_password(sifre):
                giris_hata_temizle(request, girilen_bilgi)
                if not kullanici.eposta_dogrulandi and kullanici.dogrulama_kodu:
                    request.session['dogrulanacak_kullanici_id'] = kullanici.id
                    messages.warning(request, "📧 Giriş yapmadan önce üniversite e-postanıza gönderilen 6 haneli doğrulama kodunu girmelisiniz.")
                    return redirect('eposta_dogrula')
                login(request, kullanici, backend='django.contrib.auth.backends.ModelBackend')
                next_url = request.POST.get('next') or request.GET.get('next')
                if next_url and next_url.startswith('/') and not next_url.startswith('//'):
                    return redirect(next_url)
                return redirect('ana_sayfa')
            else:
                deneme = giris_hata_kaydet(request, girilen_bilgi)
                kalan = max(0, 5 - deneme)
                messages.error(request, f"⚠️ Girdiğiniz şifre hatalı! (Kalan deneme hakkı: {kalan})")
        else:
            giris_hata_kaydet(request, girilen_bilgi)
            messages.error(request, "⚠️ Bu kullanıcı adı veya e-posta ile kayıtlı bir hesap bulunamadı!")

    form = AuthenticationForm()
    return render(request, 'core/giris_yap.html', {'form': form})


def cikis_yap(request):
    request.session.pop('ke_admin_2fa_ok', None)
    logout(request)
    messages.info(request, "👋 Güvenli çıkış yapıldı.")
    return redirect('ana_sayfa')


# --- PROFİL VE ADLİ SİCİL BELGE YÜKLEME (KORUMALI DEPOLAMA + AI/PDF ANALİZ) ---
@login_required(login_url='/giris/')
def belge_yukle(request):
    mevcut_belge = SicilBelgesi.objects.filter(kullanici=request.user).first()
    if request.method == 'POST':
        form = SicilBelgesiForm(request.POST, request.FILES, instance=mevcut_belge)
        if form.is_valid():
            dosya = request.FILES['dosya']
            dosya.seek(0)
            ham_bayt = dosya.read()
            dosya.seek(0)

            belge = mevcut_belge or SicilBelgesi(kullanici=request.user)
            belge.kullanici = request.user
            belge.private_dosya = dosya
            belge.dosya = None  # Hassas belge herkese açık /media/ içine yazılmaz
            belge.onay_durumu = False
            belge.icerik_temizlendi = False
            belge.save()

            sicil_belgesi_analiz_et(belge, ham_bayt, request=request)
            if belge.onay_durumu:
                messages.success(request, "✅ Adli sicil belgeniz doğrulandı ve otomatik onaylandı!")
            else:
                messages.success(request, "✅ Adli sicil belgeniz korumalı alana yüklendi. Adli sicil ve arşiv kayıtları ayrı değerlendirilerek yönetici incelemesine aktarıldı.")
            return redirect('basvuru_durumu')
    else:
        form = SicilBelgesiForm(instance=mevcut_belge)
    return render(request, 'core/belge_yukle.html', {'form': form, 'mevcut_belge': mevcut_belge})


@login_required(login_url='/giris/')
def profil_sayfasi(request):
    profil, _ = KullaniciProfili.objects.get_or_create(kullanici=request.user)
    kullanici_ilanlari = Ilan.objects.filter(kullanici=request.user).order_by('-olusturulma_tarihi')
    favori_ilanlar = Favori.objects.filter(kullanici=request.user).select_related('ilan').order_by('-eklenme_tarihi')[:6]
    engellenenler = Engelleme.objects.filter(engelleyen=request.user).select_related('engellenen')

    if request.method == 'POST':
        form = ProfilGuncellemeFormu(request.POST, request.FILES, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, "✅ Profil bilgileriniz ve eşleşme kriterleriniz güncellendi!")
            return redirect('profil')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"⚠️ {error}")
    else:
        form = ProfilGuncellemeFormu(instance=profil)

    return render(request, 'core/profil.html', {
        'form': form,
        'profil': profil,
        'ilanlar': kullanici_ilanlari,
        'favori_ilanlar': favori_ilanlar,
        'engellenenler': engellenenler,
    })


def _gecerli_gorsel_mi(dosya):
    ok, _ = gorsel_magic_dogrula(dosya, maks_mb=6)
    return ok


# --- İLAN YÖNETİMİ (YÖNETİCİ ONAY KAPISI, 30 GÜN SÜRE, MÜKERRER & RİSK ANALİZİ) ---
@login_required(login_url='/giris/')
def ilan_ekle(request):
    if not request.user.is_staff:
        try:
            if not request.user.ogrenci_belgesi.onay_durumu:
                messages.error(request, "⚠️ Güncel Öğrenci Belgeniz henüz onaylanmadı! Onaylandığında ilan verebilirsiniz.")
                return redirect('basvuru_durumu')
        except Exception:
            messages.error(request, "⚠️ İlan verebilmek için önce güncel e-Devlet Öğrenci Belgesi yüklemelisiniz!")
            return redirect('ogrenci_belgesi_yukle')

        try:
            if not request.user.sicilbelgesi.onay_durumu:
                messages.error(request, "⚠️ Adli Sicil Belgeniz henüz onaylanmadı! Onaylandığında e-posta ile bilgilendirileceksiniz.")
                return redirect('basvuru_durumu')
        except Exception:
            messages.error(request, "⚠️ İlan verebilmek için önce Adli Sicil Belgesi yüklemelisiniz!")
            return redirect('belge_yukle')

    if request.method == 'POST':
        form = IlanForm(request.POST, request.FILES)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.kullanici = request.user
            ilan.son_yayin_tarihi = timezone.now() + timedelta(days=30)
            # Yönetici onayından geçmeyen öğrenci ilanları doğrudan yayına alınmaz
            ilan.yayin_durumu = 'Yayında' if request.user.is_staff else 'Onay Bekliyor'

            if ilan.enlem is None or ilan.boylam is None:
                ilan.enlem, ilan.boylam = ILCE_KOORDINATLARI.get(ilan.ilce, (41.3315, 36.2650))

            foto_hashler = []
            if ilan.ilan_turu == 'Oda Arayan':
                ilan.ilan_resmi = None
            elif request.FILES.get('ilan_resmi'):
                kapak_hash = dosya_sha256_hesapla(request.FILES['ilan_resmi'])
                ilan.foto_hash = kapak_hash
                foto_hashler.append(kapak_hash)

            ilan.save()

            if ilan.ilan_turu != 'Oda Arayan':
                for ek_foto in request.FILES.getlist('ek_fotograflar')[:6]:
                    if _gecerli_gorsel_mi(ek_foto):
                        ek_hash = dosya_sha256_hesapla(ek_foto)
                        foto_hashler.append(ek_hash)
                        IlanFotograf.objects.create(ilan=ilan, resim=ek_foto, foto_hash=ek_hash)

            ilan_risk_analizi_yap(ilan, foto_hash_listesi=foto_hashler)
            ilan.save(update_fields=['risk_skoru', 'mukerrer_uyari', 'risk_notlari'])

            if ilan.yayin_durumu == 'Yayında':
                messages.success(request, "🎉 İlanınız başarıyla yayınlandı!")
            else:
                messages.info(request, "📋 İlanınız kaydedildi ve güvenlik taramasından geçti. Yönetici onayından sonra otomatik olarak yayına alınacaktır.")
            return redirect('ilan_detay', id=ilan.id)
    else:
        form = IlanForm()
    return render(request, 'core/ilan_ekle.html', {'form': form})


@require_POST
@login_required(login_url='/giris/')
def ilan_yenile(request, id):
    """İlan süresini 30 gün uzatır."""
    ilan = get_object_or_404(Ilan, id=id, kullanici=request.user)
    ilan.son_yayin_tarihi = timezone.now() + timedelta(days=30)
    if ilan.yayin_durumu == 'Süresi Doldu':
        ilan.yayin_durumu = 'Yayında'
    ilan.is_active = True
    ilan.save(update_fields=['son_yayin_tarihi', 'yayin_durumu', 'is_active'])
    messages.success(request, "🔄 İlanınızın yayın süresi 30 gün daha uzatıldı!")
    return redirect('profil')


def ilan_detay(request, id):
    ilan = get_object_or_404(
        Ilan.objects.select_related('kullanici', 'kullanici__profil', 'kullanici__sicilbelgesi')
        .prefetch_related('ek_fotograflar'),
        id=id,
    )
    sahip_veya_admin = request.user.is_authenticated and (request.user == ilan.kullanici or request.user.is_staff)
    if (not ilan.is_active or ilan.yayin_durumu != 'Yayında') and not sahip_veya_admin:
        raise Http404("Bu ilan henüz yayında değil veya pasife alınmış.")

    sorular = ilan.sorular.select_related('soran').all().order_by('-olusturulma_tarihi')
    ilan_sahibi_profili = _profil_getir(ilan.kullanici)

    eslesme_puani = None
    favori_mi = False
    kullanici_profili = None
    if request.user.is_authenticated:
        favori_mi = Favori.objects.filter(kullanici=request.user, ilan=ilan).exists()
        if request.user != ilan.kullanici:
            kullanici_profili = _profil_getir(request.user)
            eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili, ilan=ilan)

    tam_onayli = tam_onayli_ogrenci_mi(request.user) or (request.user.is_authenticated and request.user == ilan.kullanici)

    soru_form = IlanSoruForm()
    if request.method == 'POST' and request.user.is_authenticated:
        if 'soru_gonder' in request.POST and request.user != ilan.kullanici:
            if not tam_onayli:
                messages.warning(request, "🔒 Soru sorabilmek için hem Öğrenci Belgenizin hem de Adli Sicil Belgenizin onaylanması gerekir.")
                return redirect('basvuru_durumu')
            soru_form = IlanSoruForm(request.POST)
            if soru_form.is_valid():
                soru_metni = soru_form.cleaned_data.get('soru_metni', '')
                ihlal_var, engel_msj = dis_iletisim_ihlali_tespit_et(soru_metni)
                if ihlal_var:
                    messages.error(request, engel_msj)
                    return redirect('ilan_detay', id=ilan.id)
                yeni_soru = soru_form.save(commit=False)
                yeni_soru.ilan = ilan
                yeni_soru.soran = request.user
                yeni_soru.save()
                yeni_soru_maili_gonder(request, yeni_soru)
                messages.success(request, "✅ Sorunuz iletildi ve ilan sahibine e-posta bildirimi gönderildi.")
                return redirect('ilan_detay', id=ilan.id)

        elif 'cevap_gonder' in request.POST and request.user == ilan.kullanici:
            soru_id = request.POST.get('soru_id')
            cevap_metni = (request.POST.get('cevap_metni') or '').strip()
            if cevap_metni:
                ihlal_var, engel_msj = dis_iletisim_ihlali_tespit_et(cevap_metni)
                if ihlal_var:
                    messages.error(request, engel_msj)
                    return redirect('ilan_detay', id=ilan.id)
                soru_obj = get_object_or_404(IlanSoru, id=soru_id, ilan=ilan)
                soru_obj.cevap_metni = cevap_metni
                soru_obj.save()
                soru_cevap_maili_gonder(request, soru_obj)
                messages.success(request, "✅ Cevabınız yayınlandı ve soruyu soran kullanıcıya e-posta bildirimi gönderildi.")
            else:
                messages.error(request, "⚠️ Cevap metni boş bırakılamaz.")
            return redirect('ilan_detay', id=ilan.id)

    lat = None
    lng = None
    if tam_onayli:
        lat = ilan.enlem
        lng = ilan.boylam
        if lat is None or lng is None:
            lat, lng = ILCE_KOORDINATLARI.get(ilan.ilce, (41.3315, 36.2650))

    benzer_ilanlar = (
        _yayindaki_ilanlar_qs().filter(ilce=ilan.ilce)
        .exclude(id=ilan.id)
        .select_related('kullanici')
        .order_by('-olusturulma_tarihi')[:3]
    )

    ai_analiz = ai_uyum_ozeti_uret(ilan, ilan_sahibi_profili, request.user, kullanici_profili)

    context = {
        'ilan': ilan,
        'fotograflar': ilan.tum_fotograflar,
        'sorular': sorular if tam_onayli else [],
        'soru_sayisi': sorular.count(),
        'soru_form': soru_form,
        'sikayet_form': SikayetForm(),
        'eslesme_puani': eslesme_puani if tam_onayli else None,
        'favori_mi': favori_mi,
        'ilan_sahibi_profili': ilan_sahibi_profili,
        'harita_lat': lat,
        'harita_lng': lng,
        'benzer_ilanlar': benzer_ilanlar,
        'ai_analiz': ai_analiz,
        'detay_kilitli': not tam_onayli,
        'belge_onay_bekliyor': request.user.is_authenticated and not tam_onayli,
    }
    return render(request, 'core/ilan_detay.html', context)


@login_required(login_url='/giris/')
def ilan_duzenle(request, id):
    ilan = get_object_or_404(Ilan, id=id)
    if ilan.kullanici != request.user and not request.user.is_staff:
        return redirect('profil')

    if request.method == 'POST':
        form = IlanForm(request.POST, request.FILES, instance=ilan)
        if form.is_valid():
            guncel_ilan = form.save(commit=False)
            foto_hashler = []
            if guncel_ilan.ilan_turu == 'Oda Arayan':
                guncel_ilan.ilan_resmi = None
                guncel_ilan.foto_hash = ''
                guncel_ilan.save()
                guncel_ilan.ek_fotograflar.all().delete()
            else:
                if request.FILES.get('ilan_resmi'):
                    h = dosya_sha256_hesapla(request.FILES['ilan_resmi'])
                    guncel_ilan.foto_hash = h
                    foto_hashler.append(h)
                guncel_ilan.save()
                for ek_foto in request.FILES.getlist('ek_fotograflar')[:6]:
                    if _gecerli_gorsel_mi(ek_foto):
                        eh = dosya_sha256_hesapla(ek_foto)
                        foto_hashler.append(eh)
                        IlanFotograf.objects.create(ilan=guncel_ilan, resim=ek_foto, foto_hash=eh)

            ilan_risk_analizi_yap(guncel_ilan, foto_hash_listesi=foto_hashler)
            guncel_ilan.save(update_fields=['risk_skoru', 'mukerrer_uyari', 'risk_notlari'])
            messages.success(request, "✅ İlanınız güncellendi.")
            return redirect('ilan_detay', id=guncel_ilan.id)
    else:
        form = IlanForm(instance=ilan)
    return render(request, 'core/ilan_duzenle.html', {'form': form, 'ilan': ilan})


@login_required(login_url='/giris/')
def ilan_durum_degistir(request, id):
    ilan = get_object_or_404(Ilan, id=id)
    if ilan.kullanici != request.user:
        return redirect('profil')
    if request.method == 'POST':
        ilan.is_active = not ilan.is_active
        ilan.save(update_fields=['is_active'])
        if ilan.is_active:
            messages.success(request, "✅ İlanınız tekrar yayına alındı.")
        else:
            messages.info(request, "⏸️ İlanınız pasife alındı (artık diğer kullanıcılara görünmez).")
    return redirect('profil')


@login_required(login_url='/giris/')
def ilan_sil(request, id):
    ilan = get_object_or_404(Ilan, id=id)
    if ilan.kullanici != request.user and not request.user.is_staff:
        return redirect('profil')

    if request.method == 'POST':
        ilan.delete()
        messages.success(request, "🗑️ İlanınız kalıcı olarak silindi.")
        return redirect('profil')
    return render(request, 'core/ilan_sil.html', {'ilan': ilan})


# --- FAVORİ İLANLAR (POST + CSRF KORUMALI) ---
@require_POST
@login_required(login_url='/giris/')
def favori_toggle(request, ilan_id):
    ilan = get_object_or_404(Ilan, id=ilan_id, is_active=True)
    kayit, olusturuldu = Favori.objects.get_or_create(kullanici=request.user, ilan=ilan)
    if not olusturuldu:
        kayit.delete()
        favoride = False
        mesaj = "İlan favorilerinizden çıkarıldı."
    else:
        favoride = True
        mesaj = "❤️ İlan favorilerinize eklendi!"

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'favoride': favoride,
            'favori_sayisi': request.user.favoriler.count(),
            'mesaj': mesaj,
        })

    messages.info(request, mesaj)
    return redirect(request.META.get('HTTP_REFERER') or reverse('ilan_detay', args=[ilan.id]))


@login_required(login_url='/giris/')
def favorilerim(request):
    favoriler = (
        Favori.objects.filter(kullanici=request.user, ilan__is_active=True, ilan__yayin_durumu='Yayında')
        .select_related('ilan', 'ilan__kullanici')
        .order_by('-eklenme_tarihi')
    )
    kullanici_profili, _ = KullaniciProfili.objects.get_or_create(kullanici=request.user)
    ilanlar = []
    for fav in favoriler:
        ilan = fav.ilan
        sahip_profili, _ = KullaniciProfili.objects.get_or_create(kullanici=ilan.kullanici)
        ilan.sahip_profili = sahip_profili
        ilan.eslesme_puani = 100 if ilan.kullanici == request.user else kullanici_profili.eslesme_puani_hesapla(sahip_profili, ilan=ilan)
        ilanlar.append(ilan)

    return render(request, 'core/favorilerim.html', {'ilanlar': ilanlar})


# --- ŞİKAYET & MODERASYON ---
@login_required(login_url='/giris/')
def sikayet_et(request):
    if request.method == 'POST':
        form = SikayetForm(request.POST)
        ilan_id = request.POST.get('ilan_id')
        kullanici_id = request.POST.get('kullanici_id')

        if form.is_valid():
            hedef_ilan = Ilan.objects.filter(id=ilan_id).first() if ilan_id else None
            hedef_kullanici = (
                hedef_ilan.kullanici if hedef_ilan
                else (Kullanici.objects.filter(id=kullanici_id).first() if kullanici_id else None)
            )
            if hedef_ilan and Sikayet.objects.filter(bildiren=request.user, ilan=hedef_ilan, durum='Beklemede').exists():
                messages.info(request, "ℹ️ Bu ilan için incelemede olan bir bildiriminiz zaten bulunuyor.")
            elif (not hedef_ilan) and hedef_kullanici and Sikayet.objects.filter(bildiren=request.user, sikayet_edilen_kullanici=hedef_kullanici, ilan__isnull=True, durum='Beklemede').exists():
                messages.info(request, "ℹ️ Bu kullanıcı için incelemede olan bir bildiriminiz zaten bulunuyor.")
            else:
                sikayet = form.save(commit=False)
                sikayet.bildiren = request.user
                sikayet.ilan = hedef_ilan
                sikayet.sikayet_edilen_kullanici = hedef_kullanici
                sikayet.save()
                messages.success(request, "🛡️ Bildiriminiz moderasyon ekibimize iletildi. Güvenliğimiz için teşekkür ederiz.")
        else:
            messages.error(request, "⚠️ Lütfen şikayet nedenini ve açıklamasını eksiksiz doldurun.")

    return redirect(request.META.get('HTTP_REFERER') or reverse('ilanlar'))


# --- KULLANICI ENGELLEME / ENGEL KALDIRMA ---
@require_POST
@login_required(login_url='/giris/')
def kullanici_engelle(request, kullanici_id):
    hedef = get_object_or_404(Kullanici, id=kullanici_id)
    if hedef == request.user:
        return redirect('mesajlar_kutusu')
    kayit, olusturuldu = Engelleme.objects.get_or_create(engelleyen=request.user, engellenen=hedef)
    if not olusturuldu:
        kayit.delete()
        messages.info(request, f"🔓 @{hedef.username} üzerindeki engel kaldırıldı.")
    else:
        messages.warning(request, f"🚫 @{hedef.username} engellendi. Artık size mesaj gönderemez.")
    return redirect(request.META.get('HTTP_REFERER') or reverse('mesajlar_kutusu'))


# --- ÖZEL MESAJLAŞMA (DM) ---
@login_required(login_url='/giris/')
def mesajlar_kutusu(request):
    if not tam_onayli_ogrenci_mi(request.user):
        messages.warning(request, "🔒 Mesajlaşma kutusunu kullanabilmek için hem Güncel Öğrenci Belgenizin hem de Adli Sicil Belgenizin onaylanması gerekir.")
        return redirect('basvuru_durumu')
    mesajlar = Mesaj.objects.filter(Q(gonderen=request.user) | Q(alici=request.user)).select_related('gonderen', 'alici').order_by('-tarih')
    okunmamis_harita = dict(
        Mesaj.objects.filter(alici=request.user, okundu=False)
        .values_list('gonderen_id')
        .annotate(sayi=Count('id'))
    )
    konusulan_kisiler = []
    kisi_idleri = set()

    for m in mesajlar:
        karsi_taraf = m.alici if m.gonderen == request.user else m.gonderen
        if karsi_taraf.id not in kisi_idleri:
            kisi_idleri.add(karsi_taraf.id)
            karsi_taraf.son_mesaj = m.icerik
            karsi_taraf.son_tarih = m.tarih
            karsi_taraf.okunmamis_var = okunmamis_harita.get(karsi_taraf.id, 0)
            konusulan_kisiler.append(karsi_taraf)

    return render(request, 'core/mesajlar.html', {
        'konusulan_kisiler': konusulan_kisiler,
        'kisiler': konusulan_kisiler
    })


# --- CANLI MESAJLAŞMA (ENGELLEME, SPAM & KAPORA GÜVENLİK UYARILI) ---
@login_required(login_url='/giris/')
def sohbet_detay(request, kullanici_id):
    if not tam_onayli_ogrenci_mi(request.user):
        engel_msg = "🔒 Mesajlaşabilmek için hem Güncel Öğrenci Belgenizin hem de Adli Sicil Belgenizin onaylanması gerekir."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': engel_msg}, status=403)
        messages.warning(request, engel_msg)
        return redirect('basvuru_durumu')
    karsi_taraf = get_object_or_404(Kullanici, id=kullanici_id)
    if karsi_taraf == request.user:
        return redirect('mesajlar_kutusu')

    ilan_id = request.POST.get('ilan_id') or request.GET.get('ilan')
    ilgili_ilan = None
    if ilan_id:
        try:
            ilgili_ilan = Ilan.objects.filter(id=int(ilan_id)).first()
        except (ValueError, TypeError):
            ilgili_ilan = None

    ben_engelledim = Engelleme.objects.filter(engelleyen=request.user, engellenen=karsi_taraf).exists()
    beni_engelledi = Engelleme.objects.filter(engelleyen=karsi_taraf, engellenen=request.user).exists()

    if request.method == 'POST':
        form = MesajForm(request.POST)
        if form.is_valid():
            icerik = form.cleaned_data['icerik']
            izin, engel_msg, supheli_odeme = mesaj_guvenlik_kontrolu(request.user, karsi_taraf, icerik)
            if not izin:
                if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                    return JsonResponse({'status': 'error', 'message': engel_msg}, status=403)
                messages.error(request, engel_msg)
                return redirect('sohbet_detay', kullanici_id=karsi_taraf.id)

            yeni_mesaj = form.save(commit=False)
            yeni_mesaj.gonderen = request.user
            yeni_mesaj.alici = karsi_taraf
            yeni_mesaj.supheli_odeme_uyarisi = supheli_odeme
            if ilgili_ilan:
                yeni_mesaj.ilan = ilgili_ilan
            yeni_mesaj.save()

            yeni_mesaj_maili_gonder(request, yeni_mesaj)

            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                if supheli_odeme:
                    return JsonResponse({'status': 'ok', 'supheli_odeme': True})
                return JsonResponse({'status': 'ok'})

            if supheli_odeme:
                messages.warning(request, "🚨 Güvenlik Uyarısı: Mesajda kapora/IBAN/ödeme ifadesi tespit edildi. Evi bizzat görmeden kesinlikle ön ödeme yapmayın!")
            return redirect('sohbet_detay', kullanici_id=karsi_taraf.id)

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'errors': form.errors}, status=400)

    mesajlar = Mesaj.objects.filter(
        (Q(gonderen=request.user) & Q(alici=karsi_taraf)) |
        (Q(gonderen=karsi_taraf) & Q(alici=request.user))
    ).order_by('tarih')

    mesajlar.filter(alici=request.user, okundu=False).update(okundu=True)
    odeme_uyarisi_var = mesajlar.filter(supheli_odeme_uyarisi=True).exists()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' and request.method == 'GET':
        mesaj_listesi = []
        for m in mesajlar:
            mesaj_listesi.append({
                'icerik': m.icerik,
                'benim_mesajim': m.gonderen == request.user,
                'supheli_odeme': m.supheli_odeme_uyarisi,
                'tarih': timezone.localtime(m.tarih).strftime('%d %b %H:%M')
            })
        return JsonResponse({'mesajlar': mesaj_listesi})

    kendi_profilim, _ = KullaniciProfili.objects.get_or_create(kullanici=request.user)
    karsi_profil, _ = KullaniciProfili.objects.get_or_create(kullanici=karsi_taraf)
    eslesme_puani = kendi_profilim.eslesme_puani_hesapla(karsi_profil)

    form = MesajForm()

    return render(request, 'core/sohbet.html', {
        'karsi_taraf': karsi_taraf,
        'diger_kullanici': karsi_taraf,
        'mesajlar': mesajlar,
        'form': form,
        'sikayet_form': SikayetForm(),
        'eslesme_puani': eslesme_puani,
        'ilgili_ilan': ilgili_ilan,
        'ben_engelledim': ben_engelledim,
        'beni_engelledi': beni_engelledi,
        'odeme_uyarisi_var': odeme_uyarisi_var,
    })


def gizlilik_politikasi(request):
    return render(request, 'core/gizlilik_politikasi.html')


# --- SMTP HATA KORUMALI ŞİFRE SIFIRLAMA GÖRÜNÜMÜ ---
class GuvenliPasswordResetView(auth_views.PasswordResetView):
    template_name = 'core/sifre_sifirla.html'
    html_email_template_name = 'core/sifre_sifirla_mail.html'
    subject_template_name = 'core/sifre_sifirla_konu.txt'

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except Exception:
            messages.warning(
                self.request,
                "⚠️ Şifre sıfırlama e-postası şu an sunucu SMTP kısıtlaması nedeniyle gönderilemedi. "
                "Lütfen destek hattımızla (WhatsApp) iletişime geçin."
            )
            return redirect('password_reset')


def _ip_hiz_limiti_asildi_mi(request, bolge, maks_istek=20, pencere_sn=60):
    """Yoğunluk veya bot taşkınında ağır uçları (AI / giriş) koruyan hafif önbellek tabanlı hız sınırlayıcı."""
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = (xff.split(',')[0].strip() if xff else request.META.get('REMOTE_ADDR', '0.0.0.0')) or '0.0.0.0'
    anahtar = f"ke_rl_{bolge}_{ip}"
    mevcut = cache.get(anahtar, 0)
    if mevcut >= maks_istek:
        return True
    cache.set(anahtar, mevcut + 1, pencere_sn)
    return False


# --- YAPAY ZEKA (KAMPÜSAİ) API ENDPOINTLERİ ---
def ai_sohbet_api(request):
    if request.method != 'POST':
        return JsonResponse({'hata': 'Yalnızca POST desteklenir.'}, status=405)
    if _ip_hiz_limiti_asildi_mi(request, 'ai_chat', maks_istek=20, pencere_sn=60):
        return JsonResponse({
            'yanit': 'Çok hızlı istek gönderdiniz. Lütfen birkaç saniye bekleyip tekrar sorun.',
            'ilanlar': [],
            'kaynak': 'limit',
        }, status=429)

    try:
        veri = json.loads(request.body.decode('utf-8'))
    except Exception:
        veri = request.POST

    mesaj = (veri.get('mesaj') or '').strip()
    sonuc = ai_sohbet_yanitla(mesaj, user=request.user)
    return JsonResponse(sonuc)


@login_required(login_url='/giris/')
def ai_ilan_metni_api(request):
    if request.method != 'POST':
        return JsonResponse({'hata': 'Yalnızca POST desteklenir.'}, status=405)
    if _ip_hiz_limiti_asildi_mi(request, 'ai_ilan', maks_istek=12, pencere_sn=60):
        return JsonResponse({'hata': 'Kısa sürede çok fazla yapay zekâ metin isteği gönderildi. Lütfen biraz bekleyin.'}, status=429)

    try:
        veri = json.loads(request.body.decode('utf-8'))
    except Exception:
        veri = request.POST

    sonuc = ai_ilan_metni_uret(veri)
    return JsonResponse(sonuc)


@login_required(login_url='/giris/')
def ai_konum_bul_api(request):
    if request.method != 'POST':
        return JsonResponse({'hata': 'Yalnızca POST desteklenir.'}, status=405)

    try:
        veri = json.loads(request.body.decode('utf-8'))
    except Exception:
        veri = request.POST

    ilce = (veri.get('ilce') or 'Atakum').strip()
    adres = (veri.get('adres') or '').strip()
    baslik = (veri.get('baslik') or '').strip()
    sonuc = ai_konum_bul(ilce, adres, baslik)
    return JsonResponse(sonuc)


# --- PWA (iPHONE & ANDROID ANA EKRAN UYGULAMASI) & GOOGLE PLAY TWA ---
def pwa_manifest(request):
    manifest = {
        "id": "/",
        "name": "KampüsEvim — Güvenli Öğrenci Ev & Oda Arkadaşı",
        "short_name": "KampüsEvim",
        "description": "Samsun'daki üniversite öğrencileri için .edu.tr, güncel öğrenci belgesi ve adli sicil doğrulamalı güvenli ev arkadaşı platformu.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait-primary",
        "background_color": "#0b1d44",
        "theme_color": "#0b1d44",
        "lang": "tr",
        "dir": "ltr",
        "categories": ["education", "lifestyle", "social"],
        "icons": [
            {"src": "/media/pwa/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/media/pwa/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "/media/pwa/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/media/pwa/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Tüm İlanlar", "short_name": "İlanlar", "url": "/ilanlar/"},
            {"name": "Samsun Haritası", "short_name": "Harita", "url": "/ilanlar/?gorunum=harita"},
            {"name": "Yeni İlan Ver", "short_name": "İlan Ver", "url": "/ilan-ekle/"},
        ],
    }
    return HttpResponse(
        json.dumps(manifest, ensure_ascii=False),
        content_type="application/manifest+json; charset=utf-8",
    )


def android_assetlinks(request):
    """Google Play Trusted Web Activity (TWA) tam ekran doğrulama dosyası (Digital Asset Links)."""
    paket = getattr(settings, 'ANDROID_APP_PACKAGE', 'com.kampusevim.app')
    parmak_izleri = getattr(settings, 'ANDROID_SHA256_FINGERPRINTS', [])
    veri = []
    if parmak_izleri:
        veri.append({
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": paket,
                "sha256_cert_fingerprints": parmak_izleri,
            },
        })
    return HttpResponse(
        json.dumps(veri, ensure_ascii=False, indent=2),
        content_type="application/json; charset=utf-8",
    )


@never_cache
def hesap_sil(request):
    """
    Google Play & KVKK zorunlu Hesap ve Veri Silme sayfası.
    Giriş yapmamış kullanıcılara silme politikasını gösterir; giriş yapmış kullanıcı
    şifresi ve 'HESABIMI SIL' onayıyla hesabını ve tüm PDF/kişisel verilerini kalıcı olarak siler.
    """
    if request.method == 'POST' and request.user.is_authenticated:
        if request.user.is_superuser:
            messages.error(request, "⚠️ Süper yönetici hesabı bu ekrandan silinemez.")
            return redirect('hesap_sil')

        sifre = (request.POST.get('password') or '').strip()
        onay = (request.POST.get('onay_metni') or '').strip().upper()
        if not request.user.check_password(sifre):
            messages.error(request, "⚠️ Mevcut şifreniz hatalı. Güvenlik nedeniyle hesabınız silinmedi.")
            return redirect('hesap_sil')
        if onay not in ('HESABIMI SIL', 'HESABIMI SİL'):
            messages.error(request, "⚠️ Onay kutusuna 'HESABIMI SIL' yazmalısınız.")
            return redirect('hesap_sil')

        kullanici = request.user
        # KVKK: Hassas PDF belgelerini, ilan/galeri görsellerini ve profil fotoğrafını diskten kalıcı temizle
        try:
            ogr = getattr(kullanici, 'ogrenci_belgesi', None)
            if ogr and ogr.dosya:
                ogr.dosya.delete(save=False)
        except Exception:
            pass
        try:
            sicil = getattr(kullanici, 'sicilbelgesi', None)
            if sicil:
                if sicil.private_dosya:
                    sicil.private_dosya.delete(save=False)
                if sicil.dosya:
                    sicil.dosya.delete(save=False)
        except Exception:
            pass
        try:
            profil = getattr(kullanici, 'profil', None)
            if profil and profil.profil_resmi and 'default.png' not in profil.profil_resmi.name:
                profil.profil_resmi.delete(save=False)
        except Exception:
            pass
        try:
            for ilan in Ilan.objects.filter(kullanici=kullanici).prefetch_related('ek_fotograflar'):
                for ek in ilan.ek_fotograflar.all():
                    if ek.resim:
                        ek.resim.delete(save=False)
                if ilan.ilan_resmi:
                    ilan.ilan_resmi.delete(save=False)
        except Exception:
            pass
        try:
            from .models import ZiyaretGunlugu
            ZiyaretGunlugu.objects.filter(kullanici=kullanici).delete()
        except Exception:
            pass

        logout(request)
        kullanici.delete()
        cache.delete('ke_ana_sayfa_istatistik')
        messages.success(request, "✅ Hesabınız ve tüm kişisel verileriniz (şifreli belgeler, ilanlar, fotoğraflar, profil ve kayıtlar) kalıcı olarak silindi.")
        return redirect('ana_sayfa')

    return render(request, 'core/hesap_sil.html')


def csrf_hatasi_gorunumu(request, reason=""):
    """Sarı teknik Django CSRF 403 ekranı yerine taze belirteç üreten kullanıcı dostu Türkçe ekran gösterir."""
    get_token(request)
    return render(request, 'core/csrf_hata.html', {'reason': reason}, status=403)


def robots_txt(request):
    """Google, Bing ve Yandex arama motorları için robots.txt ve Site Haritası bildirimi."""
    base = getattr(settings, 'SITE_URL', 'https://xn--kampsevim-t9a.com').rstrip('/')
    satirlar = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /yonetim/",
        "Disallow: /belge-indir/",
        "Disallow: /private_uploads/",
        f"Sitemap: {base}/sitemap.xml",
    ]
    return HttpResponse("\n".join(satirlar) + "\n", content_type="text/plain; charset=utf-8")


def cocuk_guvenligi(request):
    """Google Play Çocuk Güvenliği Standartları (CSAE/CSAM) herkese açık politika sayfası."""
    return render(request, 'core/cocuk_guvenligi.html')


def sitemap_xml(request):
    """Google Search Console için dinamik XML Site Haritası (tüm ana sayfalar + yayındaki ilanlar)."""
    base = getattr(settings, 'SITE_URL', 'https://xn--kampsevim-t9a.com').rstrip('/')
    bugun = timezone.now().strftime('%Y-%m-%d')
    url_kayitlari = [
        (f"{base}/", bugun, "daily", "1.0"),
        (f"{base}/ilanlar/", bugun, "hourly", "0.9"),
        (f"{base}/kayit/", bugun, "monthly", "0.8"),
        (f"{base}/giris/", bugun, "monthly", "0.7"),
        (f"{base}/gizlilik-politikasi/", bugun, "monthly", "0.6"),
        (f"{base}/cocuk-guvenligi/", bugun, "monthly", "0.6"),
        (f"{base}/api/docs/", bugun, "weekly", "0.6"),
    ]
    for ilan in _yayindaki_ilanlar_qs().only('id', 'olusturulma_tarihi').order_by('-olusturulma_tarihi')[:200]:
        tarih = ilan.olusturulma_tarihi.strftime('%Y-%m-%d') if ilan.olusturulma_tarihi else bugun
        url_kayitlari.append((f"{base}{reverse('ilan_detay', args=[ilan.id])}", tarih, "daily", "0.8"))

    parcalar = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, freq, prio in url_kayitlari:
        parcalar.append(
            f"  <url><loc>{loc}</loc><lastmod>{lastmod}</lastmod><changefreq>{freq}</changefreq><priority>{prio}</priority></url>"
        )
    parcalar.append("</urlset>")
    return HttpResponse("\n".join(parcalar), content_type="application/xml; charset=utf-8")


def pwa_service_worker(request):
    sw_js = """
const CACHE_NAME = 'kampusevim-pwa-v5';
self.addEventListener('install', (event) => { self.skipWaiting(); });
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))))
            .then(() => self.clients.claim())
    );
});
self.addEventListener('fetch', (event) => {
    // HTML gezinmelerini ve POST isteklerini araya girmeden doğrudan ağa bırak (hız + sıfır CSRF hatası)
    if (event.request.method !== 'GET' || event.request.mode === 'navigate') return;
    const url = new URL(event.request.url);
    if (
        url.pathname.startsWith('/static/') ||
        url.pathname.startsWith('/media/pwa/') ||
        url.pathname.startsWith('/media/ilan_resimleri/') ||
        url.pathname.startsWith('/media/profil_resimleri/')
    ) {
        event.respondWith(
            caches.match(event.request).then((cached) => cached || fetch(event.request).then((resp) => {
                if (resp && resp.status === 200) {
                    const copy = resp.clone();
                    caches.open(CACHE_NAME).then((c) => c.put(event.request, copy));
                }
                return resp;
            }))
        );
    }
});
""".strip()
    resp = HttpResponse(sw_js, content_type="application/javascript; charset=utf-8")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp
