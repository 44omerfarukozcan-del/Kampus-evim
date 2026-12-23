from datetime import timedelta
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from .encryption import EncryptedCharField
from .security import private_doc_storage


# 1. KULLANICI MODELİ (.edu.tr, WhatsApp OTP, 9 Hesap Durumu, Yönetici Rolü & 2FA)
class Kullanici(AbstractUser):
    HESAP_DURUMLARI = (
        ('E-posta bekleniyor', 'E-posta bekleniyor'),
        ('Telefon bekleniyor', 'Telefon bekleniyor'),
        ('Belge bekleniyor', 'Belge bekleniyor'),
        ('Adli sicil bekleniyor', 'Adli sicil bekleniyor'),
        ('İncelemede', 'İncelemede'),
        ('Onaylandı', 'Onaylandı'),
        ('Yeniden belge gerekli', 'Yeniden belge gerekli'),
        ('Reddedildi', 'Reddedildi'),
        ('Askıya alındı', 'Askıya alındı'),
    )
    YONETICI_ROLLERI = (
        ('YOK', 'Standart Öğrenci'),
        ('BELGE', 'Belge Doğrulama Yöneticisi'),
        ('ILAN', 'İlan Moderasyon Yöneticisi'),
        ('SIKAYET', 'Şikâyet ve İtiraz Yöneticisi'),
        ('SUPER', 'Süper Yönetici'),
    )

    # Mevcut e-posta doğrulama alanları (korundu)
    dogrulama_kodu = models.CharField(max_length=6, blank=True, null=True)
    eposta_dogrulandi = models.BooleanField(default=False)

    # Yeni: 9 aşamalı hesap durumu ve otomatik onay
    hesap_durumu = models.CharField(
        max_length=35, choices=HESAP_DURUMLARI, default='Onaylandı',
        db_index=True, verbose_name="Hesap Durumu"
    )
    durum_notu = models.TextField(blank=True, default='', verbose_name="Durum / Yönetici Notu")
    otomatik_onaylandi = models.BooleanField(default=False, verbose_name="Otomatik Onaylandı mı?")

    # Yeni: WhatsApp 6 haneli OTP doğrulama alanları (Telefon veritabanında AES/Fernet şifreli saklanır)
    telefon_numarasi_dogrulama = EncryptedCharField(max_length=255, blank=True, default='', verbose_name="Doğrulama Telefonu")
    telefon_dogrulandi = models.BooleanField(default=False, verbose_name="WhatsApp Telefon Doğrulandı mı?")
    whatsapp_kod = models.CharField(max_length=6, blank=True, null=True)
    whatsapp_kod_son_tarih = models.DateTimeField(blank=True, null=True)
    whatsapp_deneme_sayisi = models.PositiveSmallIntegerField(default=0)
    whatsapp_gonderim_sayisi = models.PositiveSmallIntegerField(default=0)
    whatsapp_son_gonderim = models.DateTimeField(blank=True, null=True)

    # Yeni: Rol bazlı yönetici yetkisi & 2FA
    yonetici_rolu = models.CharField(
        max_length=20, choices=YONETICI_ROLLERI, default='YOK',
        verbose_name="Yönetici Rolü"
    )
    yonetici_2fa_kod = models.CharField(max_length=6, blank=True, null=True)
    yonetici_2fa_son_tarih = models.DateTimeField(blank=True, null=True)

    # Tek cihaz oturum kilidi (Single Active Session)
    aktif_oturum_anahtari = models.CharField(
        max_length=64, blank=True, default='',
        verbose_name="Aktif Oturum Anahtarı"
    )

    @property
    def okunmamis_mesaj_sayisi(self):
        if not hasattr(self, '_cache_okunmamis_mesaj_sayisi'):
            self._cache_okunmamis_mesaj_sayisi = self.alinan_mesajlar.filter(okundu=False).count()
        return self._cache_okunmamis_mesaj_sayisi

    @property
    def okunmamis_mesajlar_son(self):
        if not hasattr(self, '_cache_okunmamis_mesajlar_son'):
            self._cache_okunmamis_mesajlar_son = list(
                self.alinan_mesajlar.filter(okundu=False).select_related('gonderen').order_by('-tarih')[:5]
            )
        return self._cache_okunmamis_mesajlar_son

    @property
    def bekleyen_sorular_son(self):
        if not hasattr(self, '_cache_bekleyen_sorular_son'):
            self._cache_bekleyen_sorular_son = list(
                IlanSoru.objects.filter(
                    ilan__kullanici=self
                ).filter(
                    models.Q(cevap_metni__isnull=True) | models.Q(cevap_metni='')
                ).exclude(soran=self).select_related('ilan', 'soran').order_by('-olusturulma_tarihi')[:5]
            )
        return self._cache_bekleyen_sorular_son

    @property
    def bekleyen_soru_sayisi(self):
        if not hasattr(self, '_cache_bekleyen_soru_sayisi'):
            self._cache_bekleyen_soru_sayisi = IlanSoru.objects.filter(
                ilan__kullanici=self
            ).filter(
                models.Q(cevap_metni__isnull=True) | models.Q(cevap_metni='')
            ).exclude(soran=self).count()
        return self._cache_bekleyen_soru_sayisi

    @property
    def toplam_bildirim_sayisi(self):
        return self.okunmamis_mesaj_sayisi + self.bekleyen_soru_sayisi

    @property
    def favori_sayisi(self):
        if not hasattr(self, '_cache_favori_sayisi'):
            self._cache_favori_sayisi = self.favoriler.count()
        return self._cache_favori_sayisi


BELGE_DURUMLARI = (
    ('Beklemede', 'Beklemede'),
    ('İncelemede', 'İncelemede'),
    ('Otomatik Onaylandı', 'Otomatik Onaylandı'),
    ('Onaylandı', 'Onaylandı'),
    ('Yeniden Belge Gerekli', 'Yeniden Belge Gerekli'),
    ('Reddedildi', 'Reddedildi'),
)


# 2A. ÖĞRENCİ BELGESİ DOĞRULAMA MODELİ (Özel Korumalı Klasörde Saklanır)
class OgrenciBelgesi(models.Model):
    kullanici = models.OneToOneField(Kullanici, on_delete=models.CASCADE, related_name='ogrenci_belgesi')
    dosya = models.FileField(storage=private_doc_storage, upload_to='ogrenci_belgeleri/', blank=True, null=True)
    yuklenme_tarihi = models.DateTimeField(auto_now_add=True)
    guncellenme_tarihi = models.DateTimeField(auto_now=True)

    barkod_no = EncryptedCharField(max_length=255, blank=True, default='', verbose_name="e-Devlet Barkod/QR No")
    universite = models.CharField(max_length=150, blank=True, default='', verbose_name="Üniversite")
    ogrencilik_durumu = models.CharField(max_length=60, blank=True, default='', verbose_name="Öğrencilik Durumu")
    belge_tarihi = models.DateField(blank=True, null=True, verbose_name="Belge Düzenlenme Tarihi")
    cikarilan_ad_soyad = EncryptedCharField(max_length=255, blank=True, default='', verbose_name="Belgedeki Ad Soyad")
    ad_eslesti = models.BooleanField(default=False, verbose_name="Ad-Soyad Eşleşti mi?")
    resmi_dogrulandi = models.BooleanField(default=False, verbose_name="Resmî Barkod Doğrulandı mı?")
    ai_ozet = models.TextField(blank=True, default='', verbose_name="OCR / Yapay Zekâ İnceleme Özeti")

    durum = models.CharField(max_length=30, choices=BELGE_DURUMLARI, default='İncelemede', db_index=True)
    onay_durumu = models.BooleanField(default=False, verbose_name="Onaylandı mı?")
    yonetici_notu = models.TextField(blank=True, default='', verbose_name="Yönetici Notu")
    icerik_temizlendi = models.BooleanField(default=False, verbose_name="Ham PDF Silindi mi?")

    class Meta:
        verbose_name = "Öğrenci Belgesi"
        verbose_name_plural = "Öğrenci Belgeleri"

    def __str__(self):
        return f"{self.kullanici.username} Öğrenci Belgesi ({self.durum})"


# 2B. ADLİ SİCİL BELGESİ MODELİ (Adli Sicil & Arşiv Kaydı Ayrı Değerlendirme + Korumalı Depolama)
class SicilBelgesi(models.Model):
    kullanici = models.OneToOneField(Kullanici, on_delete=models.CASCADE)
    # Eski alan geriye dönük uyumluluk için korunur; yeni yüklemeler private_dosya içine alınır
    dosya = models.FileField(upload_to='sicil_belgeleri/', blank=True, null=True)
    private_dosya = models.FileField(storage=private_doc_storage, upload_to='sicil_belgeleri/', blank=True, null=True)
    yuklenme_tarihi = models.DateTimeField(auto_now_add=True)
    onay_durumu = models.BooleanField(default=False, verbose_name="Belge Onaylandı mı?")

    barkod_no = EncryptedCharField(max_length=255, blank=True, default='', verbose_name="e-Devlet Barkod No")
    belge_tarihi = models.DateField(blank=True, null=True, verbose_name="Belge Tarihi")
    cikarilan_ad_soyad = EncryptedCharField(max_length=255, blank=True, default='', verbose_name="Belgedeki Ad Soyad")
    ad_eslesti = models.BooleanField(default=False, verbose_name="Ad-Soyad Eşleşti mi?")
    adli_sicil_temiz = models.BooleanField(blank=True, null=True, verbose_name="Adli Sicil Kaydı Temiz mi?")
    arsiv_kaydi_temiz = models.BooleanField(blank=True, null=True, verbose_name="Arşiv Kaydı Temiz mi?")
    resmi_dogrulandi = models.BooleanField(default=False, verbose_name="Resmî Barkod Doğrulandı mı?")
    ai_ozet = models.TextField(blank=True, default='', verbose_name="OCR / Yapay Zekâ Değerlendirmesi")
    durum = models.CharField(max_length=30, choices=BELGE_DURUMLARI, default='İncelemede', db_index=True)
    yonetici_notu = models.TextField(blank=True, default='', verbose_name="Yönetici Notu")
    icerik_temizlendi = models.BooleanField(default=False, verbose_name="Ham PDF Silindi mi?")

    def __str__(self):
        return f"{self.kullanici.username} Sicil Belgesi ({self.durum})"

    @property
    def aktif_dosya_var(self):
        return bool(self.private_dosya or self.dosya) and not self.icerik_temizlendi


# 3. KULLANICI PROFİLİ MODELİ (Gizli Telefon, Güven Skoru ve Çok Kriterli Eşleşme)
class KullaniciProfili(models.Model):
    SIGARA_SECENEKLERI = (('Evet', 'Evet'), ('Hayır', 'Hayır'), ('Fark Etmez', 'Fark Etmez'))
    UYKU_SECENEKLERI = (('Erken Yatarım', 'Erken Yatarım'), ('Gece Kuşuyum', 'Gece Kuşuyum'), ('Esnek', 'Esnek'))
    EVCIL_SECENEKLERI = (('Var / Severim', 'Var / Severim'), ('İstemiyorum', 'İstemiyorum'), ('Fark Etmez', 'Fark Etmez'))
    TEMIZLIK_SECENEKLERI = (('Çok Titizim', 'Çok Titizim'), ('Orta / Normal', 'Orta / Normal'), ('Rahatım', 'Rahatım'))
    MISAFIR_SECENEKLERI = (
        ('Sık Ağırlayabilirim', 'Sık Ağırlayabilirim'),
        ('Ara Sıra / Haberli', 'Ara Sıra / Haberli'),
        ('Misafir İstemiyorum', 'Misafir İstemiyorum'),
    )
    KISI_SAYISI_SECENEKLERI = (
        ('Fark Etmez', 'Fark Etmez'),
        ('2 Kişi', '2 Kişi'),
        ('3 Kişi', '3 Kişi'),
        ('4+ Kişi', '4+ Kişi'),
    )

    kullanici = models.OneToOneField(Kullanici, on_delete=models.CASCADE, related_name='profil')
    telefon_numarasi = EncryptedCharField(max_length=255, blank=True, null=True)
    telefon_gizli = models.BooleanField(default=True, verbose_name="Telefon Numarasını Gizli Tut")
    profil_resmi = models.ImageField(upload_to='profil_resimleri/', default='profil_resimleri/default.png', blank=True, null=True)

    # Eşleşme Kriterleri
    bolum = models.CharField(max_length=100, blank=True, null=True, verbose_name="Okuduğunuz Bölüm")
    sigara_kullanimi = models.CharField(max_length=20, choices=SIGARA_SECENEKLERI, default='Fark Etmez')
    uyku_duzeni = models.CharField(max_length=20, choices=UYKU_SECENEKLERI, default='Esnek')
    evcil_hayvan = models.CharField(max_length=20, choices=EVCIL_SECENEKLERI, default='Fark Etmez')
    temizlik_aliskanligi = models.CharField(max_length=20, choices=TEMIZLIK_SECENEKLERI, default='Orta / Normal')
    misafir_tercihi = models.CharField(max_length=30, choices=MISAFIR_SECENEKLERI, default='Ara Sıra / Haberli', verbose_name="Misafir Ağırlama Tercihi")
    tercih_kisi_sayisi = models.CharField(max_length=20, choices=KISI_SAYISI_SECENEKLERI, default='Fark Etmez', verbose_name="Evdeki Kişi Sayısı Tercihi")
    tercih_ilce = models.CharField(max_length=50, blank=True, default='', verbose_name="Tercih Edilen İlçe")
    tercih_kampus = models.CharField(max_length=80, blank=True, default='', verbose_name="Yakın Olmak İstenen Kampüs")
    min_butce = models.PositiveIntegerField(blank=True, null=True, verbose_name="Min. Bütçe (TL)")
    max_butce = models.PositiveIntegerField(blank=True, null=True, verbose_name="Maks. Bütçe (TL)")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.profil_resmi and 'default.png' not in str(self.profil_resmi.name):
            try:
                from .image_utils import gorsel_dosyasini_optimize_et
                gorsel_dosyasini_optimize_et(self.profil_resmi.path, max_kenar=480, kalite=82, min_boyut_kb=35)
            except Exception:
                pass

    def __str__(self):
        return f"{self.kullanici.username} Profili"

    @property
    def guven_skoru(self):
        skor = 0
        if self.kullanici.email and self.kullanici.email.endswith('.edu.tr') and (self.kullanici.eposta_dogrulandi or self.kullanici.is_staff):
            skor += 35
        if self.kullanici.telefon_dogrulandi or self.telefon_numarasi:
            skor += 15 if self.kullanici.telefon_dogrulandi else 10
        try:
            ob = self.kullanici.ogrenci_belgesi
            if ob and ob.onay_durumu:
                skor += 10
        except Exception:
            pass
        try:
            belge = self.kullanici.sicilbelgesi
            if belge and (belge.private_dosya or belge.dosya or belge.onay_durumu):
                if belge.onay_durumu:
                    skor += 35
                else:
                    skor += 15
        except Exception:
            pass
        if self.profil_resmi and 'default.png' not in self.profil_resmi.name:
            skor += 10
        return min(skor, 100)

    def eslesme_puani_hesapla(self, diger_profil, ilan=None):
        """Yaşam alışkanlıkları, misafir, kişi sayısı, bütçe ve konum kriterleriyle %0-100 uyum hesaplar."""
        if not diger_profil:
            return 0

        # Temel 4 yaşam kriteri + misafir tercihi (toplam 100 puan)
        puan = 0
        if self.sigara_kullanimi == diger_profil.sigara_kullanimi:
            puan += 22
        elif 'Fark Etmez' in [self.sigara_kullanimi, diger_profil.sigara_kullanimi]:
            puan += 14

        if self.uyku_duzeni == diger_profil.uyku_duzeni:
            puan += 22
        elif 'Esnek' in [self.uyku_duzeni, diger_profil.uyku_duzeni]:
            puan += 14

        if self.evcil_hayvan == diger_profil.evcil_hayvan:
            puan += 20
        elif 'Fark Etmez' in [self.evcil_hayvan, diger_profil.evcil_hayvan]:
            puan += 13

        if self.temizlik_aliskanligi == diger_profil.temizlik_aliskanligi:
            puan += 20
        elif 'Orta / Normal' in [self.temizlik_aliskanligi, diger_profil.temizlik_aliskanligi]:
            puan += 13

        if self.misafir_tercihi == diger_profil.misafir_tercihi:
            puan += 16
        elif 'Ara Sıra / Haberli' in [self.misafir_tercihi, diger_profil.misafir_tercihi]:
            puan += 10

        # İlan bağlamı varsa bütçe, konum/kampüs ve kişi sayısı uyumuyla ince ayar yap
        if ilan is not None:
            ek_puan = 0
            ek_maks = 0
            if self.max_butce:
                ek_maks += 12
                fiyat = float(ilan.fiyat or 0)
                min_b = float(self.min_butce or 0)
                if min_b <= fiyat <= float(self.max_butce):
                    ek_puan += 12
                elif fiyat <= float(self.max_butce) * 1.15:
                    ek_puan += 6
            if self.tercih_ilce:
                ek_maks += 8
                if ilan.ilce == self.tercih_ilce:
                    ek_puan += 8
            if self.tercih_kampus:
                ek_maks += 8
                if ilan.kampus_yakinligi == self.tercih_kampus:
                    ek_puan += 8
            if self.tercih_kisi_sayisi and self.tercih_kisi_sayisi != 'Fark Etmez':
                ek_maks += 6
                kisi = ilan.evde_yasayan_kisi or 2
                eslesti = (
                    (self.tercih_kisi_sayisi == '2 Kişi' and kisi == 2) or
                    (self.tercih_kisi_sayisi == '3 Kişi' and kisi == 3) or
                    (self.tercih_kisi_sayisi == '4+ Kişi' and kisi >= 4)
                )
                if eslesti:
                    ek_puan += 6
            if ek_maks > 0:
                puan = round(((puan + ek_puan) / (100 + ek_maks)) * 100)

        return max(0, min(int(puan), 100))


# 4. İLAN MODELİ (Depozito, Aidat, Kişi Sayısı, 30 Gün Süre, Onay & Risk Analizi Dahil)
class Ilan(models.Model):
    ILAN_TURLERI = (
        ('Oda Arayan', 'Oda Arayan'),
        ('Ev Arkadaşı Arayan', 'Ev Arkadaşı Arayan'),
    )
    ILCE_SECENEKLERI = (
        ('Atakum', 'Atakum'),
        ('İlkadım', 'İlkadım'),
        ('Canik', 'Canik'),
        ('19 Mayıs (Ballıca)', '19 Mayıs (Ballıca)'),
        ('Tekkeköy', 'Tekkeköy'),
        ('Diğer', 'Diğer'),
    )
    KAMPUS_SECENEKLERI = (
        ('Samsun Üni. Canik Kampüsü', 'Samsun Üni. Canik Kampüsü'),
        ('Samsun Üni. Ballıca Kampüsü', 'Samsun Üni. Ballıca Kampüsü'),
        ('OMÜ Kurupelit Kampüsü', 'OMÜ Kurupelit Kampüsü'),
        ('Tramvay Hattı / Merkez', 'Tramvay Hattı / Merkez'),
        ('Diğer', 'Diğer'),
    )
    YAYIN_DURUMLARI = (
        ('Onay Bekliyor', 'Onay Bekliyor'),
        ('Yayında', 'Yayında'),
        ('Reddedildi', 'Reddedildi'),
        ('Süresi Doldu', 'Süresi Doldu'),
    )

    kullanici = models.ForeignKey(Kullanici, on_delete=models.CASCADE)
    baslik = models.CharField(max_length=120)
    aciklama = models.TextField()
    ilan_turu = models.CharField(max_length=50, choices=ILAN_TURLERI)
    ilce = models.CharField(max_length=50, choices=ILCE_SECENEKLERI, default='Atakum', verbose_name="İlçe / Semt")
    mahalle = models.CharField(max_length=80, blank=True, default='', verbose_name="Mahalle / Sokak Özeti")
    kampus_yakinligi = models.CharField(max_length=80, choices=KAMPUS_SECENEKLERI, default='Samsun Üni. Canik Kampüsü', verbose_name="Yakın Kampüs")
    fiyat = models.DecimalField(max_digits=10, decimal_places=2)
    depozito = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="Depozito (TL)")
    aidat = models.DecimalField(max_digits=8, decimal_places=2, blank=True, null=True, verbose_name="Aylık Aidat (TL)")
    oda_sayisi = models.CharField(max_length=20)
    evde_yasayan_kisi = models.PositiveSmallIntegerField(default=2, verbose_name="Evde Yaşayan Kişi Sayısı")
    esya_durumu = models.BooleanField(default=True, verbose_name="Eşyalı")
    faturalar_dahil = models.BooleanField(default=False, verbose_name="Faturalar Dahil")
    enlem = models.FloatField(blank=True, null=True, verbose_name="Enlem (Harita)")
    boylam = models.FloatField(blank=True, null=True, verbose_name="Boylam (Harita)")
    ilan_resmi = models.ImageField(upload_to='ilan_resimleri/', blank=True, null=True, verbose_name="Kapak Görseli")
    olusturulma_tarihi = models.DateTimeField(auto_now_add=True)
    son_yayin_tarihi = models.DateTimeField(blank=True, null=True, verbose_name="Son Yayın Tarihi")
    is_active = models.BooleanField(default=True)

    # Yeni: Yönetici Onay Kapısı, Mükerrer & AI Sahtecilik Risk Tespiti
    yayin_durumu = models.CharField(max_length=25, choices=YAYIN_DURUMLARI, default='Yayında', db_index=True, verbose_name="Yayın Onay Durumu")
    yonetici_notu = models.TextField(blank=True, default='', verbose_name="Yönetici Notu")
    foto_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    risk_skoru = models.PositiveSmallIntegerField(default=0, verbose_name="AI Risk Skoru (0-100)")
    risk_notlari = models.TextField(blank=True, default='', verbose_name="Sahtecilik / Mükerrer Analiz Notları")
    mukerrer_uyari = models.BooleanField(default=False, verbose_name="Mükerrer / Kopya İlan Uyarısı")

    class Meta:
        indexes = [
            models.Index(fields=['is_active', 'yayin_durumu', '-olusturulma_tarihi'], name='ilan_aktif_yayin_tarih_idx'),
            models.Index(fields=['is_active', 'yayin_durumu', 'ilce', 'fiyat'], name='ilan_aktif_ilce_fiyat_idx'),
        ]

    def save(self, *args, **kwargs):
        if not self.son_yayin_tarihi:
            self.son_yayin_tarihi = timezone.now() + timedelta(days=30)
        super().save(*args, **kwargs)
        if self.ilan_resmi:
            try:
                from .image_utils import gorsel_dosyasini_optimize_et
                gorsel_dosyasini_optimize_et(self.ilan_resmi.path, max_kenar=1280, kalite=82, min_boyut_kb=90)
            except Exception:
                pass

    def __str__(self):
        return self.baslik

    @property
    def suresi_doldu_mu(self):
        return bool(self.son_yayin_tarihi and timezone.now() > self.son_yayin_tarihi)

    @property
    def kalan_gun(self):
        if not self.son_yayin_tarihi:
            return 30
        fark = (self.son_yayin_tarihi - timezone.now()).days
        return max(0, fark)

    @property
    def tum_fotograflar(self):
        fotolar = []
        if self.ilan_resmi:
            fotolar.append(self.ilan_resmi.url)
        ekler = sorted(self.ek_fotograflar.all(), key=lambda x: x.id)
        for ek in ekler:
            if ek.resim:
                fotolar.append(ek.resim.url)
        return fotolar

    @property
    def foto_sayisi(self):
        return (1 if self.ilan_resmi else 0) + len(self.ek_fotograflar.all())


# 4B. İLAN ÇOKLU FOTOĞRAF GALERİSİ
class IlanFotograf(models.Model):
    ilan = models.ForeignKey(Ilan, on_delete=models.CASCADE, related_name='ek_fotograflar')
    resim = models.ImageField(upload_to='ilan_resimleri/galeri/')
    foto_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    eklenme_tarihi = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.resim:
            try:
                from .image_utils import gorsel_dosyasini_optimize_et
                gorsel_dosyasini_optimize_et(self.resim.path, max_kenar=1280, kalite=82, min_boyut_kb=90)
            except Exception:
                pass

    def __str__(self):
        return f"{self.ilan.baslik} - Ek Fotoğraf #{self.id}"


# 5. İLAN ALTI SORU - CEVAP MODELİ
class IlanSoru(models.Model):
    ilan = models.ForeignKey(Ilan, on_delete=models.CASCADE, related_name='sorular')
    soran = models.ForeignKey(Kullanici, on_delete=models.CASCADE)
    soru_metni = models.TextField(verbose_name="Sorunuz")
    cevap_metni = models.TextField(blank=True, null=True, verbose_name="İlan Sahibinin Cevabı")
    olusturulma_tarihi = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.soran.username} -> {self.ilan.baslik}"


# 6. DM (ÖZEL MESAJLAŞMA) MODELİ
class Mesaj(models.Model):
    gonderen = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='gonderilen_mesajlar')
    alici = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='alinan_mesajlar')
    ilan = models.ForeignKey(Ilan, on_delete=models.SET_NULL, null=True, blank=True)
    icerik = models.TextField(verbose_name="Mesajınız")
    tarih = models.DateTimeField(auto_now_add=True)
    okundu = models.BooleanField(default=False)
    supheli_odeme_uyarisi = models.BooleanField(default=False, verbose_name="Şüpheli Kapora/Ödeme Uyarısı")

    class Meta:
        indexes = [
            models.Index(fields=['alici', 'okundu', '-tarih'], name='mesaj_alici_okundu_tarih_idx'),
            models.Index(fields=['gonderen', 'alici', 'tarih'], name='mesaj_sohbet_tarih_idx'),
        ]

    def __str__(self):
        return f"{self.gonderen.username} -> {self.alici.username}"


# 6B. KULLANICI ENGELLEME MODELİ
class Engelleme(models.Model):
    engelleyen = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='engelledikleri')
    engellenen = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='engelleyenleri')
    tarih = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('engelleyen', 'engellenen')
        verbose_name = "Engelleme"
        verbose_name_plural = "Engellenen Kullanıcılar"

    def __str__(self):
        return f"@{self.engelleyen.username} 🚫 @{self.engellenen.username}"


# 7. FAVORİ İLANLAR MODELİ
class Favori(models.Model):
    kullanici = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='favoriler')
    ilan = models.ForeignKey(Ilan, on_delete=models.CASCADE, related_name='favori_kayitlari')
    eklenme_tarihi = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('kullanici', 'ilan')
        ordering = ['-eklenme_tarihi']

    def __str__(self):
        return f"{self.kullanici.username} ❤️ {self.ilan.baslik}"


# 8. ŞİKAYET & MODERASYON MODELİ
class Sikayet(models.Model):
    NEDEN_SECENEKLERI = (
        ('Sahte / Yanıltıcı İlan', 'Sahte / Yanıltıcı İlan'),
        ('Dolandırıcılık / Kapora Şüphesi', 'Dolandırıcılık / Kapora Şüphesi'),
        ('Uygunsuz İçerik / Davranış', 'Uygunsuz İçerik / Davranış'),
        ('Spam / Taciz Mesajı', 'Spam / Taciz Mesajı'),
        ('Öğrenci Olmayan / Ticari İlan', 'Öğrenci Olmayan / Ticari İlan'),
        ('Diğer', 'Diğer'),
    )
    DURUM_SECENEKLERI = (
        ('Beklemede', 'Beklemede'),
        ('İncelendi', 'İncelendi'),
        ('Çözüldü', 'Çözüldü'),
    )

    bildiren = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='yaptigi_sikayetler')
    ilan = models.ForeignKey(Ilan, on_delete=models.CASCADE, null=True, blank=True, related_name='sikayetler')
    sikayet_edilen_kullanici = models.ForeignKey(
        Kullanici, on_delete=models.CASCADE, null=True, blank=True, related_name='aldigi_sikayetler'
    )
    neden = models.CharField(max_length=80, choices=NEDEN_SECENEKLERI, verbose_name="Şikayet Nedeni")
    aciklama = models.TextField(verbose_name="Açıklama")
    durum = models.CharField(max_length=30, choices=DURUM_SECENEKLERI, default='Beklemede')
    tarih = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-tarih']

    def __str__(self):
        hedef = self.ilan.baslik if self.ilan else (self.sikayet_edilen_kullanici.username if self.sikayet_edilen_kullanici else 'Genel')
        return f"[{self.durum}] {self.neden} -> {hedef}"


# 9. KULLANICI İTİRAZ MODELİ (İnsan İncelemesi ve İtiraz Hakkı)
class Itiraz(models.Model):
    DURUM_SECENEKLERI = (
        ('Beklemede', 'Beklemede'),
        ('Kabul Edildi', 'Kabul Edildi'),
        ('Reddedildi', 'Reddedildi'),
    )
    kullanici = models.ForeignKey(Kullanici, on_delete=models.CASCADE, related_name='itirazlar')
    konu = models.CharField(max_length=120, verbose_name="İtiraz Konusu")
    aciklama = models.TextField(verbose_name="Açıklamanız")
    durum = models.CharField(max_length=25, choices=DURUM_SECENEKLERI, default='Beklemede', db_index=True)
    yonetici_yaniti = models.TextField(blank=True, default='', verbose_name="Yönetici Değerlendirmesi")
    tarih = models.DateTimeField(auto_now_add=True)
    sonuc_tarihi = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ['-tarih']
        verbose_name = "Kullanıcı İtirazı"
        verbose_name_plural = "Kullanıcı İtirazları"

    def __str__(self):
        return f"[{self.durum}] @{self.kullanici.username} - {self.konu}"


# 10. YÖNETİCİ İŞLEM GEÇMİŞİ (AUDIT LOG)
class YoneticiIslemKaydi(models.Model):
    yonetici = models.ForeignKey(Kullanici, on_delete=models.SET_NULL, null=True, blank=True, related_name='yonetici_islemleri')
    islem = models.CharField(max_length=120, verbose_name="Yapılan İşlem")
    hedef_tipi = models.CharField(max_length=50, blank=True, default='', verbose_name="Hedef Türü")
    hedef_id = models.CharField(max_length=40, blank=True, default='', verbose_name="Hedef ID")
    detay = models.TextField(blank=True, default='', verbose_name="Detay")
    ip_adresi = models.CharField(max_length=45, blank=True, default='', verbose_name="IP Adresi")
    tarih = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-tarih']
        verbose_name = "Yönetici İşlem Kaydı"
        verbose_name_plural = "Yönetici İşlem Geçmişi"

    def __str__(self):
        ad = self.yonetici.username if self.yonetici else 'Sistem'
        return f"[{self.tarih:%d.%m %H:%M}] @{ad}: {self.islem}"


# 11. ZİYARET & AKTİVİTE GÜNLÜĞÜ (KVKK UYUMLU YEREL ANALİTİK)
class ZiyaretGunlugu(models.Model):
    kullanici = models.ForeignKey(
        Kullanici, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='ziyaretler', verbose_name="Üye"
    )
    oturum_anahtari = models.CharField(max_length=64, blank=True, db_index=True, verbose_name="Ziyaretçi Kodu")
    sayfa = models.CharField(max_length=255, db_index=True, verbose_name="Ziyaret Edilen Yol")
    sayfa_basligi = models.CharField(max_length=120, blank=True, verbose_name="Bölüm")
    cihaz = models.CharField(max_length=30, default='Masaüstü', verbose_name="Cihaz")
    tarayici = models.CharField(max_length=40, blank=True, verbose_name="Tarayıcı")
    ulke = models.CharField(max_length=80, blank=True, default='', db_index=True, verbose_name="Ülke")
    sehir = models.CharField(max_length=80, blank=True, default='', db_index=True, verbose_name="Şehir")
    ulke_kodu = models.CharField(max_length=8, blank=True, default='', verbose_name="Ülke Kodu")
    ip_ozet = models.CharField(max_length=45, blank=True, verbose_name="IP (Maskeli)")
    yonlendiren = models.CharField(max_length=255, blank=True, verbose_name="Kaynak")
    tarih = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="Ziyaret Zamanı")

    class Meta:
        ordering = ['-tarih']
        verbose_name = "Ziyaret Kaydı"
        verbose_name_plural = "Ziyaret & Aktivite Günlüğü"

    def __str__(self):
        kim = f"@{self.kullanici.username}" if self.kullanici else f"Misafir ({self.oturum_anahtari[:6]})"
        return f"{kim} -> {self.sayfa_basligi or self.sayfa}"
