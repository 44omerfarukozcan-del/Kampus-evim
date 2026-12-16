import json
import random
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.db.models import Q, Count
from django.http import JsonResponse, Http404, HttpResponse
from django.utils import timezone
from django.urls import reverse
from .models import (
    Kullanici, Ilan, IlanFotograf, SicilBelgesi,
    KullaniciProfili, IlanSoru, Mesaj, Favori, Sikayet
)
from .forms import (
    KullaniciKayitFormu, SicilBelgesiForm, ProfilGuncellemeFormu,
    IlanForm, IlanSoruForm, MesajForm, SikayetForm
)
from .emails import (
    yeni_mesaj_maili_gonder, yeni_soru_maili_gonder,
    soru_cevap_maili_gonder, dogrulama_kodu_maili_gonder
)
from .ai_engine import ai_sohbet_yanitla, ai_ilan_metni_uret, ai_uyum_ozeti_uret


# --- YARDIMCI: İLÇE VARSAYILAN HARİTA KOORDİNATLARI (SAMSUN) ---
ILCE_KOORDINATLARI = {
    'Atakum': (41.3315, 36.2650),
    'İlkadım': (41.2867, 36.3300),
    'Canik': (41.2735, 36.3655),
    '19 Mayıs (Ballıca)': (41.4882, 36.0775),
    'Tekkeköy': (41.2140, 36.4580),
    'Diğer': (41.2928, 36.3313),
}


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
        Ilan.objects.filter(is_active=True)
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
                ilan.eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili)
            else:
                ilan.eslesme_puani = 100

    istatistikler = {
        'toplam_ogrenci': Kullanici.objects.filter(is_active=True).count(),
        'onayli_sicil': SicilBelgesi.objects.filter(onay_durumu=True).count(),
        'aktif_ilan': Ilan.objects.filter(is_active=True).count(),
        'toplam_etkilesim': IlanSoru.objects.count() + Mesaj.objects.count(),
    }

    return render(request, 'core/ana_sayfa.html', {
        'son_ilanlar': son_ilanlar,
        'istatistikler': istatistikler,
        'favori_ilan_idleri': _kullanici_favori_idleri(request.user),
        'ilce_secenekleri': Ilan.ILCE_SECENEKLERI,
    })


# --- TÜM İLANLAR (GELİŞMİŞ FİLTRE + HARİTA GÖRÜNÜMÜ) ---
def ilanlar_listesi(request):
    aktif_ilanlar = (
        Ilan.objects.filter(is_active=True)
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
    sadece_esyali = request.GET.get('esyali', '').strip()
    siralama = request.GET.get('siralama', '').strip()

    if arama_kelimesi:
        aktif_ilanlar = aktif_ilanlar.filter(
            Q(baslik__icontains=arama_kelimesi) |
            Q(aciklama__icontains=arama_kelimesi) |
            Q(ilce__icontains=arama_kelimesi) |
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
    if sadece_esyali == '1':
        aktif_ilanlar = aktif_ilanlar.filter(esya_durumu=True)

    if siralama == 'fiyat_artan':
        aktif_ilanlar = aktif_ilanlar.order_by('fiyat')
    elif siralama == 'fiyat_azalan':
        aktif_ilanlar = aktif_ilanlar.order_by('-fiyat')

    ilan_listesi = list(aktif_ilanlar)

    kullanici_profili = _profil_getir(request.user) if request.user.is_authenticated else None

    harita_verisi = []
    for ilan in ilan_listesi:
        ilan_sahibi_profili = _profil_getir(ilan.kullanici)
        ilan.sahip_profili = ilan_sahibi_profili
        if kullanici_profili:
            if ilan.kullanici != request.user:
                ilan.eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili)
            else:
                ilan.eslesme_puani = 100

        lat = ilan.enlem
        lng = ilan.boylam
        if lat is None or lng is None:
            lat, lng = ILCE_KOORDINATLARI.get(ilan.ilce, (41.2928, 36.3313))

        harita_verisi.append({
            'id': ilan.id,
            'baslik': ilan.baslik,
            'ilce': ilan.ilce,
            'kampus': ilan.kampus_yakinligi,
            'ilan_turu': ilan.ilan_turu,
            'oda_sayisi': ilan.oda_sayisi,
            'fiyat': int(ilan.fiyat),
            'url': reverse('ilan_detay', args=[ilan.id]),
            'resim': ilan.ilan_resmi.url if ilan.ilan_resmi else '',
            'lat': lat,
            'lng': lng,
        })

    if siralama == 'uyum' and request.user.is_authenticated:
        ilan_listesi.sort(key=lambda x: getattr(x, 'eslesme_puani', 0) or 0, reverse=True)

    return render(request, 'core/ilanlar.html', {
        'ilanlar': ilan_listesi,
        'favori_ilan_idleri': _kullanici_favori_idleri(request.user),
        'ilce_secenekleri': Ilan.ILCE_SECENEKLERI,
        'kampus_secenekleri': Ilan.KAMPUS_SECENEKLERI,
        'harita_verisi_json': json.dumps(harita_verisi, ensure_ascii=False),
    })


# --- KAYIT VE DOĞRULAMA ---
def kayit_ol(request):
    if request.method == 'POST':
        form = KullaniciKayitFormu(request.POST)
        if form.is_valid():
            kullanici = form.save(commit=False)
            kullanici.is_active = True
            kod = str(random.randint(100000, 999999))
            kullanici.dogrulama_kodu = kod
            kullanici.save()

            KullaniciProfili.objects.get_or_create(kullanici=kullanici)

            mail_gitti = dogrulama_kodu_maili_gonder(request, kullanici, kod)

            if mail_gitti:
                request.session['dogrulanacak_kullanici_id'] = kullanici.id
                messages.info(request, "📧 Üniversite e-postanıza 6 haneli doğrulama kodu gönderildi.")
                return redirect('eposta_dogrula')
            else:
                kullanici.eposta_dogrulandi = True
                kullanici.save(update_fields=['eposta_dogrulandi'])
                login(request, kullanici, backend='django.contrib.auth.backends.ModelBackend')
                messages.success(request, "🎉 Kaydınız başarıyla tamamlandı! Profilinizi doldurarak eşleşme puanınızı artırabilirsiniz.")
                return redirect('ana_sayfa')
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"⚠️ {error}")
    else:
        form = KullaniciKayitFormu()
    return render(request, 'core/kayit_ol.html', {'form': form})


def eposta_dogrula(request):
    kullanici_id = request.session.get('dogrulanacak_kullanici_id')
    if not kullanici_id:
        return redirect('kayit_ol')

    kullanici = get_object_or_404(Kullanici, id=kullanici_id)

    if request.method == 'POST':
        if 'kodu_tekrar_gonder' in request.POST:
            yeni_kod = str(random.randint(100000, 999999))
            kullanici.dogrulama_kodu = yeni_kod
            kullanici.save(update_fields=['dogrulama_kodu'])
            if dogrulama_kodu_maili_gonder(request, kullanici, yeni_kod):
                messages.info(request, "📧 Yeni 6 haneli doğrulama kodu e-postanıza gönderildi.")
            else:
                messages.warning(request, "⚠️ E-posta şu an gönderilemedi, lütfen biraz sonra tekrar deneyin.")
            return redirect('eposta_dogrula')

        girilen_kod = request.POST.get('kod', '').strip()
        if girilen_kod == kullanici.dogrulama_kodu:
            kullanici.is_active = True
            kullanici.eposta_dogrulandi = True
            kullanici.dogrulama_kodu = ''
            kullanici.save()
            request.session.pop('dogrulanacak_kullanici_id', None)
            login(request, kullanici, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, "🎉 E-postanız başarıyla doğrulandı!")
            return redirect('ana_sayfa')
        else:
            messages.error(request, "⚠️ Hatalı kod girdiniz! Lütfen tekrar deneyin.")

    return render(request, 'core/eposta_dogrula.html', {'email': kullanici.email})


# --- GİRİŞ VE ÇIKIŞ (GÜVENLİ & DOĞRULAMA KONTROLLÜ) ---
def giris_yap(request):
    if request.method == 'POST':
        girilen_bilgi = request.POST.get('username', '').strip()
        sifre = request.POST.get('password', '').strip()

        kullanici = Kullanici.objects.filter(
            Q(username__iexact=girilen_bilgi) | Q(email__iexact=girilen_bilgi)
        ).first()

        if kullanici:
            if not kullanici.is_active:
                messages.error(request, "⚠️ Bu hesap yönetici tarafından pasife alınmıştır. Destek hattı ile iletişime geçin.")
            elif kullanici.check_password(sifre):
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
                messages.error(request, "⚠️ Girdiğiniz şifre hatalı! Lütfen kontrol edip tekrar deneyin.")
        else:
            messages.error(request, "⚠️ Bu kullanıcı adı veya e-posta ile kayıtlı bir hesap bulunamadı!")

    form = AuthenticationForm()
    return render(request, 'core/giris_yap.html', {'form': form})


def cikis_yap(request):
    logout(request)
    messages.info(request, "👋 Güvenli çıkış yapıldı.")
    return redirect('ana_sayfa')


# --- PROFİL VE BELGE YÜKLEME ---
@login_required(login_url='/giris/')
def belge_yukle(request):
    mevcut_belge = SicilBelgesi.objects.filter(kullanici=request.user).first()
    if request.method == 'POST':
        form = SicilBelgesiForm(request.POST, request.FILES, instance=mevcut_belge)
        if form.is_valid():
            belge = form.save(commit=False)
            belge.kullanici = request.user
            belge.onay_durumu = False  # Yeni belge yüklendiğinde tekrar yönetici onayına düşer
            belge.save()
            messages.success(request, "✅ Adli sicil belgeniz güvenle yüklendi. Yönetici onayladığında size e-posta ile bilgi verilecektir.")
            return redirect('profil')
    else:
        form = SicilBelgesiForm(instance=mevcut_belge)
    return render(request, 'core/belge_yukle.html', {'form': form, 'mevcut_belge': mevcut_belge})


@login_required(login_url='/giris/')
def profil_sayfasi(request):
    profil, _ = KullaniciProfili.objects.get_or_create(kullanici=request.user)
    kullanici_ilanlari = Ilan.objects.filter(kullanici=request.user).order_by('-olusturulma_tarihi')
    favori_ilanlar = Favori.objects.filter(kullanici=request.user).select_related('ilan').order_by('-eklenme_tarihi')[:6]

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
    })


def _gecerli_gorsel_mi(dosya):
    if not dosya:
        return False
    icerik_tipi = getattr(dosya, 'content_type', '') or ''
    return icerik_tipi.startswith('image/') and dosya.size <= 6 * 1024 * 1024


# --- İLAN YÖNETİMİ (ÇOKLU FOTOĞRAF & HARİTA KONUMLU) ---
@login_required(login_url='/giris/')
def ilan_ekle(request):
    try:
        if not request.user.sicilbelgesi.onay_durumu:
            messages.error(request, "⚠️ Adli Sicil Belgeniz henüz yönetici onayında! Onaylandığında e-posta ile bilgilendirileceksiniz.")
            return redirect('profil')
    except Exception:
        messages.error(request, "⚠️ İlan verebilmek için önce Adli Sicil Belgesi yüklemelisiniz!")
        return redirect('belge_yukle')

    if request.method == 'POST':
        form = IlanForm(request.POST, request.FILES)
        if form.is_valid():
            ilan = form.save(commit=False)
            ilan.kullanici = request.user
            if ilan.enlem is None or ilan.boylam is None:
                ilan.enlem, ilan.boylam = ILCE_KOORDINATLARI.get(ilan.ilce, (41.3315, 36.2650))
            if ilan.ilan_turu == 'Oda Arayan':
                ilan.ilan_resmi = None
            ilan.save()

            if ilan.ilan_turu != 'Oda Arayan':
                for ek_foto in request.FILES.getlist('ek_fotograflar')[:6]:
                    if _gecerli_gorsel_mi(ek_foto):
                        IlanFotograf.objects.create(ilan=ilan, resim=ek_foto)

            messages.success(request, "🎉 İlanınız başarıyla yayınlandı!")
            return redirect('ilan_detay', id=ilan.id)
    else:
        form = IlanForm()
    return render(request, 'core/ilan_ekle.html', {'form': form})


def ilan_detay(request, id):
    ilan = get_object_or_404(
        Ilan.objects.select_related('kullanici', 'kullanici__profil', 'kullanici__sicilbelgesi')
        .prefetch_related('ek_fotograflar'),
        id=id,
    )
    if not ilan.is_active and not (request.user.is_authenticated and (request.user == ilan.kullanici or request.user.is_staff)):
        raise Http404("Bu ilan artık aktif değil.")

    sorular = ilan.sorular.select_related('soran').all().order_by('-olusturulma_tarihi')
    ilan_sahibi_profili = _profil_getir(ilan.kullanici)

    eslesme_puani = None
    favori_mi = False
    kullanici_profili = None
    if request.user.is_authenticated:
        favori_mi = Favori.objects.filter(kullanici=request.user, ilan=ilan).exists()
        if request.user != ilan.kullanici:
            kullanici_profili = _profil_getir(request.user)
            eslesme_puani = kullanici_profili.eslesme_puani_hesapla(ilan_sahibi_profili)

    soru_form = IlanSoruForm()
    if request.method == 'POST' and request.user.is_authenticated:
        if 'soru_gonder' in request.POST and request.user != ilan.kullanici:
            soru_form = IlanSoruForm(request.POST)
            if soru_form.is_valid():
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
                soru_obj = get_object_or_404(IlanSoru, id=soru_id, ilan=ilan)
                soru_obj.cevap_metni = cevap_metni
                soru_obj.save()
                soru_cevap_maili_gonder(request, soru_obj)
                messages.success(request, "✅ Cevabınız yayınlandı ve soruyu soran kullanıcıya e-posta bildirimi gönderildi.")
            else:
                messages.error(request, "⚠️ Cevap metni boş bırakılamaz.")
            return redirect('ilan_detay', id=ilan.id)

    lat = ilan.enlem
    lng = ilan.boylam
    if lat is None or lng is None:
        lat, lng = ILCE_KOORDINATLARI.get(ilan.ilce, (41.3315, 36.2650))

    benzer_ilanlar = (
        Ilan.objects.filter(is_active=True, ilce=ilan.ilce)
        .exclude(id=ilan.id)
        .select_related('kullanici')
        .order_by('-olusturulma_tarihi')[:3]
    )

    ai_analiz = ai_uyum_ozeti_uret(ilan, ilan_sahibi_profili, request.user, kullanici_profili)

    context = {
        'ilan': ilan,
        'fotograflar': ilan.tum_fotograflar,
        'sorular': sorular,
        'soru_form': soru_form,
        'sikayet_form': SikayetForm(),
        'eslesme_puani': eslesme_puani,
        'favori_mi': favori_mi,
        'ilan_sahibi_profili': ilan_sahibi_profili,
        'harita_lat': lat,
        'harita_lng': lng,
        'benzer_ilanlar': benzer_ilanlar,
        'ai_analiz': ai_analiz,
    }
    return render(request, 'core/ilan_detay.html', context)


@login_required(login_url='/giris/')
def ilan_duzenle(request, id):
    ilan = get_object_or_404(Ilan, id=id)
    if ilan.kullanici != request.user:
        return redirect('profil')

    if request.method == 'POST':
        form = IlanForm(request.POST, request.FILES, instance=ilan)
        if form.is_valid():
            guncel_ilan = form.save(commit=False)
            if guncel_ilan.ilan_turu == 'Oda Arayan':
                guncel_ilan.ilan_resmi = None
                guncel_ilan.save()
                guncel_ilan.ek_fotograflar.all().delete()
            else:
                guncel_ilan.save()
                for ek_foto in request.FILES.getlist('ek_fotograflar')[:6]:
                    if _gecerli_gorsel_mi(ek_foto):
                        IlanFotograf.objects.create(ilan=guncel_ilan, resim=ek_foto)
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
    if ilan.kullanici != request.user:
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
        Favori.objects.filter(kullanici=request.user, ilan__is_active=True)
        .select_related('ilan', 'ilan__kullanici')
        .order_by('-eklenme_tarihi')
    )
    kullanici_profili, _ = KullaniciProfili.objects.get_or_create(kullanici=request.user)
    ilanlar = []
    for fav in favoriler:
        ilan = fav.ilan
        sahip_profili, _ = KullaniciProfili.objects.get_or_create(kullanici=ilan.kullanici)
        ilan.sahip_profili = sahip_profili
        ilan.eslesme_puani = 100 if ilan.kullanici == request.user else kullanici_profili.eslesme_puani_hesapla(sahip_profili)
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


# --- ÖZEL MESAJLAŞMA (DM) ---
@login_required(login_url='/giris/')
def mesajlar_kutusu(request):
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


# --- CANLI MESAJLAŞMA VE E-POSTA BİLDİRİMLİ SOHBET FONKSİYONU ---
@login_required(login_url='/giris/')
def sohbet_detay(request, kullanici_id):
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

    if request.method == 'POST':
        form = MesajForm(request.POST)
        if form.is_valid():
            yeni_mesaj = form.save(commit=False)
            yeni_mesaj.gonderen = request.user
            yeni_mesaj.alici = karsi_taraf
            if ilgili_ilan:
                yeni_mesaj.ilan = ilgili_ilan
            yeni_mesaj.save()

            yeni_mesaj_maili_gonder(request, yeni_mesaj)

            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'status': 'ok'})

            return redirect('sohbet_detay', kullanici_id=karsi_taraf.id)

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'errors': form.errors}, status=400)

    mesajlar = Mesaj.objects.filter(
        (Q(gonderen=request.user) & Q(alici=karsi_taraf)) |
        (Q(gonderen=karsi_taraf) & Q(alici=request.user))
    ).order_by('tarih')

    mesajlar.filter(alici=request.user, okundu=False).update(okundu=True)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' and request.method == 'GET':
        mesaj_listesi = []
        for m in mesajlar:
            mesaj_listesi.append({
                'icerik': m.icerik,
                'benim_mesajim': m.gonderen == request.user,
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


# --- YAPAY ZEKA (KAMPÜSAİ) API ENDPOINTLERİ ---
def ai_sohbet_api(request):
    if request.method != 'POST':
        return JsonResponse({'hata': 'Yalnızca POST desteklenir.'}, status=405)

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

    try:
        veri = json.loads(request.body.decode('utf-8'))
    except Exception:
        veri = request.POST

    sonuc = ai_ilan_metni_uret(veri)
    return JsonResponse(sonuc)


# --- PWA (iPHONE & ANDROID ANA EKRAN UYGULAMASI) ---
def pwa_manifest(request):
    manifest = {
        "name": "KampüsEvim — Güvenli Öğrenci Ev Arkadaşı",
        "short_name": "KampüsEvim",
        "description": "Samsun üniversite öğrencileri için .edu.tr ve adli sicil doğrulamalı güvenli ev arkadaşı platformu.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait-primary",
        "background_color": "#0f2557",
        "theme_color": "#0f2557",
        "lang": "tr",
        "icons": [
            {
                "src": "/media/pwa/icon-192.png",
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any maskable"
            },
            {
                "src": "/media/pwa/icon-512.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any maskable"
            }
        ]
    }
    return HttpResponse(
        json.dumps(manifest, ensure_ascii=False),
        content_type="application/manifest+json; charset=utf-8",
    )


def pwa_service_worker(request):
    sw_js = """
const CACHE_NAME = 'kampusevim-pwa-v1';
self.addEventListener('install', (event) => {
    self.skipWaiting();
});
self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim());
});
self.addEventListener('fetch', (event) => {
    // Her zaman güncel veriyi sunucudan çek (CSRF ve canlı sohbet koruması)
    if (event.request.method !== 'GET') return;
    event.respondWith(
        fetch(event.request).catch(() => caches.match(event.request))
    );
});
""".strip()
    resp = HttpResponse(sw_js, content_type="application/javascript; charset=utf-8")
    resp["Service-Worker-Allowed"] = "/"
    return resp
