from django.db import models
from django.contrib.auth.models import AbstractUser


# 1. KULLANICI MODELİ (.edu.tr, Doğrulama Kodu ve Canlı Bildirim Sayacı)
class Kullanici(AbstractUser):
    dogrulama_kodu = models.CharField(max_length=6, blank=True, null=True)
    eposta_dogrulandi = models.BooleanField(default=False)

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


# 2. ADLİ SİCİL BELGESİ MODELİ
class SicilBelgesi(models.Model):
    kullanici = models.OneToOneField(Kullanici, on_delete=models.CASCADE)
    dosya = models.FileField(upload_to='sicil_belgeleri/')
    yuklenme_tarihi = models.DateTimeField(auto_now_add=True)
    onay_durumu = models.BooleanField(default=False, verbose_name="Belge Onaylandı mı?")

    def __str__(self):
        return f"{self.kullanici.username} Sicil Belgesi"


# 3. KULLANICI PROFİLİ MODELİ (Telefon, Resim, Güven Skoru ve Eşleşme Kriterleri)
class KullaniciProfili(models.Model):
    SIGARA_SECENEKLERI = (('Evet', 'Evet'), ('Hayır', 'Hayır'), ('Fark Etmez', 'Fark Etmez'))
    UYKU_SECENEKLERI = (('Erken Yatarım', 'Erken Yatarım'), ('Gece Kuşuyum', 'Gece Kuşuyum'), ('Esnek', 'Esnek'))
    EVCIL_SECENEKLERI = (('Var / Severim', 'Var / Severim'), ('İstemiyorum', 'İstemiyorum'), ('Fark Etmez', 'Fark Etmez'))
    TEMIZLIK_SECENEKLERI = (('Çok Titizim', 'Çok Titizim'), ('Orta / Normal', 'Orta / Normal'), ('Rahatım', 'Rahatım'))

    kullanici = models.OneToOneField(Kullanici, on_delete=models.CASCADE, related_name='profil')
    telefon_numarasi = models.CharField(max_length=15, blank=True, null=True)
    profil_resmi = models.ImageField(upload_to='profil_resimleri/', default='profil_resimleri/default.png', blank=True, null=True)

    # Eşleşme Kriterleri
    bolum = models.CharField(max_length=100, blank=True, null=True, verbose_name="Okuduğunuz Bölüm")
    sigara_kullanimi = models.CharField(max_length=20, choices=SIGARA_SECENEKLERI, default='Fark Etmez')
    uyku_duzeni = models.CharField(max_length=20, choices=UYKU_SECENEKLERI, default='Esnek')
    evcil_hayvan = models.CharField(max_length=20, choices=EVCIL_SECENEKLERI, default='Fark Etmez')
    temizlik_aliskanligi = models.CharField(max_length=20, choices=TEMIZLIK_SECENEKLERI, default='Orta / Normal')

    def __str__(self):
        return f"{self.kullanici.username} Profili"

    @property
    def guven_skoru(self):
        skor = 0
        if self.kullanici.email and self.kullanici.email.endswith('.edu.tr') and (self.kullanici.eposta_dogrulandi or self.kullanici.is_staff):
            skor += 40
        try:
            belge = self.kullanici.sicilbelgesi
            if belge and belge.dosya:
                if belge.onay_durumu:
                    skor += 40
                else:
                    skor += 15  # Belge yüklendi, yönetici onayı bekliyor
        except Exception:
            pass
        if self.profil_resmi and 'default.png' not in self.profil_resmi.name:
            skor += 10
        if self.telefon_numarasi:
            skor += 10
        return min(skor, 100)

    # İki kullanıcı arasındaki uyumu % olarak hesaplayan fonksiyon
    def eslesme_puani_hesapla(self, diger_profil):
        if not diger_profil:
            return 0
        puan = 0
        if self.sigara_kullanimi == diger_profil.sigara_kullanimi:
            puan += 25
        elif 'Fark Etmez' in [self.sigara_kullanimi, diger_profil.sigara_kullanimi]:
            puan += 15

        if self.uyku_duzeni == diger_profil.uyku_duzeni:
            puan += 25
        elif 'Esnek' in [self.uyku_duzeni, diger_profil.uyku_duzeni]:
            puan += 15

        if self.evcil_hayvan == diger_profil.evcil_hayvan:
            puan += 25
        elif 'Fark Etmez' in [self.evcil_hayvan, diger_profil.evcil_hayvan]:
            puan += 15

        if self.temizlik_aliskanligi == diger_profil.temizlik_aliskanligi:
            puan += 25
        elif 'Orta / Normal' in [self.temizlik_aliskanligi, diger_profil.temizlik_aliskanligi]:
            puan += 15

        return puan


# 4. İLAN MODELİ (İlçe, Kampüs Yakınlığı, Harita Koordinatı & Donanım Dahil)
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

    kullanici = models.ForeignKey(Kullanici, on_delete=models.CASCADE)
    baslik = models.CharField(max_length=120)
    aciklama = models.TextField()
    ilan_turu = models.CharField(max_length=50, choices=ILAN_TURLERI)
    ilce = models.CharField(max_length=50, choices=ILCE_SECENEKLERI, default='Atakum', verbose_name="İlçe / Semt")
    kampus_yakinligi = models.CharField(max_length=80, choices=KAMPUS_SECENEKLERI, default='Samsun Üni. Canik Kampüsü', verbose_name="Yakın Kampüs")
    fiyat = models.DecimalField(max_digits=10, decimal_places=2)
    oda_sayisi = models.CharField(max_length=20)
    esya_durumu = models.BooleanField(default=True, verbose_name="Eşyalı")
    faturalar_dahil = models.BooleanField(default=False, verbose_name="Faturalar Dahil")
    enlem = models.FloatField(blank=True, null=True, verbose_name="Enlem (Harita)")
    boylam = models.FloatField(blank=True, null=True, verbose_name="Boylam (Harita)")
    ilan_resmi = models.ImageField(upload_to='ilan_resimleri/', blank=True, null=True, verbose_name="Kapak Görseli")
    olusturulma_tarihi = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.baslik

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
    eklenme_tarihi = models.DateTimeField(auto_now_add=True)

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

    def __str__(self):
        return f"{self.gonderen.username} -> {self.alici.username}"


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


# 9. ZİYARET & AKTİVİTE GÜNLÜĞÜ (KVKK UYUMLU YEREL ANALİTİK)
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
