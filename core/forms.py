from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import (
    Kullanici, KullaniciProfili, Ilan, OgrenciBelgesi,
    SicilBelgesi, IlanSoru, Mesaj, Sikayet, Itiraz
)
from .security import pdf_magic_dogrula, gorsel_magic_dogrula


# 1. ÖĞRENCİ KAYIT FORMU (.edu.tr, Telefon, Tekil E-posta ve KVKK Onaylı)
class KullaniciKayitFormu(UserCreationForm):
    email = forms.EmailField(
        required=True,
        label="Üniversite E-postası (.edu.tr)",
        widget=forms.EmailInput(attrs={'placeholder': 'ornek@samsun.edu.tr', 'class': 'form-control'})
    )
    first_name = forms.CharField(
        required=True,
        label="Adınız",
        widget=forms.TextInput(attrs={'placeholder': 'Örn: Ahmet', 'class': 'form-control'})
    )
    last_name = forms.CharField(
        required=True,
        label="Soyadınız",
        widget=forms.TextInput(attrs={'placeholder': 'Örn: Yılmaz', 'class': 'form-control'})
    )
    telefon_numarasi = forms.CharField(
        required=False,
        max_length=20,
        label="Cep Telefonu (İsteğe Bağlı)",
        widget=forms.TextInput(attrs={'placeholder': '05XX XXX XX XX', 'class': 'form-control'})
    )
    ogrenci_belgesi = forms.FileField(
        required=True,
        label="Güncel e-Devlet Öğrenci Belgesi (PDF - Zorunlu)",
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf,application/pdf', 'required': True})
    )
    sicil_belgesi = forms.FileField(
        required=True,
        label="e-Devlet Adli Sicil & Arşiv Kaydı Belgesi (PDF - Zorunlu)",
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf,application/pdf', 'required': True})
    )
    kvkk_onay = forms.BooleanField(
        required=True,
        label="Gizlilik Politikası ve KVKK Aydınlatma Metni'ni okudum, kabul ediyorum.",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    class Meta:
        model = Kullanici
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data.get('email').lower().strip()
        if not email.endswith('.edu.tr'):
            raise forms.ValidationError("Sadece .edu.tr uzantılı öğrenci e-posta adresleri ile kayıt olabilirsiniz!")
        if Kullanici.objects.filter(email=email).exists():
            raise forms.ValidationError("Bu e-posta adresi zaten başka bir hesapta kullanılıyor!")
        return email

    def clean_ogrenci_belgesi(self):
        dosya = self.cleaned_data.get('ogrenci_belgesi')
        if not dosya:
            raise forms.ValidationError("Üye olabilmek için güncel e-Devlet Öğrenci Belgesi (PDF) yüklemeniz zorunludur!")
        ok, hata = pdf_magic_dogrula(dosya, maks_mb=5)
        if not ok:
            raise forms.ValidationError(f"Öğrenci Belgesi hatası: {hata}")
        return dosya

    def clean_sicil_belgesi(self):
        dosya = self.cleaned_data.get('sicil_belgesi')
        if not dosya:
            raise forms.ValidationError("Üye olabilmek için e-Devlet Adli Sicil Belgesi (PDF) yüklemeniz zorunludur!")
        ok, hata = pdf_magic_dogrula(dosya, maks_mb=5)
        if not ok:
            raise forms.ValidationError(f"Adli Sicil Belgesi hatası: {hata}")
        return dosya


# 2. PROFİL VE GELİŞMİŞ EŞLEŞME KRİTERLERİ GÜNCELLEME FORMU
class ProfilGuncellemeFormu(forms.ModelForm):
    class Meta:
        model = KullaniciProfili
        fields = [
            'telefon_numarasi', 'telefon_gizli', 'profil_resmi', 'bolum',
            'sigara_kullanimi', 'uyku_duzeni', 'evcil_hayvan', 'temizlik_aliskanligi',
            'misafir_tercihi', 'tercih_kisi_sayisi', 'tercih_ilce', 'tercih_kampus',
            'min_butce', 'max_butce',
        ]
        labels = {
            'telefon_numarasi': 'Telefon Numarası',
            'telefon_gizli': 'Telefon numaram diğer kullanıcılara gizli kalsın (Önerilen)',
            'profil_resmi': 'Profil Fotoğrafı',
            'bolum': 'Okuduğunuz Bölüm',
            'sigara_kullanimi': 'Sigara Kullanımı',
            'uyku_duzeni': 'Uyku Düzeni',
            'evcil_hayvan': 'Evcil Hayvan Yaklaşımı',
            'temizlik_aliskanligi': 'Temizlik Alışkanlığı',
            'misafir_tercihi': 'Misafir Ağırlama Tercihi',
            'tercih_kisi_sayisi': 'Evdeki Kişi Sayısı Tercihi',
            'tercih_ilce': 'Tercih Edilen İlçe',
            'tercih_kampus': 'Yakın Olmak İstenen Kampüs',
            'min_butce': 'Minimum Aylık Bütçe (TL)',
            'max_butce': 'Maksimum Aylık Bütçe (TL)',
        }
        widgets = {
            'telefon_numarasi': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '05XX XXX XX XX'}),
            'telefon_gizli': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'profil_resmi': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'bolum': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Yazılım Mühendisliği'}),
            'sigara_kullanimi': forms.Select(attrs={'class': 'form-select'}),
            'uyku_duzeni': forms.Select(attrs={'class': 'form-select'}),
            'evcil_hayvan': forms.Select(attrs={'class': 'form-select'}),
            'temizlik_aliskanligi': forms.Select(attrs={'class': 'form-select'}),
            'misafir_tercihi': forms.Select(attrs={'class': 'form-select'}),
            'tercih_kisi_sayisi': forms.Select(attrs={'class': 'form-select'}),
            'tercih_ilce': forms.Select(
                choices=[('', 'Fark Etmez')] + list(Ilan.ILCE_SECENEKLERI),
                attrs={'class': 'form-select'}
            ),
            'tercih_kampus': forms.Select(
                choices=[('', 'Fark Etmez')] + list(Ilan.KAMPUS_SECENEKLERI),
                attrs={'class': 'form-select'}
            ),
            'min_butce': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 4000', 'min': '500'}),
            'max_butce': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 8500', 'min': '500'}),
        }

    def clean_telefon_numarasi(self):
        telefon = self.cleaned_data.get('telefon_numarasi')
        if telefon:
            telefon = telefon.strip()
            mevcut = KullaniciProfili.objects.filter(telefon_numarasi=telefon).exclude(pk=self.instance.pk)
            if mevcut.exists():
                raise forms.ValidationError("Bu telefon numarası başka bir kullanıcı tarafından kullanılıyor! Lütfen kendi numaranızı girin.")
        return telefon

    def clean_profil_resmi(self):
        resim = self.cleaned_data.get('profil_resmi')
        if resim and hasattr(resim, 'content_type'):
            ok, hata = gorsel_magic_dogrula(resim, maks_mb=5)
            if not ok:
                raise forms.ValidationError(hata)
        return resim


# 3. İLAN EKLEME VE DÜZENLEME FORMU (Depozito, Aidat, Kişi Sayısı, Mahalle, Harita)
class IlanForm(forms.ModelForm):
    ILAN_TURU_SECENEKLERI = [
        ('Ev Arkadaşı Arayan', 'Ev Arkadaşı Arayan (Evim var, arkadaş arıyorum)'),
        ('Oda Arayan', 'Oda Arayan (Kalacak yer / oda arıyorum)'),
    ]
    ODA_SAYISI_SECENEKLERI = [
        ('1+0 (Stüdyo)', '1+0 (Stüdyo)'),
        ('1+1', '1+1'),
        ('2+1', '2+1'),
        ('3+1', '3+1'),
        ('4+1 ve üzeri', '4+1 ve üzeri'),
        ('Paylaşımlı Oda', 'Paylaşımlı Oda'),
    ]

    ilan_turu = forms.ChoiceField(
        choices=ILAN_TURU_SECENEKLERI,
        label='İlan Türü',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    oda_sayisi = forms.ChoiceField(
        choices=ODA_SAYISI_SECENEKLERI,
        label='Oda Sayısı',
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    class Meta:
        model = Ilan
        fields = [
            'baslik', 'ilan_turu', 'ilce', 'mahalle', 'kampus_yakinligi', 'oda_sayisi',
            'evde_yasayan_kisi', 'fiyat', 'depozito', 'aidat',
            'esya_durumu', 'faturalar_dahil', 'ilan_resmi', 'aciklama',
            'enlem', 'boylam'
        ]
        labels = {
            'baslik': 'İlan Başlığı',
            'ilce': 'İlçe / Semt',
            'mahalle': 'Açık Adres / Mahalle / Sokak / Site (AI Haritada Otomatik Bulur)',
            'kampus_yakinligi': 'Yakın Kampüs / Hat',
            'evde_yasayan_kisi': 'Evde Yaşayan Kişi Sayısı',
            'fiyat': 'Aylık Kira / Bütçe (TL)',
            'depozito': 'Depozito Bedeli (TL - İsteğe Bağlı)',
            'aidat': 'Aylık Aidat (TL - İsteğe Bağlı)',
            'esya_durumu': 'Ev Eşyalı',
            'faturalar_dahil': 'Aidat / Faturalar Kiraya Dahil',
            'ilan_resmi': 'Kapak Fotoğrafı',
            'aciklama': 'İlan Açıklaması',
            'enlem': 'Enlem',
            'boylam': 'Boylam',
        }
        widgets = {
            'baslik': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Atakum sahile yakın 2+1 daireye ev arkadaşı'}),
            'ilce': forms.Select(attrs={'class': 'form-select'}),
            'mahalle': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Mimarsinan Mah. 155. Sokak No:8 veya Google Haritalar linki...', 'maxlength': '300'}),
            'kampus_yakinligi': forms.Select(attrs={'class': 'form-select'}),
            'evde_yasayan_kisi': forms.NumberInput(attrs={'class': 'form-control', 'min': '1', 'max': '10', 'value': '2'}),
            'fiyat': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 6500', 'min': '500', 'max': '100000'}),
            'depozito': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 6500 (Yoksa boş bırakın)', 'min': '0', 'max': '150000'}),
            'aidat': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 350 (Dahilse boş bırakın)', 'min': '0', 'max': '20000'}),
            'esya_durumu': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'faturalar_dahil': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'ilan_resmi': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'aciklama': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Ev, ulaşım ve aradığınız kriterler hakkında detaylı bilgi yazın...'}),
            'enlem': forms.HiddenInput(),
            'boylam': forms.HiddenInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['evde_yasayan_kisi'].required = False
        self.fields['mahalle'].required = False
        self.fields['mahalle'].max_length = 300
        self.fields['depozito'].required = False
        self.fields['aidat'].required = False

    def clean_mahalle(self):
        val = (self.cleaned_data.get('mahalle') or '').strip()
        if val.startswith('http://') or val.startswith('https://'):
            return 'Haritada İşaretlenen Konum'
        return val[:80]

    def clean_fiyat(self):
        fiyat = self.cleaned_data.get('fiyat')
        if fiyat is None or fiyat < 500 or fiyat > 100000:
            raise forms.ValidationError("Aylık kira / bütçe 500 TL ile 100.000 TL arasında olmalıdır!")
        return fiyat

    def clean_evde_yasayan_kisi(self):
        val = self.cleaned_data.get('evde_yasayan_kisi')
        return val if val else 2

    def clean_ilan_resmi(self):
        resim = self.cleaned_data.get('ilan_resmi')
        if resim and hasattr(resim, 'content_type'):
            ok, hata = gorsel_magic_dogrula(resim, maks_mb=6)
            if not ok:
                raise forms.ValidationError(hata)
        return resim


# 4A. ÖĞRENCİ BELGESİ YÜKLEME FORMU (Magic-Bytes PDF & KVKK Doğrulamalı)
class OgrenciBelgesiForm(forms.ModelForm):
    kvkk_belge_onay = forms.BooleanField(
        required=True,
        label="Öğrenci belgemin yalnızca KampüsEvim öğrencilik doğrulaması amacıyla işlenmesine açık rıza veriyorum.",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    class Meta:
        model = OgrenciBelgesi
        fields = ['dosya']
        labels = {
            'dosya': 'e-Devlet Barkodlu Öğrenci Belgesi (Sadece PDF, Maks. 5 MB)',
        }
        widgets = {
            'dosya': forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf,application/pdf'}),
        }

    def clean_dosya(self):
        dosya = self.cleaned_data.get('dosya')
        ok, hata = pdf_magic_dogrula(dosya, maks_mb=5)
        if not ok:
            raise forms.ValidationError(hata)
        return dosya


# 4B. ADLİ SİCİL BELGESİ YÜKLEME FORMU (Magic-Bytes PDF & KVKK Doğrulamalı)
class SicilBelgesiForm(forms.ModelForm):
    kvkk_belge_onay = forms.BooleanField(
        required=True,
        label="Adli sicil belgemin yalnızca KampüsEvim güvenlik doğrulaması amacıyla işlenmesine ve doğrulanma sonrası ham PDF'in silinebilmesine açık rıza veriyorum.",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    class Meta:
        model = SicilBelgesi
        fields = ['dosya']
        labels = {
            'dosya': 'e-Devlet Barkodlu Adli Sicil Belgesi (Sadece PDF, Maks. 5 MB)',
        }
        widgets = {
            'dosya': forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf,application/pdf'}),
        }

    def clean_dosya(self):
        dosya = self.cleaned_data.get('dosya')
        ok, hata = pdf_magic_dogrula(dosya, maks_mb=5)
        if not ok:
            raise forms.ValidationError(hata)
        return dosya


# 5. İLAN ALTI SORU SORMA FORMU
class IlanSoruForm(forms.ModelForm):
    class Meta:
        model = IlanSoru
        fields = ['soru_metni']
        labels = {'soru_metni': 'Sorunuz'}
        widgets = {
            'soru_metni': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Ev, faturalar, ulaşım veya kurallar hakkında merak ettiklerinizi sorun...'
            }),
        }


# 6. ÖZEL MESAJ (DM) GÖNDERME FORMU
class MesajForm(forms.ModelForm):
    class Meta:
        model = Mesaj
        fields = ['icerik']
        labels = {'icerik': 'Mesajınız'}
        widgets = {
            'icerik': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Mesajınızı buraya yazın...'
            }),
        }


# 7. ŞİKAYET / BİLDİRİM FORMU
class SikayetForm(forms.ModelForm):
    class Meta:
        model = Sikayet
        fields = ['neden', 'aciklama']
        labels = {'neden': 'Bildirim Nedeni', 'aciklama': 'Detaylı Açıklama'}
        widgets = {
            'neden': forms.Select(attrs={'class': 'form-select'}),
            'aciklama': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'İlan veya kullanıcıyla ilgili gözlemlediğiniz sorunu kısaca belirtin...'
            }),
        }


# 8. KULLANICI İTİRAZ FORMU (Belge / Hesap Kararlarına İnsan İncelemesi Talebi)
class ItirazForm(forms.ModelForm):
    class Meta:
        model = Itiraz
        fields = ['konu', 'aciklama']
        labels = {'konu': 'İtiraz Konusu', 'aciklama': 'Açıklamanız'}
        widgets = {
            'konu': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Adli sicil / öğrenci belgemin yeniden incelenmesi'}),
            'aciklama': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Durumu ve varsa ek açıklamanızı yazın; yöneticimiz bizzat inceleyecektir...'}),
        }
