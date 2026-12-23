import os
import random
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .emails import basvuru_durumu_maili_gonder, sicil_onay_maili_gonder
from .encryption import bayt_coz
from .models import (
    Ilan, Itiraz, Kullanici, OgrenciBelgesi, SicilBelgesi,
    Sikayet, YoneticiIslemKaydi, ZiyaretGunlugu
)
from .security import yonetici_islem_logla, yonetici_yetkili_mi
from .verification import hesap_durumu_guncelle


def _yonetici_2fa_gerekli_mi(request):
    if not getattr(settings, 'ADMIN_2FA_REQUIRED', True):
        return False
    return request.session.get('ke_admin_2fa_ok') != request.user.id


@never_cache
@login_required(login_url='/giris/')
def yonetim_2fa(request):
    if not yonetici_yetkili_mi(request.user):
        return HttpResponseForbidden("Bu alana yalnızca yetkili yöneticiler erişebilir.")

    simdi = timezone.now()
    test_kodu = None
    cache_key = f"ke_admin_2fa_kodlar_{request.user.id}"
    cooldown_key = f"ke_admin_2fa_cooldown_{request.user.id}"

    def _yeni_kod_uret_ve_gonder(zorla=False):
        request.user.refresh_from_db(fields=['yonetici_2fa_kod', 'yonetici_2fa_son_tarih'])
        # Çift tıklama / paralel istekte mevcut kodu 45 saniye içinde ezme!
        if not zorla and cache.get(cooldown_key) and request.user.yonetici_2fa_kod:
            return request.user.yonetici_2fa_kod, True

        kod = str(random.randint(100000, 999999))
        request.user.yonetici_2fa_kod = kod
        request.user.yonetici_2fa_son_tarih = simdi + timedelta(minutes=15)
        request.user.save(update_fields=['yonetici_2fa_kod', 'yonetici_2fa_son_tarih'])
        # Ortak FileBasedCache: tüm 4 Gunicorn worker son 3 kodu 15 dk boyunca tanır!
        gecerli_kodlar = list(cache.get(cache_key) or [])
        if kod not in gecerli_kodlar:
            gecerli_kodlar.append(kod)
        cache.set(cache_key, gecerli_kodlar[-3:], 60 * 15)
        cache.set(cooldown_key, True, 45)
        gitti = basvuru_durumu_maili_gonder(
            request, request.user,
            "Yönetici Paneli 2FA Güvenlik Kodunuz",
            f"Yönetici paneli giriş güvenlik kodunuz: {kod} (15 dakika geçerlidir)."
        )
        return kod, gitti

    if request.method == 'POST':
        if 'kod_gonder' in request.POST:
            if cache.get(cooldown_key):
                messages.info(request, "📧 Güvenlik kodunuz az önce gönderildi. E-postanızı kontrol edip kodu girebilirsiniz.")
            else:
                kod, gitti = _yeni_kod_uret_ve_gonder(zorla=True)
                if gitti:
                    messages.info(request, "🔐 Yeni 6 haneli yönetici 2FA kodu e-postanıza gönderildi.")
                else:
                    test_kodu = kod
                    messages.warning(request, f"🔐 SMTP aktif değil — tek kullanımlık 2FA test kodunuz: {kod}")
        else:
            request.user.refresh_from_db(fields=['yonetici_2fa_kod', 'yonetici_2fa_son_tarih'])
            # iPhone AutoFill / kopyala-yapıştır boşluklarını temizle (sadece rakamları al)
            girilen = re.sub(r'\D', '', request.POST.get('kod') or '')
            gecerli_kodlar = set(cache.get(cache_key) or [])
            if request.user.yonetici_2fa_kod and (
                not request.user.yonetici_2fa_son_tarih or simdi <= request.user.yonetici_2fa_son_tarih
            ):
                gecerli_kodlar.add(request.user.yonetici_2fa_kod)

            if len(girilen) == 6 and girilen in gecerli_kodlar:
                request.session['ke_admin_2fa_ok'] = request.user.id
                request.user.yonetici_2fa_kod = ''
                request.user.save(update_fields=['yonetici_2fa_kod'])
                cache.delete(cache_key)
                cache.delete(cooldown_key)
                yonetici_islem_logla(request.user, "Yönetici 2FA doğrulandı", "Kullanici", request.user.id, request=request)
                messages.success(request, "✅ İki aşamalı yönetici doğrulaması tamamlandı.")
                return redirect('yonetim_dashboard')
            messages.error(request, "⚠️ Hatalı veya süresi dolmuş 2FA kodu. E-postanızdaki 6 haneli kodu tekrar kontrol edin.")
    else:
        request.user.refresh_from_db(fields=['yonetici_2fa_kod', 'yonetici_2fa_son_tarih'])
        mevcut_gecerli = bool(
            request.user.yonetici_2fa_kod
            and request.user.yonetici_2fa_son_tarih
            and simdi <= request.user.yonetici_2fa_son_tarih
        )
        if not mevcut_gecerli:
            kod, gitti = _yeni_kod_uret_ve_gonder(zorla=False)
            if not gitti:
                test_kodu = kod

    return render(request, 'core/yonetim_2fa.html', {'test_kodu': test_kodu})


@login_required(login_url='/giris/')
def yonetim_dashboard(request):
    if not yonetici_yetkili_mi(request.user):
        return HttpResponseForbidden("Bu alana yalnızca yetkili yöneticiler erişebilir.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    aktif_sekme = request.GET.get('sekme', 'kuyruk')
    arama = (request.GET.get('q') or '').strip()
    durum_filtre = (request.GET.get('durum') or '').strip()

    # Genel İstatistikler
    istatistikler = {
        'toplam_kullanici': Kullanici.objects.count(),
        'onayli_ogrenci': Kullanici.objects.filter(hesap_durumu='Onaylandı', is_active=True).count(),
        'bekleyen_basvuru': Kullanici.objects.filter(hesap_durumu__in=['İncelemede', 'Belge bekleniyor', 'Adli sicil bekleniyor', 'Yeniden belge gerekli']).count(),
        'otomatik_onayli': Kullanici.objects.filter(otomatik_onaylandi=True).count(),
        'aktif_ilan': Ilan.objects.filter(is_active=True, yayin_durumu='Yayında').count(),
        'onay_bekleyen_ilan': Ilan.objects.filter(yayin_durumu='Onay Bekliyor').count(),
        'sikayet_sayisi': Sikayet.objects.filter(durum='Beklemede').count(),
        'itiraz_sayisi': Itiraz.objects.filter(durum='Beklemede').count(),
    }

    # Manuel İnceleme Kuyruğu (Öğrenci + Adli Sicil Belgeleri)
    ogrenci_belgeleri = OgrenciBelgesi.objects.select_related('kullanici').order_by('-yuklenme_tarihi')
    sicil_belgeleri = SicilBelgesi.objects.select_related('kullanici').order_by('-yuklenme_tarihi')
    otomatik_onaylananlar = Kullanici.objects.filter(otomatik_onaylandi=True).order_by('-date_joined')[:50]

    # Kullanıcı Listesi (Arama & Filtre)
    kullanicilar = Kullanici.objects.all().order_by('-date_joined')
    if arama:
        kullanicilar = kullanicilar.filter(
            Q(username__icontains=arama) | Q(email__icontains=arama) |
            Q(first_name__icontains=arama) | Q(last_name__icontains=arama)
        )
    if durum_filtre:
        kullanicilar = kullanicilar.filter(hesap_durumu=durum_filtre)
    kullanicilar = kullanicilar[:80]

    # İlanlar (Önce onay bekleyenler ve yüksek riskliler)
    ilanlar = Ilan.objects.select_related('kullanici').order_by('-risk_skoru', '-olusturulma_tarihi')[:80]

    # Şikâyetler & İtirazlar
    sikayetler = Sikayet.objects.select_related('bildiren', 'ilan', 'sikayet_edilen_kullanici').order_by('-tarih')[:60]
    itirazlar = Itiraz.objects.select_related('kullanici').order_by('-tarih')[:60]

    # Yönetici İşlem Geçmişi (Audit Log)
    islem_gecmisi = YoneticiIslemKaydi.objects.select_related('yonetici').order_by('-tarih')[:80]

    # Ziyaretçi & Coğrafi Konum Logları (Ülke / Şehir / Gezilen Bölümler)
    son_24 = timezone.now() - timedelta(hours=24)
    ziyaret_qs = ZiyaretGunlugu.objects.select_related('kullanici').order_by('-tarih')
    ziyaret_arama = (request.GET.get('zq') or '').strip()
    if ziyaret_arama:
        ziyaret_qs = ziyaret_qs.filter(
            Q(ulke__icontains=ziyaret_arama) |
            Q(sehir__icontains=ziyaret_arama) |
            Q(sayfa_basligi__icontains=ziyaret_arama) |
            Q(sayfa__icontains=ziyaret_arama) |
            Q(kullanici__username__icontains=ziyaret_arama) |
            Q(ip_ozet__icontains=ziyaret_arama)
        )
    ziyaret_kayitlari = ziyaret_qs[:100]
    ziyaret_24 = ZiyaretGunlugu.objects.filter(tarih__gte=son_24)
    ziyaret_ozet = {
        'toplam_24': ziyaret_24.count(),
        'tekil_24': ziyaret_24.values('oturum_anahtari').distinct().count(),
        'uye_24': ziyaret_24.filter(kullanici__isnull=False).values('kullanici').distinct().count(),
        'genel_toplam': ZiyaretGunlugu.objects.count(),
        'ulkeler': list(
            ZiyaretGunlugu.objects.exclude(ulke='')
            .values('ulke', 'ulke_kodu').annotate(adet=Count('id')).order_by('-adet')[:10]
        ),
        'sehirler': list(
            ZiyaretGunlugu.objects.exclude(sehir='')
            .values('sehir', 'ulke').annotate(adet=Count('id')).order_by('-adet')[:10]
        ),
        'bolumler': list(
            ZiyaretGunlugu.objects.exclude(sayfa_basligi='')
            .values('sayfa_basligi').annotate(adet=Count('id')).order_by('-adet')[:10]
        ),
        'cihazlar': list(
            ZiyaretGunlugu.objects.values('cihaz').annotate(adet=Count('id')).order_by('-adet')[:6]
        ),
    }

    return render(request, 'core/yonetim_dashboard.html', {
        'aktif_sekme': aktif_sekme,
        'arama': arama,
        'ziyaret_arama': ziyaret_arama,
        'durum_filtre': durum_filtre,
        'istatistikler': istatistikler,
        'ogrenci_belgeleri': ogrenci_belgeleri,
        'sicil_belgeleri': sicil_belgeleri,
        'otomatik_onaylananlar': otomatik_onaylananlar,
        'kullanicilar': kullanicilar,
        'ilanlar': ilanlar,
        'sikayetler': sikayetler,
        'itirazlar': itirazlar,
        'islem_gecmisi': islem_gecmisi,
        'ziyaret_kayitlari': ziyaret_kayitlari,
        'ziyaret_ozet': ziyaret_ozet,
        'hesap_durumlari': Kullanici.HESAP_DURUMLARI,
        'yonetici_rolleri': Kullanici.YONETICI_ROLLERI,
    })


@require_POST
@login_required(login_url='/giris/')
def yonetim_belge_karar(request, tur, pk):
    if not yonetici_yetkili_mi(request.user, {'BELGE', 'SUPER'}):
        return HttpResponseForbidden("Belge inceleme yetkiniz bulunmuyor.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    karar = request.POST.get('karar', '')
    not_metni = (request.POST.get('not') or '').strip()

    if tur == 'ogrenci':
        belge = get_object_or_404(OgrenciBelgesi, pk=pk)
        etiket = "Öğrenci Belgesi"
    elif tur == 'sicil':
        belge = get_object_or_404(SicilBelgesi, pk=pk)
        etiket = "Adli Sicil Belgesi"
    else:
        raise Http404("Geçersiz belge türü.")

    if karar == 'onayla':
        belge.onay_durumu = True
        belge.durum = 'Onaylandı'
        belge.resmi_dogrulandi = True
        belge.yonetici_notu = not_metni or 'Yönetici tarafından doğrulandı.'
        belge.save()
        if tur == 'sicil':
            sicil_onay_maili_gonder(request, belge)
        hesap_durumu_guncelle(belge.kullanici, request=request)
        yonetici_islem_logla(request.user, f"{etiket} onaylandı", tur, pk, belge.yonetici_notu, request)
        messages.success(request, f"✅ @{belge.kullanici.username} kullanıcısının {etiket} onaylandı.")
    elif karar == 'yeniden':
        belge.onay_durumu = False
        belge.durum = 'Yeniden Belge Gerekli'
        belge.yonetici_notu = not_metni or 'Lütfen güncel ve barkodlu PDF belgenizi tekrar yükleyin.'
        belge.save()
        belge.kullanici.hesap_durumu = 'Yeniden belge gerekli'
        belge.kullanici.durum_notu = belge.yonetici_notu
        belge.kullanici.save(update_fields=['hesap_durumu', 'durum_notu'])
        basvuru_durumu_maili_gonder(request, belge.kullanici, f"{etiket} Yeniden Yükleme Talebi", belge.yonetici_notu)
        yonetici_islem_logla(request.user, f"{etiket} yeniden istendi", tur, pk, belge.yonetici_notu, request)
        messages.warning(request, f"🔁 @{belge.kullanici.username} için yeniden belge istendi.")
    elif karar == 'reddet':
        belge.onay_durumu = False
        belge.durum = 'Reddedildi'
        belge.yonetici_notu = not_metni or 'Belge doğrulama kriterlerini karşılamadı. İtiraz edebilirsiniz.'
        belge.save()
        belge.kullanici.hesap_durumu = 'Reddedildi'
        belge.kullanici.durum_notu = belge.yonetici_notu
        belge.kullanici.save(update_fields=['hesap_durumu', 'durum_notu'])
        basvuru_durumu_maili_gonder(request, belge.kullanici, f"{etiket} Değerlendirme Sonucu", belge.yonetici_notu + " İtiraz hakkınızı Başvuru Durumu panelinden kullanabilirsiniz.")
        yonetici_islem_logla(request.user, f"{etiket} reddedildi", tur, pk, belge.yonetici_notu, request)
        messages.error(request, f"❌ @{belge.kullanici.username} belgesi reddedildi (itiraz hakkı açık).")
    elif karar == 'pdf_temizle':
        # KVKK: Onay/değerlendirme sonrası ham PDF'i diskten kalıcı olarak sil (yalnızca doğrulama sonucu kalır)
        if tur == 'ogrenci' and belge.dosya:
            belge.dosya.delete(save=False)
        elif tur == 'sicil':
            if belge.private_dosya:
                belge.private_dosya.delete(save=False)
            if belge.dosya:
                belge.dosya.delete(save=False)
        belge.icerik_temizlendi = True
        belge.save()
        yonetici_islem_logla(request.user, f"{etiket} ham PDF temizlendi (KVKK)", tur, pk, "Belge içeriği diskten silindi.", request)
        messages.info(request, "🧹 Ham PDF dosyası KVKK gereği diskten kalıcı olarak silindi (onay kaydı korundu).")

    return redirect('/yonetim/?sekme=kuyruk')


@require_POST
@login_required(login_url='/giris/')
def yonetim_kullanici_islem(request, pk):
    if not yonetici_yetkili_mi(request.user, {'SUPER', 'SIKAYET'}):
        return HttpResponseForbidden("Kullanıcı yönetimi yetkiniz bulunmuyor.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    hedef = get_object_or_404(Kullanici, pk=pk)
    aksiyon = request.POST.get('aksiyon', '')
    not_metni = (request.POST.get('not') or '').strip()

    # Kritik işlemlerde (askıya alma / kapatma / rol değiştirme) yönetici şifresiyle ek doğrulama
    if aksiyon in ('askiya_al', 'kapat', 'rol_degistir'):
        onay_sifre = request.POST.get('yonetici_sifresi', '')
        if not request.user.check_password(onay_sifre):
            messages.error(request, "🔐 Kritik işlem reddedildi: Yönetici şifrenizi doğru girmelisiniz.")
            return redirect('/yonetim/?sekme=kullanicilar')

    if aksiyon == 'askiya_al':
        if hedef == request.user:
            messages.error(request, "Kendi hesabınızı askıya alamazsınız.")
            return redirect('/yonetim/?sekme=kullanicilar')
        hedef.hesap_durumu = 'Askıya alındı'
        hedef.is_active = False
        hedef.durum_notu = not_metni or 'Hesabınız yönetici tarafından geçici olarak askıya alındı.'
        hedef.save(update_fields=['hesap_durumu', 'is_active', 'durum_notu'])
        basvuru_durumu_maili_gonder(request, hedef, "Hesabınız Askıya Alındı", hedef.durum_notu)
        yonetici_islem_logla(request.user, "Kullanıcı askıya alındı", "Kullanici", hedef.id, hedef.durum_notu, request)
        messages.warning(request, f"⏸️ @{hedef.username} hesabı askıya alındı.")
    elif aksiyon == 'kapat':
        if hedef == request.user:
            messages.error(request, "Kendi hesabınızı kapatamazsınız.")
            return redirect('/yonetim/?sekme=kullanicilar')
        hedef.hesap_durumu = 'Reddedildi'
        hedef.is_active = False
        hedef.durum_notu = not_metni or 'Hesabınız yönetici tarafından kapatıldı.'
        hedef.save(update_fields=['hesap_durumu', 'is_active', 'durum_notu'])
        yonetici_islem_logla(request.user, "Kullanıcı hesabı kapatıldı", "Kullanici", hedef.id, hedef.durum_notu, request)
        messages.error(request, f"🚫 @{hedef.username} hesabı kapatıldı.")
    elif aksiyon == 'aktiflestir':
        hedef.is_active = True
        hedef.hesap_durumu = 'Onaylandı'
        hedef.durum_notu = not_metni or 'Hesabınız yeniden aktif edildi.'
        hedef.save(update_fields=['is_active', 'hesap_durumu', 'durum_notu'])
        basvuru_durumu_maili_gonder(request, hedef, "Hesabınız Onaylandı / Aktif Edildi", hedef.durum_notu)
        yonetici_islem_logla(request.user, "Kullanıcı aktifleştirildi", "Kullanici", hedef.id, hedef.durum_notu, request)
        messages.success(request, f"✅ @{hedef.username} hesabı aktifleştirildi.")
    elif aksiyon == 'rol_degistir':
        yeni_rol = request.POST.get('yonetici_rolu', 'YOK')
        if yeni_rol in dict(Kullanici.YONETICI_ROLLERI):
            hedef.yonetici_rolu = yeni_rol
            hedef.is_staff = (yeni_rol != 'YOK')
            hedef.save(update_fields=['yonetici_rolu', 'is_staff'])
            yonetici_islem_logla(request.user, f"Yönetici rolü güncellendi -> {yeni_rol}", "Kullanici", hedef.id, request=request)
            messages.success(request, f"🛡️ @{hedef.username} rolü '{yeni_rol}' olarak güncellendi.")

    return redirect('/yonetim/?sekme=kullanicilar')


@require_POST
@login_required(login_url='/giris/')
def yonetim_ilan_islem(request, pk):
    if not yonetici_yetkili_mi(request.user, {'ILAN', 'SUPER'}):
        return HttpResponseForbidden("İlan moderasyon yetkiniz bulunmuyor.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    ilan = get_object_or_404(Ilan, pk=pk)
    aksiyon = request.POST.get('aksiyon', '')
    not_metni = (request.POST.get('not') or '').strip()

    if aksiyon == 'onayla':
        ilan.yayin_durumu = 'Yayında'
        ilan.is_active = True
        ilan.yonetici_notu = not_metni
        ilan.save(update_fields=['yayin_durumu', 'is_active', 'yonetici_notu'])
        basvuru_durumu_maili_gonder(request, ilan.kullanici, f"İlanınız Yayında: {ilan.baslik}", "İlanınız yönetici onayından geçti ve yayına alındı.")
        yonetici_islem_logla(request.user, "İlan onaylandı ve yayına alındı", "Ilan", ilan.id, ilan.baslik, request)
        messages.success(request, f"✅ '{ilan.baslik}' ilanı onaylandı ve yayına alındı.")
    elif aksiyon == 'reddet':
        ilan.yayin_durumu = 'Reddedildi'
        ilan.is_active = False
        ilan.yonetici_notu = not_metni or 'İlan güvenlik/içerik kurallarına uygun bulunmadı.'
        ilan.save(update_fields=['yayin_durumu', 'is_active', 'yonetici_notu'])
        basvuru_durumu_maili_gonder(request, ilan.kullanici, f"İlanınız Yayınlanmadı: {ilan.baslik}", ilan.yonetici_notu)
        yonetici_islem_logla(request.user, "İlan reddedildi", "Ilan", ilan.id, ilan.yonetici_notu, request)
        messages.warning(request, f"❌ '{ilan.baslik}' ilanı reddedildi.")
    elif aksiyon == 'kaldir':
        baslik = ilan.baslik
        ilan.is_active = False
        ilan.yayin_durumu = 'Reddedildi'
        ilan.save(update_fields=['is_active', 'yayin_durumu'])
        yonetici_islem_logla(request.user, "İlan yayından kaldırıldı", "Ilan", ilan.id, baslik, request)
        messages.info(request, f"🗑️ '{baslik}' ilanı yayından kaldırıldı.")

    return redirect('/yonetim/?sekme=ilanlar')


@require_POST
@login_required(login_url='/giris/')
def yonetim_itiraz_karar(request, pk):
    if not yonetici_yetkili_mi(request.user, {'SIKAYET', 'BELGE', 'SUPER'}):
        return HttpResponseForbidden("İtiraz değerlendirme yetkiniz bulunmuyor.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    itiraz = get_object_or_404(Itiraz, pk=pk)
    karar = request.POST.get('karar', '')
    yanit = (request.POST.get('yanit') or '').strip()

    if karar == 'kabul':
        itiraz.durum = 'Kabul Edildi'
        itiraz.yonetici_yaniti = yanit or 'İtirazınız incelendi ve kabul edildi.'
        itiraz.sonuc_tarihi = timezone.now()
        itiraz.save()
        itiraz.kullanici.hesap_durumu = 'İncelemede'
        itiraz.kullanici.is_active = True
        itiraz.kullanici.save(update_fields=['hesap_durumu', 'is_active'])
        basvuru_durumu_maili_gonder(request, itiraz.kullanici, "İtirazınız Kabul Edildi", itiraz.yonetici_yaniti)
        yonetici_islem_logla(request.user, "Kullanıcı itirazı kabul edildi", "Itiraz", itiraz.id, itiraz.yonetici_yaniti, request)
        messages.success(request, f"✅ @{itiraz.kullanici.username} itirazı kabul edildi.")
    elif karar == 'reddet':
        itiraz.durum = 'Reddedildi'
        itiraz.yonetici_yaniti = yanit or 'İtirazınız değerlendirildi ancak mevcut karar korundu.'
        itiraz.sonuc_tarihi = timezone.now()
        itiraz.save()
        basvuru_durumu_maili_gonder(request, itiraz.kullanici, "İtiraz Değerlendirme Sonucu", itiraz.yonetici_yaniti)
        yonetici_islem_logla(request.user, "Kullanıcı itirazı reddedildi", "Itiraz", itiraz.id, itiraz.yonetici_yaniti, request)
        messages.info(request, f"İtiraz sonuçlandırıldı.")

    return redirect('/yonetim/?sekme=sikayet_itiraz')


@require_POST
@login_required(login_url='/giris/')
def yonetim_sikayet_coz(request, pk):
    if not yonetici_yetkili_mi(request.user, {'SIKAYET', 'SUPER'}):
        return HttpResponseForbidden("Şikâyet yönetimi yetkiniz bulunmuyor.")
    if _yonetici_2fa_gerekli_mi(request):
        return redirect('yonetim_2fa')

    s = get_object_or_404(Sikayet, pk=pk)
    aksiyon = request.POST.get('aksiyon', 'coz')
    if aksiyon == 'ilani_kaldir' and s.ilan:
        s.ilan.is_active = False
        s.ilan.yayin_durumu = 'Reddedildi'
        s.ilan.save(update_fields=['is_active', 'yayin_durumu'])
    s.durum = 'Çözüldü'
    s.save(update_fields=['durum'])
    yonetici_islem_logla(request.user, f"Şikâyet çözüldü ({aksiyon})", "Sikayet", s.id, s.neden, request)
    messages.success(request, "✅ Şikâyet kaydı çözüldü olarak işaretlendi.")
    return redirect('/yonetim/?sekme=sikayet_itiraz')


@login_required(login_url='/giris/')
def korumali_belge_goruntule(request, tur, pk):
    """
    Hassas PDF belgelerini (Öğrenci / Adli Sicil) herkese açık URL yerine
    yalnızca belge sahibine veya yetkili yöneticiye güvenli biçimde sunar.
    """
    if tur == 'ogrenci':
        belge = get_object_or_404(OgrenciBelgesi, pk=pk)
        dosya = belge.dosya
    elif tur == 'sicil':
        belge = get_object_or_404(SicilBelgesi, pk=pk)
        dosya = belge.private_dosya or belge.dosya
    else:
        raise Http404("Belge bulunamadı.")

    yetkili = (request.user == belge.kullanici) or yonetici_yetkili_mi(request.user, {'BELGE', 'SUPER'})
    if not yetkili:
        return HttpResponseForbidden("Bu belgeye erişim yetkiniz bulunmuyor.")

    if not dosya or belge.icerik_temizlendi or not os.path.exists(dosya.path):
        raise Http404("Belge dosyası mevcut değil veya KVKK gereği temizlenmiş.")

    if request.user != belge.kullanici:
        yonetici_islem_logla(request.user, f"Hassas {tur} belgesi görüntülendi", tur, pk, f"Sahibi: @{belge.kullanici.username}", request)

    with open(dosya.path, 'rb') as f:
        cozulmus_pdf = bayt_coz(f.read())

    resp = HttpResponse(cozulmus_pdf, content_type='application/pdf')
    resp['Content-Disposition'] = f'inline; filename="{tur}_{pk}.pdf"'
    resp['Cache-Control'] = 'no-store, private, max-age=0'
    return resp
