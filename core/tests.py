from unittest.mock import patch
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (
    Kullanici, KullaniciProfili, SicilBelgesi,
    Ilan, IlanSoru, Mesaj, Favori, Sikayet
)
from .emails import sicil_onay_maili_gonder


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class BildirimVeDuzeltmeTestleri(TestCase):
    def setUp(self):
        self.sahip = Kullanici.objects.create_user(
            username='ilan_sahibi',
            email='sahip@samsun.edu.tr',
            password='TestPassword123!',
            first_name='Ahmet',
            last_name='Yılmaz',
            eposta_dogrulandi=True,
        )
        self.ogrenci = Kullanici.objects.create_user(
            username='merakli_ogrenci',
            email='ogrenci@samsun.edu.tr',
            password='TestPassword123!',
            first_name='Ayşe',
            last_name='Demir',
            eposta_dogrulandi=True,
        )
        KullaniciProfili.objects.create(kullanici=self.sahip)
        KullaniciProfili.objects.create(kullanici=self.ogrenci)
        self.ilan = Ilan.objects.create(
            kullanici=self.sahip,
            baslik='Atakum Sahile Yakın 2+1 Ev Arkadaşı',
            aciklama='Tramvaya 5 dakika yürüme mesafesinde ferah daire.',
            ilan_turu='Ev Arkadaşı Arayan',
            ilce='Atakum',
            kampus_yakinligi='Tramvay Hattı / Merkez',
            fiyat=7500,
            oda_sayisi='2+1',
            enlem=41.3315,
            boylam=36.2650,
        )

    def test_yeni_mesaj_gonderilince_sahibinden_tarzi_mail_gider(self):
        self.client.force_login(self.ogrenci)
        url = reverse('sohbet_detay', args=[self.sahip.id]) + f'?ilan={self.ilan.id}'

        response = self.client.post(
            url,
            {'icerik': 'Merhaba, oda hala müsait mi?', 'ilan_id': self.ilan.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'status': 'ok'})
        self.assertEqual(Mesaj.objects.count(), 1)
        self.assertEqual(Mesaj.objects.first().ilan, self.ilan)

        self.assertEqual(len(mail.outbox), 1)
        eposta = mail.outbox[0]
        self.assertEqual(eposta.to, ['sahip@samsun.edu.tr'])
        self.assertIn('@merakli_ogrenci', eposta.subject)
        self.assertIn('Merhaba, oda hala müsait mi?', eposta.body)
        html_icerik, mime = eposta.alternatives[0]
        self.assertEqual(mime, 'text/html')
        self.assertIn('Atakum Sahile Yakın 2+1 Ev Arkadaşı', html_icerik)
        self.assertIn('Mesajı Görüntüle ve Yanıtla', html_icerik)

    def test_ilana_soru_gelince_sahibine_mail_gider(self):
        self.client.force_login(self.ogrenci)
        url = reverse('ilan_detay', args=[self.ilan.id])

        response = self.client.post(url, {
            'soru_gonder': '1',
            'soru_metni': 'Faturalar kiraya dahil mi?',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(IlanSoru.objects.count(), 1)

        self.assertEqual(len(mail.outbox), 1)
        eposta = mail.outbox[0]
        self.assertEqual(eposta.to, ['sahip@samsun.edu.tr'])
        self.assertIn(self.ilan.baslik, eposta.subject)
        html_icerik, _ = eposta.alternatives[0]
        self.assertIn('İlana Git ve Soruyu Cevapla', html_icerik)

    def test_soru_cevaplaninca_sorana_mail_gider(self):
        soru = IlanSoru.objects.create(
            ilan=self.ilan,
            soran=self.ogrenci,
            soru_metni='Doğalgaz kombi mi?',
        )
        self.client.force_login(self.sahip)
        url = reverse('ilan_detay', args=[self.ilan.id])

        response = self.client.post(url, {
            'cevap_gonder': '1',
            'soru_id': soru.id,
            'cevap_metni': 'Evet, bireysel kombi var.',
        })
        self.assertEqual(response.status_code, 302)
        soru.refresh_from_db()
        self.assertEqual(soru.cevap_metni, 'Evet, bireysel kombi var.')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ogrenci@samsun.edu.tr'])

    def test_sicil_onay_maili_gider(self):
        pdf = SimpleUploadedFile('sicil.pdf', b'%PDF-1.4 test', content_type='application/pdf')
        belge = SicilBelgesi.objects.create(kullanici=self.ogrenci, dosya=pdf, onay_durumu=True)
        sonuc = sicil_onay_maili_gonder(None, belge)
        self.assertTrue(sonuc)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Onaylandı', mail.outbox[0].subject)

    def test_belge_yukleme_sadece_pdf_kabul_eder(self):
        self.client.force_login(self.ogrenci)
        sahte = SimpleUploadedFile('not_pdf.txt', b'hello', content_type='text/plain')
        response = self.client.post(reverse('belge_yukle'), {
            'dosya': sahte,
            'kvkk_belge_onay': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(SicilBelgesi.objects.filter(kullanici=self.ogrenci).count(), 0)

    def test_favori_toggle_ve_favorilerim(self):
        self.client.force_login(self.ogrenci)
        url = reverse('favori_toggle', args=[self.ilan.id])
        # GET isteği durum değiştirmemeli (CSRF/HTTP güvenliği)
        r_get = self.client.get(url)
        self.assertEqual(r_get.status_code, 405)

        r1 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()['favoride'])
        self.assertEqual(Favori.objects.count(), 1)

        fav_page = self.client.get(reverse('favorilerim'))
        self.assertEqual(fav_page.status_code, 200)
        self.assertIn(self.ilan.baslik, fav_page.content.decode('utf-8'))

        r2 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertFalse(r2.json()['favoride'])
        self.assertEqual(Favori.objects.count(), 0)

    def test_sikayet_bildirimi_kaydedilir(self):
        self.client.force_login(self.ogrenci)
        response = self.client.post(reverse('sikayet_et'), {
            'ilan_id': self.ilan.id,
            'neden': 'Sahte / Yanıltıcı İlan',
            'aciklama': 'Fotoğraflar gerçeği yansıtmıyor.',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Sikayet.objects.count(), 1)
        self.assertEqual(Sikayet.objects.first().ilan, self.ilan)

    def test_pasif_ilan_baskasina_404_verir(self):
        self.ilan.is_active = False
        self.ilan.save()
        self.client.force_login(self.ogrenci)
        response = self.client.get(reverse('ilan_detay', args=[self.ilan.id]))
        self.assertEqual(response.status_code, 404)

    def test_giris_sayfasi_pasif_kullaniciyi_aktif_etmez(self):
        banli = Kullanici.objects.create_user(
            username='banli_user', email='banli@samsun.edu.tr', password='TestPassword123!', is_active=False
        )
        self.client.get(reverse('giris_yap'))
        banli.refresh_from_db()
        self.assertFalse(banli.is_active)

    def test_ana_sayfa_ve_ilanlar_harita_verisi_calisir(self):
        r_home = self.client.get(reverse('ana_sayfa'))
        self.assertEqual(r_home.status_code, 200)
        self.assertIn(self.ilan.baslik, r_home.content.decode('utf-8'))

        r_list = self.client.get(reverse('ilanlar') + '?ilce=Atakum')
        self.assertEqual(r_list.status_code, 200)
        html = r_list.content.decode('utf-8')
        self.assertIn('ilanlarHaritasi', html)
        self.assertIn(self.ilan.baslik, html)

    @patch('core.emails.EmailMultiAlternatives.send', side_effect=OSError('SMTP blocked'))
    def test_smtp_hatasi_mesaj_gonderimini_cokertmez(self, _mock_send):
        self.client.force_login(self.ogrenci)
        url = reverse('sohbet_detay', args=[self.sahip.id])
        response = self.client.post(
            url,
            {'icerik': 'SMTP kapalı olsa bile kaydedilmeli'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Mesaj.objects.count(), 1)

    def test_bildirim_menusu_dogru_sohbet_linkini_verir(self):
        Mesaj.objects.create(
            gonderen=self.ogrenci,
            alici=self.sahip,
            icerik='Bildirim link testi',
        )
        self.client.force_login(self.sahip)
        response = self.client.get(reverse('ana_sayfa'))
        html = response.content.decode('utf-8')
        dogru_link = reverse('sohbet_detay', args=[self.ogrenci.id])
        self.assertIn(f'href="{dogru_link}"', html)
        self.assertNotIn(f'/sohbet/{self.ogrenci.id}/', html)
        self.assertIn(reverse('gizlilik_politikasi'), html)

    def test_ozel_404_sayfasi_calisir(self):
        response = self.client.get('/olmayan-bir-sayfa-xyz/')
        self.assertEqual(response.status_code, 404)
        self.assertIn('Aradığınız sayfa bulunamadı', response.content.decode('utf-8'))

    def test_kampus_ai_sohbet_ilan_onerir(self):
        response = self.client.post(
            reverse('ai_sohbet_api'),
            data='{"mesaj": "Atakum 8000 TL altı eşyalı ev öner"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        veri = response.json()
        self.assertIn('yanit', veri)
        self.assertEqual(len(veri['ilanlar']), 1)
        self.assertEqual(veri['ilanlar'][0]['id'], self.ilan.id)

    def test_kampus_ai_guvenlik_sorusunu_yanitlar(self):
        response = self.client.post(
            reverse('ai_sohbet_api'),
            data='{"mesaj": "Adli sicil belgesi nasıl yüklenir?"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        veri = response.json()
        self.assertIn('e-Devlet', veri['yanit'])

    def test_kampus_ai_profil_fotografi_sorusunu_yanitlar(self):
        response = self.client.post(
            reverse('ai_sohbet_api'),
            data='{"mesaj": "profilime resim koymak istiyorum"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        veri = response.json()
        self.assertEqual(veri['ilanlar'], [])
        self.assertIn('Profilim', veri['yanit'])

    def test_kampus_ai_ilan_metni_uretir(self):
        self.client.force_login(self.sahip)
        response = self.client.post(
            reverse('ai_ilan_metni_api'),
            data='{"ilan_turu":"Ev Arkadaşı Arayan","ilce":"Canik","kampus_yakinligi":"Samsun Üni. Canik Kampüsü","oda_sayisi":"3+1","fiyat":"6000","esya_durumu":true,"faturalar_dahil":false,"notlar":"fiber internetli"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        veri = response.json()
        self.assertIn('Canik', veri['baslik'])
        self.assertIn('fiber internetli', veri['aciklama'])

    def test_ilan_detay_ai_analiz_gosterir(self):
        self.client.force_login(self.ogrenci)
        response = self.client.get(reverse('ilan_detay', args=[self.ilan.id]))
        self.assertEqual(response.status_code, 200)
        self.assertIn('KampüsAI Akıllı İlan Analizi', response.content.decode('utf-8'))

    @patch('django.contrib.auth.forms.PasswordResetForm.save', side_effect=OSError('SMTP blocked'))
    def test_sifre_sifirla_smtp_hatasinda_500_vermez(self, _mock_save):
        response = self.client.post(reverse('password_reset'), {'email': self.sahip.email})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('password_reset'))

    def test_dogrulanmamis_kodlu_kullanici_giris_yapamaz(self):
        Kullanici.objects.create_user(
            username='bekleyen_ogr',
            email='bekleyen@samsun.edu.tr',
            password='TestPassword123!',
            eposta_dogrulandi=False,
            dogrulama_kodu='654321',
        )
        r = self.client.post(reverse('giris_yap'), {'username': 'bekleyen_ogr', 'password': 'TestPassword123!'})
        self.assertRedirects(r, reverse('eposta_dogrula'))

    def test_negatif_veya_cok_dusuk_fiyat_reddedilir(self):
        from .forms import IlanForm
        form = IlanForm(data={
            'baslik': 'Test', 'ilan_turu': 'Oda Arayan', 'ilce': 'Atakum',
            'kampus_yakinligi': 'Tramvay Hattı / Merkez', 'oda_sayisi': '1+1',
            'fiyat': -500, 'aciklama': 'Deneme',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('fiyat', form.errors)

    def test_ayni_ilana_mukerrer_sikayet_engellenir(self):
        self.client.force_login(self.ogrenci)
        self.client.post(reverse('sikayet_et'), {'ilan_id': self.ilan.id, 'neden': 'Diğer', 'aciklama': 'İlk'})
        self.client.post(reverse('sikayet_et'), {'ilan_id': self.ilan.id, 'neden': 'Diğer', 'aciklama': 'İkinci'})
        self.assertEqual(Sikayet.objects.filter(bildiren=self.ogrenci, ilan=self.ilan).count(), 1)

    def test_ilan_durum_pasife_alma_calisir(self):
        self.client.force_login(self.sahip)
        r = self.client.post(reverse('ilan_durum_degistir', args=[self.ilan.id]))
        self.assertEqual(r.status_code, 302)
        self.ilan.refresh_from_db()
        self.assertFalse(self.ilan.is_active)

    def test_google_analytics_ve_ziyaret_gunlugu_calisir(self):
        from .models import ZiyaretGunlugu
        ZiyaretGunlugu.objects.all().delete()
        r = self.client.get(reverse('ana_sayfa'), HTTP_USER_AGENT='Mozilla/5.0 Chrome/120.0')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode('utf-8')
        self.assertIn('G-4SKMCYRPY3', html)
        self.assertEqual(ZiyaretGunlugu.objects.count(), 1)
        kayit = ZiyaretGunlugu.objects.first()
        self.assertEqual(kayit.sayfa_basligi, 'Ana Sayfa')
        self.assertTrue(kayit.ip_ozet.endswith('***'))

        # Giriş yapan üye farklı sayfaya girdiğinde üye olarak kaydedilir
        self.client.force_login(self.ogrenci)
        r2 = self.client.get(reverse('ilanlar'), HTTP_USER_AGENT='Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1')
        self.assertEqual(r2.status_code, 200)
        son = ZiyaretGunlugu.objects.first()
        self.assertEqual(son.kullanici, self.ogrenci)
        self.assertEqual(son.cihaz, 'iPhone / iOS')
