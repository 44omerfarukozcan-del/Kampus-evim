import os
from django.conf import settings
from django.core.management.base import BaseCommand
from core.models import (
    Kullanici, KullaniciProfili, SicilBelgesi,
    Ilan, IlanFotograf, IlanSoru, Favori
)


OGRENCILER = [
    ('zeynep_k', 'Zeynep', 'Karadeniz', 'zeynep.karadeniz@samsun.edu.tr', 'Yazılım Mühendisliği', '0532 411 22 01', 'Hayır', 'Erken Yatarım', 'Fark Etmez', 'Çok Titizim'),
    ('emre_ylmz', 'Emre', 'Yılmaz', 'emre.yilmaz@samsun.edu.tr', 'Havacılık ve Uzay Müh.', '0533 522 33 02', 'Hayır', 'Gece Kuşuyum', 'Var / Severim', 'Orta / Normal'),
    ('elif_dmr', 'Elif', 'Demir', 'elif.demir@samsun.edu.tr', 'Mimarlık', '0535 633 44 03', 'Fark Etmez', 'Esnek', 'Var / Severim', 'Çok Titizim'),
    ('burak_ak', 'Burak', 'Aksoy', 'burak.aksoy@samsun.edu.tr', 'Biyomedikal Mühendisliği', '0536 744 55 04', 'Hayır', 'Erken Yatarım', 'İstemiyorum', 'Orta / Normal'),
    ('selin_c', 'Selin', 'Çelik', 'selin.celik@samsun.edu.tr', 'Psikoloji', '0537 855 66 05', 'Hayır', 'Esnek', 'Var / Severim', 'Çok Titizim'),
    ('mert_oz', 'Mert', 'Öztürk', 'mert.ozturk@samsun.edu.tr', 'Endüstri Mühendisliği', '0538 966 77 06', 'Evet', 'Gece Kuşuyum', 'Fark Etmez', 'Rahatım'),
    ('irem_sn', 'İrem', 'Şahin', 'irem.sahin@samsun.edu.tr', 'Tıp Fakültesi', '0539 177 88 07', 'Hayır', 'Erken Yatarım', 'İstemiyorum', 'Çok Titizim'),
    ('kagan_t', 'Kağan', 'Taşdemir', 'kagan.tasdemir@samsun.edu.tr', 'Uçak Bakım ve Onarım', '0541 288 99 08', 'Fark Etmez', 'Esnek', 'Fark Etmez', 'Orta / Normal'),
    ('ceren_ay', 'Ceren', 'Aydın', 'ceren.aydin@samsun.edu.tr', 'İngiliz Dili ve Edebiyatı', '0542 399 10 09', 'Hayır', 'Gece Kuşuyum', 'Var / Severim', 'Orta / Normal'),
    ('yusuf_klc', 'Yusuf', 'Kılıç', 'yusuf.kilic@samsun.edu.tr', 'Bilgisayar Mühendisliği', '0543 410 21 10', 'Hayır', 'Gece Kuşuyum', 'Fark Etmez', 'Orta / Normal'),
]

ILANLAR = [
    {
        'kullanici': 'zeynep_k',
        'baslik': 'Atakum Mimar Sinan Tramvay Durağına 3 Dk 2+1 Daireye Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': '2+1',
        'fiyat': 7500,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.3292,
        'boylam': 36.2725,
        'kapak': 'ilan_resimleri/demo_01.jpg',
        'galeri': ['ilan_resimleri/demo_02.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Atakum Mimar Sinan Mahallesi'nde, tramvay durağına ve sahile 3 dakika yürüme mesafesinde, sıfır ayarında "
            "2+1 eşyalı dairemde boş olan güneş alan odaya düzenli bir kadın öğrenci ev arkadaşı arıyorum.\n\n"
            "• Fiber internet (100 Mbps), çamaşır makinesi, bulaşık makinesi, çalışma masası hazır.\n"
            "• Samsun Üniversitesi Canik Kampüsü'ne ve OMÜ'ye tek tramvayla kolay ulaşım.\n"
            "• Sessiz, ders çalışmaya uygun ve temiz bir ev ortamımız var."
        ),
        'soru': ('elif_dmr', 'Merhaba, kira tutarına aidat dahil mi acaba?', 'Merhaba Elif, evet apartman aidatı ve fiber internet kiraya dahil, sadece elektrik/su/doğalgazı ortak paylaşıyoruz.'),
    },
    {
        'kullanici': 'emre_ylmz',
        'baslik': 'Canik Kampüsüne 10 Dk Yürüme Mesafesinde Ferah 3+1 Öğrenci Evi',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Canik',
        'kampus_yakinligi': 'Samsun Üni. Canik Kampüsü',
        'oda_sayisi': '3+1',
        'fiyat': 5800,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.2752,
        'boylam': 36.3610,
        'kapak': 'ilan_resimleri/demo_07.jpg',
        'galeri': ['ilan_resimleri/demo_08.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Samsun Üniversitesi Canik Kampüsü'ne yürüyerek 10 dakika mesafede, 3+1 geniş dairede 2 mühendislik öğrencisi "
            "kalıyoruz. 3. odamız boşaldığı için uyumlu bir öğrenci arkadaş arıyoruz.\n\n"
            "• Her öğrencinin kendine ait ayrı odası ve çalışma masası mevcut.\n"
            "• Doğalgaz kombili, ısı yalıtımlı bina; kışın faturalar oldukça ekonomik geliyor.\n"
            "• Market, fırın ve otobüs durağı binanın hemen önünde."
        ),
        'soru': ('yusuf_klc', 'Evde çalışma odası/masa durumu nasıl? Kendi monitörümü getireceğim.', 'Odada 140 cm genişliğinde çalışma masası ve ergonomik sandalye var, çift monitör bile rahat sığar.'),
    },
    {
        'kullanici': 'elif_dmr',
        'baslik': 'Atakum Denizevleri Deniz Manzaralı Balkonlu 2+1 Daireye Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': '2+1',
        'fiyat': 8500,
        'esya_durumu': True,
        'faturalar_dahil': True,
        'enlem': 41.3208,
        'boylam': 36.2865,
        'kapak': 'ilan_resimleri/demo_03.jpg',
        'galeri': ['ilan_resimleri/demo_01.jpg', 'ilan_resimleri/demo_05.jpg'],
        'aciklama': (
            "Denizevleri tramvay durağına 4 dakika mesafede, geniş deniz manzaralı balkonlu, aydınlık 2+1 dairede "
            "boş odaya ev arkadaşı arıyorum. Tüm faturalar ve internet aylık fiyata dahildir.\n\n"
            "• Evde 1 adet sakin, aşılı kedim var; hayvansever arkadaşlar tercih sebebidir.\n"
            "• Mimarlık öğrencisiyim, ortak alanların temizliğine özen gösteriyorum."
        ),
        'soru': ('selin_c', 'Kedinizle anlaşırım, ben de çok severim! Depozito istiyor musunuz?', 'Depozito olarak yarım kira alıyorum, çıkarken sorunsuz iade ediyorum. Dilersen gelip evi görebilirsin!'),
    },
    {
        'kullanici': 'kagan_t',
        'baslik': 'Ballıca Kampüsü Yakını 19 Mayıs Merkezde Eşyalı 2+1 Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': '19 Mayıs (Ballıca)',
        'kampus_yakinligi': 'Samsun Üni. Ballıca Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 5200,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.4915,
        'boylam': 36.0820,
        'kapak': 'ilan_resimleri/demo_04.jpg',
        'galeri': ['ilan_resimleri/demo_02.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Samsun Üniversitesi Ballıca Kampüsü'ne dolmuşla 8 dakika mesafede, 19 Mayıs ilçe merkezinde modern "
            "1+1/2+1 tarzı açık mutfaklı daireme havacılık veya mühendislik bölümünden ev arkadaşı arıyorum.\n\n"
            "• Sabah derslerine servis ve dolmuş durağı 2 dakika yürüme mesafesinde.\n"
            "• Tüm beyaz eşyalar yeni, doğalgaz aktif."
        ),
        'soru': ('emre_ylmz', 'Ballıca kampüsüne sabah ilk ders için dolmuş kaç dakikada bir geçiyor?', 'Sabah 07:30 itibarıyla her 10 dakikada bir ring ve dolmuş kalkıyor, 8 dakikada kampüs kapısındasın.'),
    },
    {
        'kullanici': 'selin_c',
        'baslik': 'Atakum Yenimahalle Modern 1+1 Daireye Düzenli Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'OMÜ Kurupelit Kampüsü',
        'oda_sayisi': '1+1',
        'fiyat': 6400,
        'esya_durumu': True,
        'faturalar_dahil': True,
        'enlem': 41.3390,
        'boylam': 36.2480,
        'kapak': 'ilan_resimleri/demo_10.jpg',
        'galeri': ['ilan_resimleri/demo_05.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Atakum Yenimahalle'de yeni binada, güvenlik kameralı apartmanda, tramvay ve kafe caddesine çok yakın "
            "tam eşyalı daire. Elektrik, su, doğalgaz ve internet dahil kişi başı 6.400 TL.\n\n"
            "• Psikoloji 3. sınıf öğrencisiyim, karşılıklı saygılı ve huzurlu bir ev ortamı arıyorum."
        ),
        'soru': None,
    },
    {
        'kullanici': 'burak_ak',
        'baslik': 'İlkadım Çiftlik Caddesi Yakını Merkezi 2+1 Evde Tek Kişilik Oda',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'İlkadım',
        'kampus_yakinligi': 'Samsun Üni. Canik Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 5500,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.2874,
        'boylam': 36.3318,
        'kapak': 'ilan_resimleri/demo_02.jpg',
        'galeri': ['ilan_resimleri/demo_01.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "İlkadım merkezde, Cumhuriyet Meydanı ve tramvaya 6 dakika mesafede, Canik Kampüsü otobüslerinin geçtiği "
            "güzergahta temiz 2+1 dairede tek kişilik boş oda.\n\n"
            "• Sigara kullanmayan, erken yatıp derslerine odaklanan öğrenci arkadaşlar önceliklidir.\n"
            "• Ev tamamen eşyalı, sadece valizinizi alıp yerleşebilirsiniz."
        ),
        'soru': ('yusuf_klc', 'Apartmanda asansör ve doğalgaz var mı?', 'Evet, 4. katta asansörlü ve kombili daire.'),
    },
    {
        'kullanici': 'irem_sn',
        'baslik': 'OMÜ Kurupelit Kapısına 5 Dk Sessiz & Titiz 2+1 Öğrenci Dairesi',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'OMÜ Kurupelit Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 7200,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.3625,
        'boylam': 36.1975,
        'kapak': 'ilan_resimleri/demo_05.jpg',
        'galeri': ['ilan_resimleri/demo_09.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Kurupelit tramvay durağına ve üniversite girişine çok yakın, yepyeni mobilyalı, güneş alan 2+1 dairede "
            "boş odaya özellikle tıp, sağlık veya mühendislik öğrencisi arkadaş arıyorum.\n\n"
            "• Sınav dönemlerinde sessizliğe dikkat eden, temizlik konusunda titiz bir ortamımız var.\n"
            "• Bireysel kombi, geniş gardırop ve kitaplık odada mevcut."
        ),
        'soru': None,
    },
    {
        'kullanici': 'mert_oz',
        'baslik': 'Atakum Türkiş Tramvay Karşısı 3+1 Geniş Öğrenci Evinde Boş Oda',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': '3+1',
        'fiyat': 6000,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.3358,
        'boylam': 36.2568,
        'kapak': 'ilan_resimleri/demo_11.jpg',
        'galeri': ['ilan_resimleri/demo_08.jpg', 'ilan_resimleri/demo_03.jpg'],
        'aciklama': (
            "Atakum Türkiş tramvay durağına 2 dakika yürüme mesafesinde, 135 m² ferah 3+1 dairede 3. ev arkadaşımızı "
            "arıyoruz. Geniş salon, büyük mutfak ve sahil manzaralı balkon mevcut.\n\n"
            "• İki endüstri mühendisliği öğrencisiyiz, samimi ve rahat bir ortamımız var.\n"
            "• Yüksek hızlı fiber internet ve Netflix/ortak çalışma alanı hazır."
        ),
        'soru': None,
    },
    {
        'kullanici': 'yusuf_klc',
        'baslik': 'Canik veya İlkadım Çevresinde Temiz, Fiber İnternetli Oda Arıyorum',
        'ilan_turu': 'Oda Arayan',
        'ilce': 'Canik',
        'kampus_yakinligi': 'Samsun Üni. Canik Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 6500,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.2785,
        'boylam': 36.3560,
        'kapak': '',
        'galeri': [],
        'aciklama': (
            "Samsun Üniversitesi Bilgisayar Mühendisliği 2. sınıf öğrencisiyim. Canik Kampüsü'ne kolay ulaşabileceğim "
            "Canik veya İlkadım civarında tek kişilik oda arıyorum.\n\n"
            "• Sigara kullanmıyorum, düzenli ve sessiz biriyim.\n"
            "• Evde fiber internet olması ve sakin bir çalışma ortamı benim için önemli.\n"
            "• Bütçem 6.500 TL civarıdır, hemen taşınabilirim."
        ),
        'soru': None,
    },
    {
        'kullanici': 'ceren_ay',
        'baslik': 'Atakum Körfez Marina Yakını 2+1 Aydınlık Daireye Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'OMÜ Kurupelit Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 7800,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.3512,
        'boylam': 36.2240,
        'kapak': 'ilan_resimleri/demo_09.jpg',
        'galeri': ['ilan_resimleri/demo_13.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Atakum Körfez bölgesinde sahile 200 metre mesafede, yenilenmiş parkeli, gün boyu güneş alan 2+1 dairede "
            "boş odaya ev arkadaşı arıyorum.\n\n"
            "• Kütüphane ve kafelere yürüme mesafesinde, güvenli site içerisinde.\n"
            "• Mutfak gereçlerinden ütüye kadar her şey eksiksiz."
        ),
        'soru': None,
    },
    {
        'kullanici': 'zeynep_k',
        'baslik': 'Atakum Ömürevleri Tramvay Yanı 1+0 Stüdyo Paylaşımı / Devir',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': '1+0 (Stüdyo)',
        'fiyat': 6900,
        'esya_durumu': True,
        'faturalar_dahil': True,
        'enlem': 41.3248,
        'boylam': 36.2798,
        'kapak': 'ilan_resimleri/demo_14.jpg',
        'galeri': ['ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Ömürevleri tramvay durağının hemen yanında, öğrenci rezidansında 7/24 güvenlikli ve tüm faturalar dahil "
            "modern stüdyo daire. Stajım nedeniyle şehir dışına çıkacağım için yerime güvenilir bir öğrenci arıyorum.\n\n"
            "• Elektrik, su, sıcak su, internet ve spor salonu fiyata dahil!"
        ),
        'soru': None,
    },
    {
        'kullanici': 'burak_ak',
        'baslik': 'İlkadım 56lar Bölgesinde 2+1 Balkonlu Öğrenci Dairesine Arkadaş',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'İlkadım',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': '2+1',
        'fiyat': 6200,
        'esya_durumu': True,
        'faturalar_dahil': True,
        'enlem': 41.2815,
        'boylam': 36.3388,
        'kapak': 'ilan_resimleri/demo_15.jpg',
        'galeri': ['ilan_resimleri/demo_01.jpg', 'ilan_resimleri/demo_12.jpg'],
        'aciklama': (
            "İlkadım 56'lar mevkisinde, hem Canik Kampüsü hem Atakum yönüne tüm ulaşım araçlarının geçtiği merkezi "
            "konumda, ferah balkonlu 2+1 dairede boş oda.\n\n"
            "• Apartman aile apartmanıdır, çok sakin ve güvenlidir.\n"
            "• Ev eşyaları yeni ve bakımlıdır."
        ),
        'soru': None,
    },
    {
        'kullanici': 'kagan_t',
        'baslik': 'Tekkeköy Tramvay Hattı Yakını 2+1 Uygun Bütçeli Öğrenci Evi',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Tekkeköy',
        'kampus_yakinligi': 'Samsun Üni. Canik Kampüsü',
        'oda_sayisi': '2+1',
        'fiyat': 4800,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.2295,
        'boylam': 36.4290,
        'kapak': 'ilan_resimleri/demo_06.jpg',
        'galeri': ['ilan_resimleri/demo_12.jpg', 'ilan_resimleri/demo_07.jpg'],
        'aciklama': (
            "Tekkeköy tramvay güzergahı üzerinde, Canik Kampüsü'ne 15 dakikada ulaşım sağlayan ekonomik 2+1 dairede "
            "ev arkadaşı arıyorum. Öğrenci bütçesine en uygun seçeneklerden biridir.\n\n"
            "• Geniş yenilenmiş mutfak, doğalgaz kombi ve ayrı yatak odaları mevcut."
        ),
        'soru': None,
    },
    {
        'kullanici': 'selin_c',
        'baslik': 'Atakum Sahil Bandında Çalışma Masalı & Aydınlık Oda Arıyorum',
        'ilan_turu': 'Oda Arayan',
        'ilce': 'Atakum',
        'kampus_yakinligi': 'Tramvay Hattı / Merkez',
        'oda_sayisi': 'Paylaşımlı Oda',
        'fiyat': 7000,
        'esya_durumu': True,
        'faturalar_dahil': False,
        'enlem': 41.3335,
        'boylam': 36.2632,
        'kapak': '',
        'galeri': [],
        'aciklama': (
            "Atakum sahil veya tramvay hattı üzerinde, düzenli ve temiz bir evde tek kişilik oda arıyorum. "
            "Psikoloji öğrencisiyim, adli sicil belgem onaylıdır.\n\n"
            "• Sigara kullanmıyorum, ortak yaşam kurallarına ve temizliğe çok önem veririm.\n"
            "• İlan sahipleri DM üzerinden iletişime geçebilir."
        ),
        'soru': None,
    },
    {
        'kullanici': 'emre_ylmz',
        'baslik': 'Canik Kuzey Yıldızı Sitesi Güvenlikli 3+1 Daireye Ev Arkadaşı',
        'ilan_turu': 'Ev Arkadaşı Arayan',
        'ilce': 'Canik',
        'kampus_yakinligi': 'Samsun Üni. Canik Kampüsü',
        'oda_sayisi': '3+1',
        'fiyat': 6300,
        'esya_durumu': True,
        'faturalar_dahil': True,
        'enlem': 41.2692,
        'boylam': 36.3735,
        'kapak': 'ilan_resimleri/demo_12.jpg',
        'galeri': ['ilan_resimleri/demo_07.jpg', 'ilan_resimleri/demo_06.jpg'],
        'aciklama': (
            "Canik Kuzey Yıldızı bölgesinde, Samsun Üniversitesi Canik Kampüsü'ne 5 dakika mesafede, 7/24 güvenlikli "
            "ve otoparklı modern sitede 3+1 dairede boş odaya öğrenci arkadaş arıyoruz.\n\n"
            "• Odada baza, gardırop, geniş çalışma masası ve kitaplık hazır.\n"
            "• Site içinde spor alanı ve market bulunuyor."
        ),
        'soru': ('burak_ak', 'Sitede aidat ne kadar tutuyor?', 'Aidat kişi başı yaklaşık 350 TL geliyor, sıcak su ve merkezi sistem oldukça verimli.'),
    },
]


class Command(BaseCommand):
    help = "KampüsEvim sunumu için 15 adet gerçekçi Samsun öğrenci ilanı, fotoğraf galerisi ve onaylı hesap oluşturur."

    def add_arguments(self, parser):
        parser.add_argument(
            '--clean-test',
            action='store_true',
            help='Eski test/dummy ilanlarını (başlığı test veya açıklaması ... olanları) temizler.',
        )

    def handle(self, *args, **options):
        if options['clean_test']:
            silinen, _ = Ilan.objects.filter(
                baslik__iregex=r'^(test|atakum da daire arıyorum|ilkadım kiralık daire)$'
            ).delete()
            self.stdout.write(self.style.WARNING(f"🧹 {silinen} eski test kaydı temizlendi."))

        # 1. Örnek doğrulanmış öğrenci hesapları, profiller ve onaylı adli sicil kayıtları
        kullanici_haritasi = {}
        ornek_pdf = 'sicil_belgeleri/onayli_ornek.pdf'
        pdf_tam_yol = os.path.join(settings.MEDIA_ROOT, ornek_pdf)
        os.makedirs(os.path.dirname(pdf_tam_yol), exist_ok=True)
        if not os.path.exists(pdf_tam_yol):
            with open(pdf_tam_yol, 'wb') as f:
                f.write(b'%PDF-1.4\n% KampusEvim Onayli Demo Belge\n')

        for uname, ad, soyad, email, bolum, tel, sigara, uyku, evcil, temizlik in OGRENCILER:
            user, created = Kullanici.objects.get_or_create(
                username=uname,
                defaults={
                    'first_name': ad,
                    'last_name': soyad,
                    'email': email,
                    'eposta_dogrulandi': True,
                    'is_active': True,
                }
            )
            if created:
                user.set_password('KampusEvim2026!')
                user.save()

            profil, _ = KullaniciProfili.objects.get_or_create(kullanici=user)
            profil.bolum = bolum
            profil.telefon_numarasi = tel
            profil.sigara_kullanimi = sigara
            profil.uyku_duzeni = uyku
            profil.evcil_hayvan = evcil
            profil.temizlik_aliskanligi = temizlik
            profil.save()

            sicil, _ = SicilBelgesi.objects.get_or_create(
                kullanici=user,
                defaults={'dosya': ornek_pdf, 'onay_durumu': True}
            )
            if not sicil.onay_durumu:
                sicil.onay_durumu = True
                sicil.save(update_fields=['onay_durumu'])

            kullanici_haritasi[uname] = user

        # 2. 15 gerçekçi Samsun ilanı + çoklu fotoğraf galerisi + örnek soru/cevaplar
        olusturulan = 0
        for veri in ILANLAR:
            sahip = kullanici_haritasi[veri['kullanici']]
            ilan, created = Ilan.objects.update_or_create(
                baslik=veri['baslik'],
                defaults={
                    'kullanici': sahip,
                    'aciklama': veri['aciklama'],
                    'ilan_turu': veri['ilan_turu'],
                    'ilce': veri['ilce'],
                    'kampus_yakinligi': veri['kampus_yakinligi'],
                    'fiyat': veri['fiyat'],
                    'oda_sayisi': veri['oda_sayisi'],
                    'esya_durumu': veri['esya_durumu'],
                    'faturalar_dahil': veri['faturalar_dahil'],
                    'enlem': veri['enlem'],
                    'boylam': veri['boylam'],
                    'ilan_resmi': veri['kapak'],
                    'is_active': True,
                }
            )
            if created:
                olusturulan += 1

            # Çoklu galeri fotoğrafları (Oda Arayan için temizle, Ev Arkadaşı Arayan için ekle)
            if veri['ilan_turu'] == 'Oda Arayan':
                ilan.ek_fotograflar.all().delete()
            else:
                mevcut_galeri = set(ilan.ek_fotograflar.values_list('resim', flat=True))
                for foto_yolu in veri['galeri']:
                    if foto_yolu not in mevcut_galeri:
                        IlanFotograf.objects.create(ilan=ilan, resim=foto_yolu)

            # Örnek soru-cevap
            if veri['soru']:
                soran_uname, soru_metni, cevap_metni = veri['soru']
                soran = kullanici_haritasi[soran_uname]
                IlanSoru.objects.get_or_create(
                    ilan=ilan,
                    soran=soran,
                    soru_metni=soru_metni,
                    defaults={'cevap_metni': cevap_metni}
                )

        # Birkaç örnek favori
        ilk_ilanlar = list(Ilan.objects.filter(is_active=True)[:3])
        for ilan in ilk_ilanlar:
            Favori.objects.get_or_create(kullanici=kullanici_haritasi['yusuf_klc'], ilan=ilan)

        self.stdout.write(self.style.SUCCESS(
            f"✅ İşlem tamamlandı! {olusturulan} yeni ilan eklendi. Toplam aktif ilan: {Ilan.objects.filter(is_active=True).count()}"
        ))
