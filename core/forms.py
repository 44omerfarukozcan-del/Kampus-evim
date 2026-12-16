from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import Kullanici, KullaniciProfili, Ilan, SicilBelgesi, IlanSoru, Mesaj, Sikayet


# 1. ÖĞRENCİ KAYIT FORMU (.edu.tr, Tekil E-posta ve KVKK Onaylı)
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


# 2. PROFİL VE EŞLEŞME KRİTERLERİ GÜNCELLEME FORMU
class ProfilGuncellemeFormu(forms.ModelForm):
    class Meta:
        model = KullaniciProfili
        fields = [
            'telefon_numarasi', 'profil_resmi', 'bolum',
            'sigara_kullanimi', 'uyku_duzeni', 'evcil_hayvan', 'temizlik_aliskanligi'
        ]
        labels = {
            'telefon_numarasi': 'Telefon Numarası',
            'profil_resmi': 'Profil Fotoğrafı',
            'bolum': 'Okuduğunuz Bölüm',
            'sigara_kullanimi': 'Sigara Kullanımı',
            'uyku_duzeni': 'Uyku Düzeni',
            'evcil_hayvan': 'Evcil Hayvan Yaklaşımı',
            'temizlik_aliskanligi': 'Temizlik Alışkanlığı',
        }
        widgets = {
            'telefon_numarasi': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '05XX XXX XX XX'}),
            'profil_resmi': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'bolum': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Yazılım Mühendisliği'}),
            'sigara_kullanimi': forms.Select(attrs={'class': 'form-select'}),
            'uyku_duzeni': forms.Select(attrs={'class': 'form-select'}),
            'evcil_hayvan': forms.Select(attrs={'class': 'form-select'}),
            'temizlik_aliskanligi': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean_telefon_numarasi(self):
        telefon = self.cleaned_data.get('telefon_numarasi')
        if telefon:
            telefon = telefon.strip()
            mevcut = KullaniciProfili.objects.filter(telefon_numarasi=telefon).exclude(pk=self.instance.pk)
            if mevcut.exists():
                raise forms.ValidationError("Bu telefon numarası başka bir kullanıcı tarafından kullanılıyor! Lütfen kendi numaranızı girin.")
        return telefon


# 3. İLAN EKLEME VE DÜZENLEME FORMU (Konum, Harita, Donanım Dahil)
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
            'baslik', 'ilan_turu', 'ilce', 'kampus_yakinligi', 'oda_sayisi',
            'fiyat', 'esya_durumu', 'faturalar_dahil', 'ilan_resmi', 'aciklama',
            'enlem', 'boylam'
        ]
        labels = {
            'baslik': 'İlan Başlığı',
            'ilce': 'İlçe / Semt',
            'kampus_yakinligi': 'Yakın Kampüs / Hat',
            'fiyat': 'Aylık Kira / Bütçe (TL)',
            'esya_durumu': 'Ev Eşyalı',
            'faturalar_dahil': 'Faturalar Kiraya Dahil',
            'ilan_resmi': 'Kapak Fotoğrafı',
            'aciklama': 'İlan Açıklaması',
            'enlem': 'Enlem',
            'boylam': 'Boylam',
        }
        widgets = {
            'baslik': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Örn: Atakum sahile yakın 2+1 daireye ev arkadaşı'}),
            'ilce': forms.Select(attrs={'class': 'form-select'}),
            'kampus_yakinligi': forms.Select(attrs={'class': 'form-select'}),
            'fiyat': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Örn: 6500', 'min': '500', 'max': '100000'}),
            'esya_durumu': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'faturalar_dahil': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'ilan_resmi': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'aciklama': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Ev, ulaşım ve aradığınız kriterler hakkında detaylı bilgi yazın...'}),
            'enlem': forms.HiddenInput(),
            'boylam': forms.HiddenInput(),
        }

    def clean_fiyat(self):
        fiyat = self.cleaned_data.get('fiyat')
        if fiyat is None or fiyat < 500 or fiyat > 100000:
            raise forms.ValidationError("Aylık kira / bütçe 500 TL ile 100.000 TL arasında olmalıdır!")
        return fiyat


# 4. ADLİ SİCİL BELGESİ YÜKLEME FORMU (Sunucu Taraflı PDF & Boyut + KVKK Doğrulamalı)
class SicilBelgesiForm(forms.ModelForm):
    kvkk_belge_onay = forms.BooleanField(
        required=True,
        label="Adli sicil belgemin yalnızca KampüsEvim güvenlik doğrulaması amacıyla işlenmesine açık rıza veriyorum.",
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    class Meta:
        model = SicilBelgesi
        fields = ['dosya']
        labels = {
            'dosya': 'Adli Sicil Belgesi (Sadece PDF, Maks. 5 MB)',
        }
        widgets = {
            'dosya': forms.FileInput(attrs={'class': 'form-control', 'accept': '.pdf,application/pdf'}),
        }

    def clean_dosya(self):
        dosya = self.cleaned_data.get('dosya')
        if dosya:
            if not dosya.name.lower().endswith('.pdf'):
                raise forms.ValidationError("Lütfen yalnızca e-Devlet'ten aldığınız PDF (.pdf) formatında belge yükleyin!")
            if dosya.size > 5 * 1024 * 1024:
                raise forms.ValidationError("Belge boyutu en fazla 5 MB olabilir!")
        return dosya


# 5. İLAN ALTI SORU SORMA FORMU
class IlanSoruForm(forms.ModelForm):
    class Meta:
        model = IlanSoru
        fields = ['soru_metni']
        labels = {
            'soru_metni': 'Sorunuz',
        }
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
        labels = {
            'icerik': 'Mesajınız',
        }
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
        labels = {
            'neden': 'Bildirim Nedeni',
            'aciklama': 'Detaylı Açıklama',
        }
        widgets = {
            'neden': forms.Select(attrs={'class': 'form-select'}),
            'aciklama': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'İlan veya kullanıcıyla ilgili gözlemlediğiniz sorunu kısaca belirtin...'
            }),
        }
