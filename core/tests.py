from unittest.mock import patch
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (
    Kullanici, KullaniciProfili, OgrenciBelgesi, SicilBelgesi,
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
        OgrenciBelgesi.objects.create(kullanici=self.sahip, onay_durumu=True, durum='Onaylandı')
        SicilBelgesi.objects.create(kullanici=self.sahip, onay_durumu=True, durum='Onaylandı')
        OgrenciBelgesi.objects.create(kullanici=self.ogrenci, onay_durumu=True, durum='Onaylandı')
        SicilBelgesi.objects.create(kullanici=self.ogrenci, onay_durumu=True, durum='Onaylandı')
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
        SicilBelgesi.objects.filter(kullanici=self.ogrenci).delete()
        pdf = SimpleUploadedFile('sicil.pdf', b'%PDF-1.4 test', content_type='application/pdf')
        belge = SicilBelgesi.objects.create(kullanici=self.ogrenci, dosya=pdf, onay_durumu=True)
        sonuc = sicil_onay_maili_gonder(None, belge)
        self.assertTrue(sonuc)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Onaylandı', mail.outbox[0].subject)

    def test_belge_yukleme_sadece_pdf_kabul_eder(self):
        SicilBelgesi.objects.filter(kullanici=self.ogrenci).delete()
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

    def test_whatsapp_otp_gonderme_dogrulama_ve_deneme_siniri(self):
        from .verification import whatsapp_otp_gonder, whatsapp_otp_dogrula
        ok, _, _, kod = whatsapp_otp_gonder(self.ogrenci, '05551234567')
        self.assertTrue(ok)
        self.assertIsNotNone(kod)

        # Hatalı kod deneme sayacını artırır
        ok_yanlis, _ = whatsapp_otp_dogrula(self.ogrenci, '000000')
        self.assertFalse(ok_yanlis)
        self.ogrenci.refresh_from_db()
        self.assertEqual(self.ogrenci.whatsapp_deneme_sayisi, 1)

        # Doğru kod telefonu onaylar
        ok_dogru, _ = whatsapp_otp_dogrula(self.ogrenci, kod)
        self.assertTrue(ok_dogru)
        self.ogrenci.refresh_from_db()
        self.assertTrue(self.ogrenci.telefon_dogrulandi)

        # Varsayılan modda (WHATSAPP_OTP_ACTIVE=False) /telefon-dogrula/ 'Yakında' bilgisini gösterir
        self.client.force_login(self.ogrenci)
        r_tel = self.client.get(reverse('telefon_dogrula'))
        self.assertEqual(r_tel.status_code, 200)
        self.assertIn('Yakında Aktif Olacak', r_tel.content.decode('utf-8'))

    def test_ogrenci_ve_adli_sicil_magic_bytes_ayri_degerlendirme_ve_yetkili_erisim(self):
        from .models import OgrenciBelgesi, Itiraz
        OgrenciBelgesi.objects.filter(kullanici=self.ogrenci).delete()
        SicilBelgesi.objects.filter(kullanici=self.ogrenci).delete()
        self.client.force_login(self.ogrenci)

        # Sahte PDF içeriği reddedilir (magic bytes kontrolü)
        sahte_pdf = SimpleUploadedFile('sahte.pdf', b'NOT_A_PDF_FILE', content_type='application/pdf')
        r_bad = self.client.post(reverse('ogrenci_belgesi_yukle'), {'dosya': sahte_pdf, 'kvkk_belge_onay': 'on'})
        self.assertEqual(r_bad.status_code, 200)
        self.assertEqual(OgrenciBelgesi.objects.filter(kullanici=self.ogrenci).count(), 0)

        # Geçerli aktif öğrenci PDF yüklenir -> AI otomatik onaylar ve dosya korunur
        gercek_pdf = SimpleUploadedFile(
            'ogrenci.pdf',
            b'%PDF-1.4\n(Ayse Demir Samsun Universitesi Aktif Ogrenci BARKOD12345678 15.12.2026)',
            content_type='application/pdf',
        )
        r_ok = self.client.post(reverse('ogrenci_belgesi_yukle'), {'dosya': gercek_pdf, 'kvkk_belge_onay': 'on'})
        self.assertRedirects(r_ok, reverse('basvuru_durumu'))
        ob = OgrenciBelgesi.objects.get(kullanici=self.ogrenci)
        self.assertEqual(ob.durum, 'Otomatik Onaylandı')
        self.assertTrue(ob.onay_durumu)

        # Başka bir öğrenci bu belgeyi indiremez (403 Forbidden)
        self.client.force_login(self.sahip)
        r_forbid = self.client.get(reverse('korumali_belge_goruntule', args=['ogrenci', ob.id]))
        self.assertEqual(r_forbid.status_code, 403)

        # Temiz 'Adli Sicil Kaydı Yoktur' belgesi AI tarafından otomatik onaylanır
        self.client.force_login(self.ogrenci)
        sicil_pdf = SimpleUploadedFile(
            'sicil.pdf',
            b'%PDF-1.4\n(Ayse Demir ADLI SICIL KAYDI YOKTUR ADLI SICIL ARSIV KAYDI YOKTUR SICIL99887766)',
            content_type='application/pdf',
        )
        r_sicil = self.client.post(reverse('belge_yukle'), {'dosya': sicil_pdf, 'kvkk_belge_onay': 'on'})
        self.assertRedirects(r_sicil, reverse('basvuru_durumu'))
        sb = SicilBelgesi.objects.get(kullanici=self.ogrenci)
        self.assertTrue(sb.adli_sicil_temiz)
        self.assertTrue(sb.arsiv_kaydi_temiz)
        self.assertEqual(sb.durum, 'Otomatik Onaylandı')
        self.assertTrue(sb.onay_durumu)

        # Belirsiz belge otomatik reddedilmez -> Yönetici incelemesine düşer + itiraz edilebilir
        belirsiz_pdf = SimpleUploadedFile('belirsiz.pdf', b'%PDF-1.4\n(Okunamayan icerik)', content_type='application/pdf')
        self.client.post(reverse('belge_yukle'), {'dosya': belirsiz_pdf, 'kvkk_belge_onay': 'on'})
        sb.refresh_from_db()
        self.assertEqual(sb.durum, 'İncelemede')
        self.assertFalse(sb.onay_durumu)

        r_itiraz = self.client.post(reverse('basvuru_durumu'), {
            'itiraz_gonder': '1', 'konu': 'Belge inceleme talebi', 'aciklama': 'Lütfen kontrol eder misiniz?'
        })
        self.assertRedirects(r_itiraz, reverse('basvuru_durumu'))
        self.assertEqual(Itiraz.objects.filter(kullanici=self.ogrenci).count(), 1)

        # e-Devlet barkod okuyucu PDF tarih damgasini (20261218113053) atlayip gercek YOK barkodunu yakalamali
        from .verification import _barkod_bul, _ad_soyad_eslesir_mi
        self.assertEqual(_barkod_bul('D:20261218113053 YOKOGBPFCQUA7ZDVDE'), 'YOKOGBPFCQUA7ZDVDE')
        self.ogrenci.first_name = 'Ömer'
        self.ogrenci.last_name = 'Özcan'
        self.assertTrue(_ad_soyad_eslesir_mi(self.ogrenci, 'ÖMER FARUK ÖZCAN'))

    def test_giris_brute_force_hiz_siniri(self):
        from django.core.cache import cache
        cache.clear()
        for _ in range(5):
            self.client.post(reverse('giris_yap'), {'username': 'ilan_sahibi', 'password': 'YanlisPassword!'})
        r_locked = self.client.post(reverse('giris_yap'), {'username': 'ilan_sahibi', 'password': 'TestPassword123!'})
        self.assertEqual(r_locked.status_code, 200)
        self.assertIn('Çok fazla hatalı giriş denemesi', r_locked.content.decode('utf-8'))
        cache.clear()

    def test_yonetim_2fa_kritik_islem_ve_audit_log(self):
        from .models import YoneticiIslemKaydi
        admin_user = Kullanici.objects.create_user(
            username='yonetici_test', email='admin@samsun.edu.tr', password='AdminPassword123!',
            is_staff=True, is_superuser=True, yonetici_rolu='SUPER', eposta_dogrulandi=True,
        )
        self.client.force_login(admin_user)
        # 2FA tamamlanmadan /yonetim/ -> /yonetim/2fa/ yönlendirir
        r_dash = self.client.get(reverse('yonetim_dashboard'))
        self.assertRedirects(r_dash, reverse('yonetim_2fa'))

        # 2FA kodunu doğrula
        self.client.get(reverse('yonetim_2fa'))
        admin_user.refresh_from_db()
        r_2fa = self.client.post(reverse('yonetim_2fa'), {'kod': admin_user.yonetici_2fa_kod})
        self.assertRedirects(r_2fa, reverse('yonetim_dashboard'))

        # Kritik işlem (askıya alma) yanlış şifre ile reddedilir
        self.client.post(reverse('yonetim_kullanici_islem', args=[self.ogrenci.id]), {
            'aksiyon': 'askiya_al', 'yonetici_sifresi': 'yanlis',
        })
        self.ogrenci.refresh_from_db()
        self.assertTrue(self.ogrenci.is_active)

        # Doğru yönetici şifresiyle askıya alınır ve Audit Log'a yazılır
        self.client.post(reverse('yonetim_kullanici_islem', args=[self.ogrenci.id]), {
            'aksiyon': 'askiya_al', 'yonetici_sifresi': 'AdminPassword123!', 'not': 'Test askıya alma',
        })
        self.ogrenci.refresh_from_db()
        self.assertFalse(self.ogrenci.is_active)
        self.assertEqual(self.ogrenci.hesap_durumu, 'Askıya alındı')
        self.assertTrue(YoneticiIslemKaydi.objects.filter(yonetici=admin_user, hedef_tipi='Kullanici').exists())

    def test_ilan_onay_kapisi_risk_analizi_ve_yenileme(self):
        from .models import OgrenciBelgesi
        OgrenciBelgesi.objects.filter(kullanici=self.ogrenci).delete()
        SicilBelgesi.objects.filter(kullanici=self.ogrenci).delete()
        SicilBelgesi.objects.create(kullanici=self.ogrenci, onay_durumu=True, durum='Onaylandı')
        self.client.force_login(self.ogrenci)
        # Öğrenci belgesi olmadan ilan ekleme engellenmeli
        r_eng = self.client.get(reverse('ilan_ekle'))
        self.assertRedirects(r_eng, reverse('ogrenci_belgesi_yukle'))

        OgrenciBelgesi.objects.create(kullanici=self.ogrenci, onay_durumu=True, durum='Onaylandı')
        r = self.client.post(reverse('ilan_ekle'), {
            'baslik': 'Acil Ucuz Oda Kapora Gerekli',
            'ilan_turu': 'Oda Arayan',
            'ilce': 'Atakum',
            'mahalle': 'Mimarsinan',
            'kampus_yakinligi': 'OMÜ Kurupelit Kampüsü',
            'oda_sayisi': '1+1',
            'evde_yasayan_kisi': 2,
            'fiyat': 5500,
            'depozito': 5500,
            'aidat': 300,
            'aciklama': 'Evi görmeden IBAN ile kapora gönderin lütfen.',
        })
        self.assertEqual(r.status_code, 302)
        yeni = Ilan.objects.filter(kullanici=self.ogrenci).first()
        self.assertIsNotNone(yeni)
        self.assertEqual(yeni.yayin_durumu, 'Onay Bekliyor')
        self.assertGreaterEqual(yeni.risk_skoru, 20)

        # Onay bekleyen ilan genel listede görünmez
        r_pub = self.client.get(reverse('ilanlar'))
        self.assertNotIn(yeni.baslik, r_pub.content.decode('utf-8'))

        # Yenileme butonu süreyi 30 gün uzatır
        r_ren = self.client.post(reverse('ilan_yenile', args=[yeni.id]))
        self.assertRedirects(r_ren, reverse('profil'))

    def test_engelleme_ve_kapora_uyarisi_calisir(self):
        self.client.force_login(self.ogrenci)
        r_kapora = self.client.post(
            reverse('sohbet_detay', args=[self.sahip.id]),
            {'icerik': 'Merhaba IBAN atar mısınız kapora göndereyim?'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(r_kapora.status_code, 200)
        self.assertTrue(r_kapora.json().get('supheli_odeme'))
        self.assertTrue(Mesaj.objects.filter(gonderen=self.ogrenci, supheli_odeme_uyarisi=True).exists())

        # Kullanıcıyı engelle -> mesaj gönderimi 403 ile engellenir
        self.client.post(reverse('kullanici_engelle', args=[self.sahip.id]))
        r_blk = self.client.post(
            reverse('sohbet_detay', args=[self.sahip.id]),
            {'icerik': 'Engelli mesaj'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(r_blk.status_code, 403)

    def test_ai_konum_bul_samsun_sinirlari_icinde_doner(self):
        self.client.force_login(self.ogrenci)
        r = self.client.post(
            reverse('ai_konum_bul_api'),
            data='{"ilce": "Atakum", "adres": "Mimarsinan Mah. 155. Sk. No:8 Yıldız Apt Kat:3"}',
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200)
        veri = r.json()
        self.assertTrue(veri['ok'])
        self.assertTrue(41.05 <= veri['lat'] <= 41.62)
        self.assertTrue(35.75 <= veri['lng'] <= 36.68)
        self.assertTrue(len(veri.get('sorgular') or []) >= 1)
        # Kat/daire gibi harita gürültüsü temizlenmiş sorgu üretilmeli
        self.assertNotIn('Kat:3', veri['sorgular'][0])

        # Gerçek site + sokak adresi (Kalkancı 293. Sokak Esen Vadi Sitesi) sokak ve siteyi ayrı temiz sorgu üretmeli
        r_site = self.client.post(
            reverse('ai_konum_bul_api'),
            data='{"ilce": "İlkadım", "adres": "Kalkancı Mahallesi 293.sokak Esen Vadi Sitesi B Blok Kat:4 Daire:13"}',
            content_type='application/json',
        )
        self.assertEqual(r_site.status_code, 200)
        sveri = r_site.json()
        self.assertEqual(sveri['yapisal']['sokak_no'], '293')
        self.assertIn('Esen Vadi Sitesi', sveri['yapisal']['site'])
        self.assertEqual(sveri['yapisal']['mahalle'], 'Kalkancı')

        # Google Haritalar linki yapıştırılınca tam koordinat ayıklanmalı
        r_gmaps = self.client.post(
            reverse('ai_konum_bul_api'),
            data='{"ilce": "Atakum", "adres": "https://www.google.com/maps/@41.334512,36.261234,17z"}',
            content_type='application/json',
        )
        self.assertEqual(r_gmaps.status_code, 200)
        gveri = r_gmaps.json()
        self.assertTrue(gveri.get('kesin_koordinat'))
        self.assertAlmostEqual(gveri['lat'], 41.334512, places=5)
        self.assertAlmostEqual(gveri['lng'], 36.261234, places=5)

    def test_kayit_sirasi_ogrenci_ve_sicil_belgesi_zorunlu(self):
        from .models import OgrenciBelgesi
        # Belgeler olmadan üye olunamaz
        r_eksik = self.client.post(reverse('kayit_ol'), {
            'username': 'belgesiz_uye',
            'first_name': 'Mehmet',
            'last_name': 'Kaya',
            'email': 'mehmet@samsun.edu.tr',
            'password1': 'GucluSifre123!',
            'password2': 'GucluSifre123!',
            'kvkk_onay': 'on',
        })
        self.assertEqual(r_eksik.status_code, 200)
        self.assertFalse(Kullanici.objects.filter(username='belgesiz_uye').exists())

        # Geçerli güncel Öğrenci Belgesi + Adli Sicil PDF ile kayıt başarılı olur ve ikisi de kaydedilir
        ogr_pdf = SimpleUploadedFile(
            'ogrenci.pdf',
            b'%PDF-1.4\n(Mehmet Kaya Samsun Universitesi Aktif Ogrenci YOKOGB12345678)',
            content_type='application/pdf',
        )
        sicil_pdf = SimpleUploadedFile(
            'sicil.pdf',
            b'%PDF-1.4\n(Mehmet Kaya ADLI SICIL KAYDI YOKTUR ADLI SICIL ARSIV KAYDI YOKTUR SICIL88776655)',
            content_type='application/pdf',
        )
        r_ok = self.client.post(reverse('kayit_ol'), {
            'username': 'belgeli_uye',
            'first_name': 'Mehmet',
            'last_name': 'Kaya',
            'email': 'mehmet.kaya@samsun.edu.tr',
            'password1': 'GucluSifre123!',
            'password2': 'GucluSifre123!',
            'ogrenci_belgesi': ogr_pdf,
            'sicil_belgesi': sicil_pdf,
            'kvkk_onay': 'on',
        })
        self.assertEqual(r_ok.status_code, 302)
        yeni = Kullanici.objects.get(username='belgeli_uye')
        self.assertTrue(OgrenciBelgesi.objects.filter(kullanici=yeni, onay_durumu=True).exists())
        self.assertTrue(SicilBelgesi.objects.filter(kullanici=yeni, onay_durumu=True).exists())

    def test_rest_api_v1_geojson_openapi_ve_dokumantasyon(self):
        # 1) Health & DHCP dinamik ag bilgisi
        r_health = self.client.get(reverse('api_health'))
        self.assertEqual(r_health.status_code, 200)
        hdata = r_health.json()
        self.assertEqual(hdata['durum'], 'ok')
        self.assertTrue(hdata['ag_yapisi']['dinamik_host_destegi'])

        # 2) İlan listesi & filtreleme
        r_list = self.client.get(reverse('api_ilanlar_listesi') + '?ilce=Atakum&max_fiyat=9000')
        self.assertEqual(r_list.status_code, 200)
        ldata = r_list.json()
        self.assertTrue(ldata['ok'])
        self.assertEqual(ldata['toplam'], 1)
        self.assertEqual(ldata['sonuclar'][0]['id'], self.ilan.id)
        # Kişisel e-posta / telefon sızdırılmamalı
        self.assertNotIn('email', ldata['sonuclar'][0]['sahip'])

        # 3) Tek ilan detayı
        r_det = self.client.get(reverse('api_ilan_detay', args=[self.ilan.id]))
        self.assertEqual(r_det.status_code, 200)
        self.assertEqual(r_det.json()['ilan']['baslik'], self.ilan.baslik)

        # 4) GeoJSON harita akışı
        r_geo = self.client.get(reverse('api_harita_geojson'))
        self.assertEqual(r_geo.status_code, 200)
        self.assertEqual(r_geo.json()['type'], 'FeatureCollection')
        self.assertEqual(r_geo.json()['toplam_pin'], 1)

        # 5) Canlı istatistikler & OpenAPI 3.0 & Docs sayfası
        self.assertEqual(self.client.get(reverse('api_istatistikler')).status_code, 200)
        r_oa = self.client.get(reverse('api_openapi_schema'))
        self.assertEqual(r_oa.status_code, 200)
        self.assertEqual(r_oa.json()['openapi'], '3.0.3')
        r_docs = self.client.get(reverse('api_docs'))
        self.assertEqual(r_docs.status_code, 200)
        self.assertIn('/api/v1/ilanlar/', r_docs.content.decode('utf-8'))

    def test_hibrit_gizlilik_ziyaretciye_adres_ve_kimlik_gizlenir(self):
        self.ilan.mahalle = 'Mimarsinan 293. Sokak Gizli Apartmani No:9'
        self.ilan.enlem = 41.34567
        self.ilan.boylam = 36.24567
        self.ilan.save(update_fields=['mahalle', 'enlem', 'boylam'])

        # 1) Anonim ziyaretçi ilan detayında açık sokak adresini, tam koordinatı ve kullanıcı adını görmemeli
        r_anon = self.client.get(reverse('ilan_detay', args=[self.ilan.id]))
        self.assertEqual(r_anon.status_code, 200)
        html_anon = r_anon.content.decode('utf-8')
        self.assertIn(self.ilan.baslik, html_anon)
        self.assertNotIn('293. Sokak Gizli Apartmani', html_anon)
        self.assertNotIn('41.34567', html_anon)
        self.assertNotIn(f'@{self.sahip.username}', html_anon)
        self.assertIn('Tam Sokak Konumu', html_anon)

        # Anonim REST API isteğinde de mahalle ve tam konum gizli olmalı
        r_api_anon = self.client.get(reverse('api_ilan_detay', args=[self.ilan.id]))
        api_anon = r_api_anon.json()['ilan']
        self.assertEqual(api_anon['mahalle'], '')
        self.assertTrue(api_anon['konum']['tam_konum_gizli'])
        self.assertIsNone(api_anon['konum']['google_haritalar_url'])
        self.assertEqual(api_anon['sahip']['kullanici_adi'], 'Doğrulanmış Öğrenci')

        # 2) Giriş yapmış doğrulanmış öğrenci her şeyi eksiksiz görmeli
        self.client.force_login(self.ogrenci)
        r_uye = self.client.get(reverse('ilan_detay', args=[self.ilan.id]))
        self.assertEqual(r_uye.status_code, 200)
        html_uye = r_uye.content.decode('utf-8')
        self.assertIn('293. Sokak Gizli Apartmani', html_uye)
        self.assertIn(f'@{self.sahip.username}', html_uye)
        self.assertIn('Yol Tarifi Al', html_uye)

    def test_tek_cihaz_oturum_kilidi_eski_cihazi_duser(self):
        from django.test import Client
        cihaz1 = Client()
        cihaz2 = Client()

        # 1. Cihaz giriş yapar ve /profil/ açılır
        self.assertTrue(cihaz1.login(username=self.ogrenci.username, password='TestPassword123!'))
        self.assertEqual(cihaz1.get(reverse('profil')).status_code, 200)

        # 2. Cihaz aynı hesaba giriş yapar -> 1. cihazın oturumu anında kapatılır
        self.assertTrue(cihaz2.login(username=self.ogrenci.username, password='TestPassword123!'))
        self.assertEqual(cihaz2.get(reverse('profil')).status_code, 200)

        # 1. Cihaz artık /profil/ sayfasına giremez (/giris/'e yönlendirilir)
        r_eski = cihaz1.get(reverse('profil'))
        self.assertEqual(r_eski.status_code, 302)
        self.assertIn('/giris/', r_eski['Location'])

    def test_ziyaret_gunlugu_ulke_sehir_ve_yonetim_sekmesi(self):
        from .models import ZiyaretGunlugu
        ZiyaretGunlugu.objects.create(
            kullanici=self.ogrenci,
            oturum_anahtari='testoturum1234',
            sayfa='/ilanlar/',
            sayfa_basligi='İlanlar & Harita',
            cihaz='Android',
            tarayici='Chrome',
            ulke='Türkiye',
            sehir='Samsun',
            ulke_kodu='TR',
            ip_ozet='89.252.153.***',
        )
        admin_user = Kullanici.objects.create_user(
            username='log_yonetici', email='logadmin@samsun.edu.tr', password='AdminPassword123!',
            is_staff=True, is_superuser=True, yonetici_rolu='SUPER', eposta_dogrulandi=True,
        )
        self.client.force_login(admin_user)
        # 2FA oturumunu işaretle
        s = self.client.session
        s['ke_admin_2fa_ok'] = admin_user.id
        s.save()

        r = self.client.get(reverse('yonetim_dashboard') + '?sekme=ziyaretciler')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode('utf-8')
        self.assertIn('Türkiye', html)
        self.assertIn('Samsun', html)
        self.assertIn('İlanlar &amp; Harita', html)
        self.assertIn(f'@{self.ogrenci.username}', html)

    def test_google_play_assetlinks_seo_ve_hesap_silme(self):
        # 1) robots.txt, sitemap.xml ve /.well-known/assetlinks.json 200 dönmeli
        r_rob = self.client.get(reverse('robots_txt'))
        self.assertEqual(r_rob.status_code, 200)
        self.assertIn('Sitemap:', r_rob.content.decode('utf-8'))

        r_map = self.client.get(reverse('sitemap_xml'))
        self.assertEqual(r_map.status_code, 200)
        self.assertIn('<urlset', r_map.content.decode('utf-8'))

        r_al = self.client.get(reverse('android_assetlinks'))
        self.assertEqual(r_al.status_code, 200)

        # 2) Hesap silme sayfası ziyaretçiye politika gösterir, üyeye şifre+onayla silme yapar
        self.assertEqual(self.client.get(reverse('hesap_sil')).status_code, 200)
        silinecek = Kullanici.objects.create_user(
            username='silinecek_ogr', email='sil@samsun.edu.tr', password='SilPassword123!',
            eposta_dogrulandi=True,
        )
        self.client.force_login(silinecek)
        r_del = self.client.post(reverse('hesap_sil'), {
            'password': 'SilPassword123!',
            'onay_metni': 'HESABIMI SIL',
        })
        self.assertEqual(r_del.status_code, 302)
        self.assertFalse(Kullanici.objects.filter(username='silinecek_ogr').exists())

    def test_sohbet_ve_soru_dis_iletisim_engeli(self):
        from .verification import dis_iletisim_ihlali_tespit_et
        engellenenler = [
            "Beni 0532 123 45 67 numarasından ara",
            "sıfır beş üç iki bir iki üç dört",
            "WhatsApp'tan yaz konuşalım",
            "wp gel knk",
            "instadan ekle @omer_test",
            "Numaranı ver oradan konuşalım",
            "bana numaranı versene",
            "numaranı bana verir misin",
            "telini atsana",
            "instagramını söyler misin",
            "i n s t a ver",
            "mailini versene",
            "bana mail at",
            "e-posta adresin ne",
            "gmailim ahmet55",
            "samsun.edu.tr den yaz",
            "beni ara konuşalım",
            "site dışı konuşalım",
            "mailim test@gmail.com yaz",
            "TR33 0006 1005 1978 6457 8413 26 hesaba at",
        ]
        for ornek in engellenenler:
            ihlal, msj = dis_iletisim_ihlali_tespit_et(ornek)
            self.assertTrue(ihlal, f"Engellenmesi gerekirdi: {ornek}")
            self.assertTrue(len(msj) > 10)

        # Normal öğrenci mesajları engellenmemeli (kira/oda/tarih/İsmail gibi isimler serbest)
        serbestler = [
            "Merhaba İsmail, Atakum 2+1 ev için kira 7500 TL mi?",
            "Saat 14:30 gibi evi görmeye gelebilir miyim?",
            "Faturalar aylık ortalama 1200 TL civarı tutuyor.",
            "Evde internet ve doğalgaz var mı, tramvaya kaç dakika?",
        ]
        for ornek in serbestler:
            ihlal, _ = dis_iletisim_ihlali_tespit_et(ornek)
            self.assertFalse(ihlal, f"Normal mesaj engellenmemeliydi: {ornek}")

    def test_kisisel_veri_ve_pdf_sifreleme_at_rest(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.db import connection
        from .encryption import DOSYA_ONEK, METIN_ONEK
        from .models import OgrenciBelgesi

        # 1) Veritabanında telefon numarası ham SQL'de şifreli (enc:v1:), ORM'de düz metin olmalı
        profil = KullaniciProfili.objects.get_or_create(kullanici=self.ogrenci)[0]
        profil.telefon_numarasi = '05321112233'
        profil.save()
        with connection.cursor() as cur:
            cur.execute("SELECT telefon_numarasi FROM core_kullaniciprofili WHERE id = %s", [profil.id])
            ham_db = cur.fetchone()[0]
        self.assertTrue(ham_db.startswith(METIN_ONEK))
        self.assertNotIn('05321112233', ham_db)
        profil.refresh_from_db()
        self.assertEqual(profil.telefon_numarasi, '05321112233')

        # 2) Yüklenen PDF diskte AES/Fernet ile şifreli (KE_ENC_V1:) saklanmalı, yetkili indirmede %PDF- dönmeli
        sahte_pdf = SimpleUploadedFile("ogrenci.pdf", b"%PDF-1.4\nSamsun Universitesi Aktif Ogrenci", content_type="application/pdf")
        ob = self.ogrenci.ogrenci_belgesi
        ob.dosya = sahte_pdf
        ob.save()
        with open(ob.dosya.path, 'rb') as f:
            disk_bayt = f.read()
        self.assertTrue(disk_bayt.startswith(DOSYA_ONEK))
        self.assertNotIn(b'%PDF-1.4', disk_bayt)

        self.client.force_login(self.ogrenci)
        r_pdf = self.client.get(reverse('korumali_belge_goruntule', args=['ogrenci', ob.id]))
        self.assertEqual(r_pdf.status_code, 200)
        self.assertTrue(r_pdf.content.startswith(b'%PDF-1.4'))
        ob.dosya.delete(save=False)

    def test_kampus_ai_onbin_tl_alti_dinamik_listeleme(self):
        from unittest.mock import patch
        Ilan.objects.create(
            kullanici=self.ogrenci, baslik="Atakum Ekonomik Oda", aciklama="Temiz ev",
            fiyat=6500, ilce="Atakum", mahalle="Türkiş", oda_sayisi="2+1",
            kampus_yakinligi="OMÜ Kurupelit Kampüsü", is_active=True, yayin_durumu='Yayında',
        )
        Ilan.objects.create(
            kullanici=self.ogrenci, baslik="Canik Uygun 1+1", aciklama="Kampüse yakın",
            fiyat=8500, ilce="Canik", mahalle="Kuzey Yıldızı", oda_sayisi="1+1",
            kampus_yakinligi="Samsun Üni. Canik Kampüsü", is_active=True, yayin_durumu='Yayında',
        )
        Ilan.objects.create(
            kullanici=self.ogrenci, baslik="Lüks Pahalı Daire", aciklama="Deniz manzaralı",
            fiyat=14500, ilce="Atakum", mahalle="Sahil", oda_sayisi="3+1",
            kampus_yakinligi="Tramvay Hattı / Merkez", is_active=True, yayin_durumu='Yayında',
        )
        with patch('core.ai_engine._gemini_cagir', return_value=None):
            r = self.client.post(
                reverse('ai_sohbet_api'),
                data='{"mesaj": "10.000 TL altı ilanlar"}',
                content_type='application/json',
            )
        self.assertEqual(r.status_code, 200)
        veri = r.json()
        fiyatlar = [i['fiyat'] for i in veri['ilanlar']]
        self.assertTrue(len(fiyatlar) >= 2)
        self.assertTrue(all(f <= 10000 for f in fiyatlar))
        self.assertNotIn(14500, fiyatlar)
        self.assertIn('max_fiyat=10000', veri.get('filtre_url', ''))

    def test_mobil_uygulama_gorunumu_ve_csrf_cerez(self):
        r_home = self.client.get(reverse('ana_sayfa'))
        self.assertEqual(r_home.status_code, 200)
        html = r_home.content.decode('utf-8')
        self.assertIn('ke-bottom-nav', html)
        self.assertIn('ke-mobile-search', html)
        self.assertIn('ke-mobile-stat-grid', html)
        self.assertIn('Öne Çıkan İlanlar', html)

        r_login = self.client.get(reverse('giris_yap'))
        self.assertEqual(r_login.status_code, 200)
        self.assertIn('csrftoken', r_login.cookies)

    def test_belge_onaysiz_kullanici_detay_ve_mesaj_kilidi(self):
        # Belgeleri henüz onaylanmamış (İncelemede) öğrenci giriş yapsa bile ilan detayı/konum ve mesajlaşma kilitli olmalı
        bekleyen = Kullanici.objects.create_user(
            username='onay_bekleyen', email='bekleyen@samsun.edu.tr', password='TestPassword123!',
            eposta_dogrulandi=True, hesap_durumu='İncelemede',
        )
        OgrenciBelgesi.objects.create(kullanici=bekleyen, onay_durumu=False, durum='İncelemede')
        SicilBelgesi.objects.create(kullanici=bekleyen, onay_durumu=False, durum='İncelemede')

        self.ilan.mahalle = 'Gizli Sokak No 99'
        self.ilan.save(update_fields=['mahalle'])

        self.client.force_login(bekleyen)

        # 1) İlan detayında açık sokak/sahip/konum kilitli olmalı
        r_det = self.client.get(reverse('ilan_detay', args=[self.ilan.id]))
        self.assertEqual(r_det.status_code, 200)
        html = r_det.content.decode('utf-8')
        self.assertNotIn('Gizli Sokak No 99', html)
        self.assertNotIn('@ilan_sahibi', html)
        self.assertIn('Belgeleriniz Onay Aşamasında', html)

        # 2) Soru sorma engellenmeli
        r_soru = self.client.post(reverse('ilan_detay', args=[self.ilan.id]), {'soru_gonder': '1', 'soru_metni': 'Merhaba'})
        self.assertEqual(r_soru.status_code, 302)
        self.assertIn('/basvuru-durumu/', r_soru['Location'])
        self.assertEqual(IlanSoru.objects.count(), 0)

        # 3) Mesajlar kutusu ve DM sohbeti kilitli olmalı
        r_msg = self.client.get(reverse('mesajlar_kutusu'))
        self.assertEqual(r_msg.status_code, 302)
        self.assertIn('/basvuru-durumu/', r_msg['Location'])

        r_dm = self.client.post(
            reverse('sohbet_detay', args=[self.sahip.id]),
            {'icerik': 'Merhaba'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(r_dm.status_code, 403)
        self.assertEqual(Mesaj.objects.count(), 0)
