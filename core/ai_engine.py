import base64
import json
import logging
import re
import urllib.request
import urllib.error
from django.conf import settings
from django.db.models import Avg
from django.urls import reverse
from .models import Ilan, KullaniciProfili

logger = logging.getLogger(__name__)

SITE_REHBERI = (
    "Sen KampüsEvim platformunun (Samsun'daki üniversite öğrencileri — Samsun Üniversitesi ve OMÜ — için "
    ".edu.tr e-posta, güncel e-Devlet Öğrenci Belgesi ve Adli Sicil Belgesi doğrulamalı güvenli ev arkadaşı platformu) yapay zeka asistanı KampüsAI'sın.\n"
    "Platform kayıt şartları ve özellikleri:\n"
    "- Kayıt Şartları (/kayit/): Üye olabilmek için en başta 3 şart zorunludur: (1) .edu.tr uzantılı üniversite e-posta adresi, "
    "(2) Güncel e-Devlet Öğrenci Belgesi (PDF), (3) e-Devlet Adli Sicil & Arşiv Kaydı Belgesi (PDF). Bu iki PDF yüklenmeden üye olunamaz!\n"
    "- Yapay Zekâ Belge Doğrulaması (/basvuru-durumu/): Kayıt sırasında yüklenen öğrenci belgesi (Aktif Öğrenci) ve adli sicil belgesi ('Adli Sicil Kaydı Yoktur') "
    "yapay zekâ tarafından anında okunup doğrulanır. Temiz ve ad-soyad eşleşen belgeler otomatik onaylanır; belirsiz belgeler otomatik reddedilmeden yönetici insan incelemesine düşer.\n"
    "- Profilim (/profil/): Profil fotoğrafı ekleme (+10 güven puanı), telefon (+10), bölüm ve yaşam alışkanlıkları (sigara, uyku, evcil hayvan, temizlik, misafir, bütçe) güncelleme.\n"
    "- İlan Ver (/ilan-ekle/): Hem güncel öğrenci belgesi hem adli sicil belgesi onaylı öğrenciler ilan verebilir; KampüsAI İlan Yazarı, 6 galeri fotoğrafı ve otomatik Samsun sokak/site haritası bulunur.\n"
    "- Tüm İlanlar (/ilanlar/): İlçe (Atakum, İlkadım, Canik, 19 Mayıs/Ballıca, Tekkeköy), kampüs, bütçe, yaşam tarzı filtreleri ve interaktif tam konum haritası.\n"
    "- Favoriler (/favorilerim/): İlan kartlarındaki kalp butonuyla kaydetme.\n"
    "- Mesajlar (/mesajlar/) ve Soru-Cevap: Canlı sohbet, kapora/IBAN dolandırıcılık uyarısı, kullanıcı engelleme ve anlık e-posta bildirimi.\n"
    "- Güvenlik & KVKK (/gizlilik-politikasi/): Belgeler herkese açık alan dışında şifreli/korumalı klasörde tutulur ve hiçbir kullanıcıyla paylaşılmaz. WhatsApp/SMS telefon doğrulaması yakında aktif olacaktır.\n"
    "Her zaman kısa, samimi, net ve Türkçe yanıt ver."
)


def _normalize_tr(metin):
    """Türkçe karakterleri küçük harfe güvenli biçimde çevirir."""
    if not metin:
        return ''
    tablo = str.maketrans('İIŞĞÜÖÇ', 'iışğüöç')
    return metin.translate(tablo).lower().strip()


def _gemini_cagir(sistem_talimati, kullanici_mesaji, timeout=15):
    """GEMINI_API_KEY tanımlıysa Google Gemini REST API'yi çağırır; başarısızsa None döner."""
    api_key = getattr(settings, 'GEMINI_API_KEY', '').strip()
    if not api_key:
        return None

    birincil = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')
    modeller = [birincil]
    for yedek in ('gemini-3.5-flash-lite', 'gemini-3.8-flash'):
        if yedek not in modeller:
            modeller.append(yedek)

    payload = {
        "system_instruction": {"parts": [{"text": sistem_talimati}]},
        "contents": [{"role": "user", "parts": [{"text": kullanici_mesaji}]}],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 2048,
        },
    }
    veri_bytes = json.dumps(payload).encode('utf-8')

    for model in modeller:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            req = urllib.request.Request(
                url,
                data=veri_bytes,
                headers={
                    'Content-Type': 'application/json',
                    'x-goog-api-key': api_key,
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                veri = json.loads(resp.read().decode('utf-8'))
                adaylar = veri.get('candidates') or []
                if adaylar:
                    parcalar = adaylar[0].get('content', {}).get('parts', [])
                    metin = ''.join(p.get('text', '') for p in parcalar).strip()
                    if metin:
                        return metin
        except urllib.error.HTTPError as e:
            govde = ''
            try:
                govde = e.read().decode('utf-8', errors='ignore')[:220]
            except Exception:
                pass
            logger.warning("Gemini API HTTP %s (%s): %s", e.code, model, govde)
            if e.code in (401, 403):
                # Yetki/anahtar hatası diğer modellerde de aynı olur, hemen yerel motora geç
                break
        except Exception as e:
            logger.warning("Gemini API bağlantı hatası (%s): %s", model, e)
            break

    return None


def _gemini_pdf_oku(sistem_talimati, kullanici_mesaji, pdf_bayt, timeout=18):
    """
    Gerçek e-Devlet PDF belgelerini (CIDFont / taranmış / barkodlu) doğrudan Gemini Multimodal API'ye
    inline_data (application/pdf) olarak gönderip okur. Harici PDF kütüphanesi gerektirmez.
    """
    api_key = getattr(settings, 'GEMINI_API_KEY', '').strip()
    if not api_key or not pdf_bayt or len(pdf_bayt) > 5 * 1024 * 1024:
        return None

    birincil = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')
    modeller = []
    for aday in ('gemini-3.5-flash-lite', 'gemini-3.8-flash', birincil):
        if aday and aday not in modeller:
            modeller.append(aday)

    b64_pdf = base64.b64encode(pdf_bayt).decode('ascii')
    payload = {
        "system_instruction": {"parts": [{"text": sistem_talimati}]},
        "contents": [{
            "role": "user",
            "parts": [
                {"inline_data": {"mime_type": "application/pdf", "data": b64_pdf}},
                {"text": kullanici_mesaji},
            ],
        }],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 1024,
        },
    }
    veri_bytes = json.dumps(payload).encode('utf-8')

    for model in modeller:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            req = urllib.request.Request(
                url,
                data=veri_bytes,
                headers={
                    'Content-Type': 'application/json',
                    'x-goog-api-key': api_key,
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                veri = json.loads(resp.read().decode('utf-8'))
                adaylar = veri.get('candidates') or []
                if adaylar:
                    parcalar = adaylar[0].get('content', {}).get('parts', [])
                    metin = ''.join(p.get('text', '') for p in parcalar).strip()
                    if metin:
                        return metin
        except urllib.error.HTTPError as e:
            govde = ''
            try:
                govde = e.read().decode('utf-8', errors='ignore')[:220]
            except Exception:
                pass
            logger.warning("Gemini PDF API HTTP %s (%s): %s", e.code, model, govde)
            if e.code in (401, 403):
                break
        except Exception as e:
            logger.warning("Gemini PDF API bağlantı hatası (%s): %s", model, e)
            break

    return None


def _yardim_yaniti_bul(norm):
    """Profil, fotoğraf, şifre, sicil, favori, mesaj, harita gibi site kullanım sorularını tanır."""
    if any(k in norm for k in ['profil', 'resim', 'fotoğraf', 'fotograf', 'avatar', 'telefon', 'bölüm', 'bolum', 'alışkanlık', 'aliskanlik', 'kriter']):
        return (
            "📸 **Profil Fotoğrafı & Bilgileri Güncelleme:**\n"
            "1. Üst menüden **Profilim** sayfasına tıklayın.\n"
            "2. **Profil Fotoğrafı** bölümünden fotoğrafınızı seçin (telefon, bölüm ve yaşam tercihlerinizi de buradan güncelleyebilirsiniz).\n"
            "3. **Bilgilerimi Kaydet ve Güncelle** butonuna basın.\n"
            "✨ Profil fotoğrafı eklediğinizde **Güven Skorunuz +10 puan** artar!"
        )
    if any(k in norm for k in ['sicil', 'belge', 'e-devlet', 'edevlet', 'öğrenci belgesi', 'ogrenci belgesi']):
        return (
            "🛡️ **Zorunlu Öğrenci & Adli Sicil Belgesi Doğrulama Süreci:**\n"
            "1. e-Devlet'ten barkodlu **Güncel Öğrenci Belgesi (PDF)** ve **Adli Sicil & Arşiv Kaydı (PDF)** belgelerinizi indirin.\n"
            "2. Her iki belge de **kayıt olurken en başta zorunlu olarak** yüklenir; belge yüklemeden üye olunamaz.\n"
            "3. Yapay zekâ belgelerinizi anında okur: *Aktif Öğrenci* ve *Adli Sicil Kaydı Yoktur* doğrulandığında hesabınız otomatik onaylanır; belirsiz belgeler yönetici incelemesine aktarılır.\n"
            "Belgeleriniz KVKK kapsamında korumalı alanda tutulur ve başka hiçbir kullanıcıyla paylaşılmaz."
        )
    if any(k in norm for k in ['şifre', 'sifre', 'parola', 'unuttum']):
        return (
            "🔐 **Şifre Sıfırlama:**\n"
            "Giriş Yap sayfasındaki **Şifremi Unuttum?** linkine tıklayıp `.edu.tr` adresinizi girin; sıfırlama bağlantısı e-postanıza hemen gönderilir."
        )
    if any(k in norm for k in ['ilan ver', 'ilan ekle', 'ilan nasıl', 'ilan nasil', 'ilan sil', 'ilan düzenle', 'ilan duzenle', 'ilanım', 'ilanim']):
        return (
            "🏠 **İlan Yayınlama & Yönetme:**\n"
            "• Yeni ilan için üst menüdeki sarı **İlan Ver** butonuna tıklayın (hem güncel öğrenci belgesi hem adli sicil belgesi onaylı hesaplar yayınlayabilir).\n"
            "• İlan formunda **KampüsAI İlan Yazarı** ile tek tıkla başlık/açıklama oluşturabilir, 6 adede kadar galeri fotoğrafı ve otomatik Samsun sokak/site harita konumu ekleyebilirsiniz.\n"
            "• Mevcut ilanlarınızı **Profilim → Yayınladığım İlanlar** bölümünden düzenleyebilir veya silebilirsiniz."
        )
    if any(k in norm for k in ['favori', 'kalp', 'beğen', 'begen', 'kaydet']):
        return (
            "❤️ **Favori İlanlar:**\n"
            "Beğendiğiniz ilanların sol üst köşesindeki **kalp ikonuna** tıklayarak favorilerinize ekleyebilir, üst menüdeki **Favoriler** sekmesinden hepsini tek yerde karşılaştırabilirsiniz."
        )
    if any(k in norm for k in ['mesaj', 'sohbet', 'dm', 'mail', 'bildirim']):
        return (
            "💬 **Mesajlaşma & E-Posta Bildirimleri:**\n"
            "İlan detayındaki **Özel Mesaj (DM) Gönder** butonuyla ilan sahibiyle canlı sohbet başlatabilirsiniz. Yeni mesaj veya ilana soru geldiğinde kayıtlı `.edu.tr` adresinize otomatik bildirim maili gider."
        )
    if any(k in norm for k in ['harita', 'konum']):
        return (
            "🗺️ **Harita Görünümü:**\n"
            "**Tüm İlanlar** sayfasında sağ üstteki **Harita Görünümü** butonuna tıklayarak Samsun'daki tüm ilanları tam konum pinleriyle, **Canik**, **Ballıca** ve **OMÜ** kampüslerine göre görebilirsiniz."
        )
    if any(k in norm for k in ['uyum', 'eşleşme', 'eslesme', 'güven skoru', 'guven skoru']):
        return (
            "🤝 **Uyum Yüzdesi & Güven Skoru:**\n"
            "• **Uyum Skoru (%):** Profilinizdeki sigara, uyku düzeni, evcil hayvan, temizlik, misafir ve bütçe tercihlerinin ilan sahibiyle eşleşme oranını hesaplar.\n"
            "• **Güven Skoru (%):** `.edu.tr` (+35), onaylı adli sicil (+35), onaylı güncel öğrenci belgesi (+10), profil fotoğrafı (+10) ve telefon (+10) toplamından oluşur."
        )
    if any(k in norm for k in ['kvkk', 'gizlilik', 'güvenli', 'guvenli', 'şikayet', 'sikayet', 'edu.tr', 'nasıl kayıt', 'nasil kayit', 'üye ol', 'uye ol']):
        return (
            "🔒 **KampüsEvim Zorunlu 3 Katmanlı Güvenlik Sistemi:**\n"
            "• **1. Sadece .edu.tr:** Yalnızca üniversite e-posta adresiyle kayıt olunabilir.\n"
            "• **2. Güncel e-Devlet Öğrenci Belgesi (PDF):** Kayıt anında zorunlu yüklenir; aktif öğrencilik yapay zekâ ile doğrulanır.\n"
            "• **3. Adli Sicil & Arşiv Kaydı Belgesi (PDF):** Kayıt anında zorunlu yüklenir; temiz sicil kaydı yapay zekâ ve moderasyon ekibiyle doğrulanır.\n"
            "• **Şikayet & Moderasyon:** İki belge de yüklenmeden kimse üye olamaz; her ilan ve sohbetteki **Bildir** butonuyla şüpheli durumları anında iletebilirsiniz."
        )
    return None


def _fiyat_parse(ham):
    """'10.000', '10000', '7,5 bin', '8k' gibi Türkçe fiyat ifadelerini tam sayıya çevirir."""
    if not ham:
        return None
    s = _normalize_tr(ham).replace('₺', '').replace('tl', '').strip()
    m_bin = re.match(r'^(\d+(?:[.,]\d+)?)\s*(?:bin|k)$', s)
    if m_bin:
        try:
            return int(float(m_bin.group(1).replace(',', '.')) * 1000)
        except ValueError:
            return None
    temiz = re.sub(r'[.,\s]', '', s)
    if temiz.isdigit():
        val = int(temiz)
        if 500 <= val <= 100000:
            return val
    return None


def _kriterleri_cikar(metin):
    """Kullanıcının doğal Türkçe cümlesinden dinamik ilan arama & filtreleme kriterlerini çıkarır."""
    norm = _normalize_tr(metin)
    kriter = {
        'ilce': None,
        'kampus': None,
        'min_fiyat': None,
        'max_fiyat': None,
        'oda_sayisi': None,
        'ilan_turu': None,
        'sigarasiz': False,
        'evcil_dostu': False,
        'erken_yatan': False,
        'gece_kusu': False,
        'titiz': False,
        'esyali': False,
        'faturalar_dahil': False,
        'ucuz_sirala': False,
        'pahali_sirala': False,
        'limit': 8,
        'ilan_arama_niyeti': False,
    }

    # İlçe
    if any(k in norm for k in ['atakum', 'türkiş', 'turkis', 'denizevleri', 'körfez', 'korfez', 'kurupelit', 'mimar sinan', 'ömürevleri', 'omurevleri']):
        kriter['ilce'] = 'Atakum'
    elif any(k in norm for k in ['canik', 'kuzey yıldızı', 'kuzey yildizi']):
        kriter['ilce'] = 'Canik'
    elif any(k in norm for k in ['ilkadım', 'ilkadim', 'çiftlik', 'ciftlik', '56lar', '56\'lar', 'meydan']):
        kriter['ilce'] = 'İlkadım'
    elif any(k in norm for k in ['ballıca', 'ballica', '19 mayıs', '19 mayis']):
        kriter['ilce'] = '19 Mayıs (Ballıca)'
    elif any(k in norm for k in ['tekkeköy', 'tekkekoy']):
        kriter['ilce'] = 'Tekkeköy'

    # Kampüs
    if 'canik kamp' in norm or ('canik' in norm and ('kampüs' in norm or 'kampus' in norm)):
        kriter['kampus'] = 'Samsun Üni. Canik Kampüsü'
    elif any(k in norm for k in ['ballıca', 'ballica', 'havacılık', 'havacilik']):
        kriter['kampus'] = 'Samsun Üni. Ballıca Kampüsü'
    elif any(k in norm for k in ['omü', 'omu', 'kurupelit']):
        kriter['kampus'] = 'OMÜ Kurupelit Kampüsü'
    elif any(k in norm for k in ['tramvay', 'sahil']):
        kriter['kampus'] = 'Tramvay Hattı / Merkez'

    # Fiyat aralığı: "5.000 ile 10.000 arası" veya "5000 - 9000 tl"
    aralik_m = re.search(
        r'(\d+(?:[.,]\d+)?\s*(?:bin|k)?|\d{1,2}[.,]?\d{3})\s*(?:tl|₺)?\s*(?:ile|-|–)\s*(\d+(?:[.,]\d+)?\s*(?:bin|k)?|\d{1,2}[.,]?\d{3})',
        norm,
    )
    if aralik_m:
        f1 = _fiyat_parse(aralik_m.group(1))
        f2 = _fiyat_parse(aralik_m.group(2))
        if f1 and f2:
            kriter['min_fiyat'], kriter['max_fiyat'] = min(f1, f2), max(f1, f2)
    else:
        # Tek fiyat + üstü / altı yönü ("10.000 tl altı", "7000 üstü", "8 bin altı", "10k altı")
        fiyat_token = None
        m_bin = re.search(r'(\d+(?:[.,]\d+)?)\s*(?:bin|k)\b', norm)
        if m_bin:
            fiyat_token = _fiyat_parse(m_bin.group(0))
        else:
            m_sayi = re.search(r'\b(\d{1,2}[.,]\d{3}|\d{4,5})\b', norm)
            if m_sayi:
                fiyat_token = _fiyat_parse(m_sayi.group(1))

        if fiyat_token:
            if any(w in norm for w in ['üstü', 'ustu', 'üzeri', 'uzeri', 'fazla', 'en az', 'minimum']):
                kriter['min_fiyat'] = fiyat_token
            else:
                kriter['max_fiyat'] = fiyat_token

    # İstenen adet ("en ucuz 5 ilan", "10 ilan göster")
    adet_m = re.search(r'\b([1-9]|1[0-2])\s*(?:tane\s*)?(?:ilan|ev|oda|daire)\b', norm)
    if adet_m:
        kriter['limit'] = max(1, min(12, int(adet_m.group(1))))

    # Oda sayısı
    for oda in ('1+0', '1+1', '2+1', '3+1', '4+1'):
        if oda in norm:
            kriter['oda_sayisi'] = oda
            break
    if 'stüdyo' in norm or 'studyo' in norm:
        kriter['oda_sayisi'] = '1+0'

    # İlan türü
    if 'oda arayan' in norm:
        kriter['ilan_turu'] = 'Oda Arayan'
    elif any(k in norm for k in ['ev arkadaşı', 'ev arkadasi', 'boş oda', 'bos oda']):
        kriter['ilan_turu'] = 'Ev Arkadaşı Arayan'

    # Yaşam alışkanlıkları & donanım
    if any(k in norm for k in ['sigarasız', 'sigarasiz', 'sigara içmeyen', 'sigara icmeyen', 'sigara istem']):
        kriter['sigarasiz'] = True
    if any(k in norm for k in ['kedi', 'köpek', 'kopek', 'evcil', 'hayvan']):
        kriter['evcil_dostu'] = True
    if any(k in norm for k in ['erken', 'sabahçı', 'sabahci', 'sessiz']):
        kriter['erken_yatan'] = True
    if any(k in norm for k in ['gece', 'geç yatan', 'gec yatan']):
        kriter['gece_kusu'] = True
    if any(k in norm for k in ['titiz', 'çok temiz', 'cok temiz']):
        kriter['titiz'] = True
    if any(k in norm for k in ['eşyalı', 'esyali']):
        kriter['esyali'] = True
    if any(k in norm for k in ['fatura dahil', 'faturalar dahil', 'fatıra dahil', 'fatıralar dahil', 'her şey dahil', 'her sey dahil']):
        kriter['faturalar_dahil'] = True
    if any(k in norm for k in ['ucuz', 'ekonomik', 'uygun fiyat', 'en uygun', 'bütçe dostu', 'butce dostu', 'artan']):
        kriter['ucuz_sirala'] = True
    if any(k in norm for k in ['pahalı', 'pahali', 'en yüksek', 'en yuksek', 'lüks', 'luks']):
        kriter['pahali_sirala'] = True

    # Gerçekten ilan arama/listeleme niyeti var mı?
    arama_tetikleyicileri = [
        'ev öner', 'ev oner', 'ilan öner', 'ilan oner', 'oda öner', 'oda oner',
        'ev bul', 'oda bul', 'ilan bul', 'ev arıyorum', 'ev ariyorum', 'oda arıyorum', 'oda ariyorum',
        'kiralık', 'kiralik', 'daire', 'kira', 'bütçe', 'butce', 'evler', 'ilanlar', 'ilanları', 'ilanlari',
        'listele', 'göster', 'goster', 'yakını', 'yakini', 'tüm ilan', 'tum ilan', 'bütün ilan', 'butun ilan',
    ]
    kriter['ilan_arama_niyeti'] = bool(
        kriter['ilce'] or kriter['kampus'] or kriter['max_fiyat'] or kriter['min_fiyat'] or kriter['oda_sayisi'] or
        kriter['ilan_turu'] or kriter['sigarasiz'] or kriter['evcil_dostu'] or
        kriter['esyali'] or kriter['faturalar_dahil'] or kriter['ucuz_sirala'] or kriter['pahali_sirala'] or
        any(t in norm for t in arama_tetikleyicileri)
    )
    return kriter


def _ilanlari_puanla(kriter, user=None):
    """
    Canlı veritabanındaki yayındaki ilanları kullanıcının doğal dil kriterlerine göre
    GERÇEK olarak filtreler (ör. '10.000 TL altı' -> yalnızca <= 10000 TL ilanlar) ve puanlar.
    Dönüş: (eslesen_liste, toplam_eslesen, gevsetildi_mi)
    """
    qs = (
        Ilan.objects.filter(is_active=True, yayin_durumu='Yayında')
        .select_related('kullanici', 'kullanici__profil')
        .order_by('fiyat', '-olusturulma_tarihi')
    )

    # Kesin filtreleri doğrudan SQL düzeyinde uygula
    filtreli = qs
    if kriter['max_fiyat']:
        filtreli = filtreli.filter(fiyat__lte=kriter['max_fiyat'])
    if kriter['min_fiyat']:
        filtreli = filtreli.filter(fiyat__gte=kriter['min_fiyat'])
    if kriter['ilce']:
        filtreli = filtreli.filter(ilce=kriter['ilce'])
    if kriter['oda_sayisi']:
        filtreli = filtreli.filter(oda_sayisi__icontains=kriter['oda_sayisi'])
    if kriter['ilan_turu']:
        filtreli = filtreli.filter(ilan_turu=kriter['ilan_turu'])
    if kriter['esyali']:
        filtreli = filtreli.filter(esya_durumu=True)
    if kriter['faturalar_dahil']:
        filtreli = filtreli.filter(faturalar_dahil=True)
    if kriter['sigarasiz']:
        filtreli = filtreli.filter(kullanici__profil__sigara_kullanimi='Hayır')
    if kriter['evcil_dostu']:
        filtreli = filtreli.filter(kullanici__profil__evcil_hayvan='Var / Severim')

    ilanlar = list(filtreli)
    gevsetildi = False
    if not ilanlar:
        # Kesin filtrede sonuç yoksa kullanıcının eli boş dönmemesi için en yakın alternatifleri öner
        gevsetildi = True
        ilanlar = list(qs[:12])
        if not ilanlar:
            return [], 0, False

    kullanici_profili = None
    if user and user.is_authenticated:
        try:
            kullanici_profili = user.profil
        except KullaniciProfili.DoesNotExist:
            kullanici_profili = None

    sonuclar = []
    for ilan in ilanlar:
        skor = 20
        nedenler = [f"📍 {ilan.ilce}"]
        try:
            profil = ilan.kullanici.profil
        except KullaniciProfili.DoesNotExist:
            profil = None

        if kriter['kampus']:
            if ilan.kampus_yakinligi == kriter['kampus']:
                skor += 40
                nedenler.append(f"🎓 {ilan.kampus_yakinligi}")
            elif kriter['kampus'].split()[0].lower() in (ilan.aciklama or '').lower():
                skor += 18

        if kriter['max_fiyat'] and int(ilan.fiyat) <= kriter['max_fiyat']:
            skor += 25
        if kriter['min_fiyat'] and int(ilan.fiyat) >= kriter['min_fiyat']:
            skor += 20
        if ilan.esya_durumu:
            nedenler.append("🛋️ Eşyalı")
        if ilan.faturalar_dahil:
            nedenler.append("💡 Faturalar dahil")

        if profil:
            if kriter['sigarasiz'] and profil.sigara_kullanimi == 'Hayır':
                skor += 20
                nedenler.append("🚭 Sigara içmiyor")
            if kriter['evcil_dostu'] and profil.evcil_hayvan == 'Var / Severim':
                skor += 20
                nedenler.append("🐾 Evcil hayvan dostu")
            if kriter['erken_yatan'] and profil.uyku_duzeni == 'Erken Yatarım':
                skor += 18
                nedenler.append("🌙 Erken uyku")
            if kriter['gece_kusu'] and profil.uyku_duzeni == 'Gece Kuşuyum':
                skor += 18
                nedenler.append("🌙 Gece kuşu")
            if kriter['titiz'] and profil.temizlik_aliskanligi == 'Çok Titizim':
                skor += 18
                nedenler.append("✨ Çok titiz")
            if kullanici_profili and ilan.kullanici != user:
                uyum = kullanici_profili.eslesme_puani_hesapla(profil, ilan=ilan)
                skor += int(uyum * 0.25)
                if uyum >= 70:
                    nedenler.append(f"🤝 %{uyum} uyum")

        sonuclar.append((skor, float(ilan.fiyat), ilan, nedenler))

    if kriter['pahali_sirala']:
        sonuclar.sort(key=lambda x: -x[1])
    elif kriter['ucuz_sirala'] or kriter['max_fiyat'] or kriter['min_fiyat']:
        sonuclar.sort(key=lambda x: (x[1], -x[0]))
    else:
        sonuclar.sort(key=lambda x: (-x[0], x[1]))

    toplam_eslesen = 0 if gevsetildi else len(sonuclar)
    limit = kriter.get('limit', 8)
    return sonuclar[:limit], toplam_eslesen, gevsetildi


def _canli_platform_ozeti():
    """Gemini'nin genel sorularda da gerçek canlı istatistiklerle yanıt vermesini sağlar."""
    aktif = Ilan.objects.filter(is_active=True, yayin_durumu='Yayında')
    toplam = aktif.count()
    ort = aktif.aggregate(o=Avg('fiyat'))['o']
    ilceler = []
    for ilce_ad, _ in Ilan.ILCE_SECENEKLERI:
        sub = aktif.filter(ilce=ilce_ad)
        c = sub.count()
        if c:
            o = sub.aggregate(avg=Avg('fiyat'))['avg'] or 0
            ilceler.append(f"{ilce_ad}: {c} ilan (ort. {int(o):,} TL)".replace(',', '.'))
    return (
        f"Canlı Platform Verisi: Toplam {toplam} aktif öğrenci ilanı"
        + (f", genel ortalama kira {int(ort):,} TL".replace(',', '.') if ort else "")
        + (". İlçe dağılımı: " + "; ".join(ilceler) if ilceler else ".")
    )


def _filtre_url_olustur(kriter):
    from urllib.parse import urlencode
    params = {}
    if kriter.get('ilce'):
        params['ilce'] = kriter['ilce']
    if kriter.get('kampus'):
        params['kampus'] = kriter['kampus']
    if kriter.get('max_fiyat'):
        params['max_fiyat'] = str(kriter['max_fiyat'])
    if kriter.get('ilan_turu'):
        params['ilan_turu'] = kriter['ilan_turu']
    if kriter.get('esyali'):
        params['esyali'] = '1'
    if kriter.get('sigarasiz'):
        params['sigara'] = 'Hayır'
    if kriter.get('evcil_dostu'):
        params['evcil_hayvan'] = 'Var / Severim'
    if kriter.get('ucuz_sirala') or kriter.get('max_fiyat'):
        params['siralama'] = 'fiyat_artan'
    base = reverse('ilanlar')
    return f"{base}?{urlencode(params)}" if params else base


def ai_sohbet_yanitla(mesaj, user=None):
    """KampüsAI asistanı: canlı veritabanı sorgulayan + Google Gemini destekli gerçek akıllı asistan."""
    metin = (mesaj or '').strip()
    norm = _normalize_tr(metin)

    varsayilan_oneriler = [
        "10.000 TL altı ilanlar",
        "Atakum'da 2+1 eşyalı evler",
        "Canik Kampüsü yakını ilanlar",
        "Faturalar dahil en uygun evler",
    ]

    if not metin:
        return {
            'yanit': "Merhaba! Ben KampüsAI 🤖 Bana istediğin gibi sorabilirsin — örneğin **'10.000 TL altı ilanlar'**, **'Atakum eşyalı 2+1'** veya **'Canik Kampüsü yakını evler'** yaz, canlı ilanları anında listeleyeyim!",
            'ilanlar': [],
            'toplam_eslesen': 0,
            'filtre_url': '',
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    # 1. Kısa selamlama
    if norm in ('merhaba', 'selam', 'slm', 'hey', 'naber', 'iyi günler', 'iyi gunler', 'selamlar'):
        ad = f" {user.first_name}" if (user and user.is_authenticated and user.first_name) else ""
        return {
            'yanit': f"Merhaba{ad}! 👋 Ben **KampüsAI**. Canlı ilanları bütçene ve semtine göre anında filtreleyip listeleyebilirim (*ör. '10.000 TL altı ilanlar'* veya *'Atakum'da eşyalı evler'*). Ne arıyorsun?",
            'ilanlar': [],
            'toplam_eslesen': 0,
            'filtre_url': '',
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    kriter = _kriterleri_cikar(metin)

    # 2. Genel soru / Site kullanımı / Ortalama kira / Sohbet (ilan listeleme DEĞİLSE)
    if not kriter['ilan_arama_niyeti']:
        yerel_yardim = _yardim_yaniti_bul(norm)
        zengin_sistem = (
            SITE_REHBERI + "\n" + _canli_platform_ozeti() + "\n"
            "Kalıp/hazır yanıt gibi konuşma; kullanıcının sorusuna doğal, canlı verilere dayalı ve net Türkçe cevap ver."
        )
        gemini_yanit = _gemini_cagir(zengin_sistem, metin)
        if gemini_yanit:
            return {
                'yanit': gemini_yanit,
                'ilanlar': [],
                'toplam_eslesen': 0,
                'filtre_url': '',
                'kaynak': 'gemini',
                'oneriler': varsayilan_oneriler,
            }
        if yerel_yardim:
            return {
                'yanit': yerel_yardim,
                'ilanlar': [],
                'toplam_eslesen': 0,
                'filtre_url': '',
                'kaynak': 'kampus_ai',
                'oneriler': varsayilan_oneriler,
            }
        return {
            'yanit': (
                "Sana canlı veritabanından anında yardımcı olabilirim 🤖:\n"
                "• **Fiyatla Listeleme:** *'10.000 TL altı ilanlar'*, *'5.000 ile 8.000 arası evler'*\n"
                "• **Semt & Kriter:** *'Atakum eşyalı 2+1'*, *'Canik Kampüsü yakını'*, *'Faturalar dahil'*\n"
                "• **Güvenlik & KVKK:** e-Devlet belge doğrulama, şifreleme ve hesap silme"
            ),
            'ilanlar': [],
            'toplam_eslesen': 0,
            'filtre_url': '',
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    # 3. Gerçek Canlı Veritabanı Filtreleme & Listeleme
    eslesenler, toplam_eslesen, gevsetildi = _ilanlari_puanla(kriter, user=user)
    filtre_url = _filtre_url_olustur(kriter)
    ilan_kartlari = []
    ozet_satirlar = []
    for skor, fiyat, ilan, nedenler in eslesenler:
        ilan_kartlari.append({
            'id': ilan.id,
            'baslik': ilan.baslik,
            'ilce': ilan.ilce,
            'kampus': ilan.kampus_yakinligi,
            'oda_sayisi': ilan.oda_sayisi,
            'fiyat': int(ilan.fiyat),
            'url': reverse('ilan_detay', args=[ilan.id]),
            'resim': ilan.ilan_resmi.url if ilan.ilan_resmi else '',
            'nedenler': nedenler[:3],
        })
        ozet_satirlar.append(
            f"- [{ilan.id}] {ilan.baslik} | {ilan.ilce} | {ilan.kampus_yakinligi} | {ilan.oda_sayisi} | {int(ilan.fiyat):,} TL | Eşyalı: {'Evet' if ilan.esya_durumu else 'Hayır'} | Faturalar dahil: {'Evet' if ilan.faturalar_dahil else 'Hayır'}".replace(',', '.')
        )

    gemini_yanit = None
    if ilan_kartlari:
        durum_notu = (
            f"Kullanıcının tam filtrelerine uyan {toplam_eslesen} canlı ilan bulundu (aşağıda en uygun {len(ilan_kartlari)} tanesi listeleniyor)."
            if not gevsetildi
            else "Kullanıcının tam filtrelerine uyan ilan bulunamadı; bunun yerine en yakın alternatif ilanlar gösteriliyor. Bunu kibarca belirt."
        )
        sistem = (
            SITE_REHBERI + "\n"
            + durum_notu + "\n"
            "Öğrencinin sorusuna DOĞAL, hazır şablon hissi vermeyen, en fazla 3-4 cümlelik akıcı bir Türkçe özet yaz. "
            "Gerçek ilan sayılarını ve fiyat aralığını doğru aktar, sahte ilan uydurma. İlan kartları zaten yanıtının hemen altında tıklanabilir olarak listelenecek."
        )
        prompt = f"Öğrencinin sorusu: {metin}\n\nVeritabanından gelen gerçek ilanlar:\n" + "\n".join(ozet_satirlar)
        gemini_yanit = _gemini_cagir(sistem, prompt)

    if gemini_yanit:
        yanit = gemini_yanit
        kaynak = 'gemini'
    elif ilan_kartlari:
        filtre_etiketleri = []
        if kriter['ilce']:
            filtre_etiketleri.append(f"**{kriter['ilce']}**")
        if kriter['kampus']:
            filtre_etiketleri.append(f"**{kriter['kampus']}**")
        if kriter['min_fiyat'] and kriter['max_fiyat']:
            filtre_etiketleri.append(f"**{kriter['min_fiyat']:,} – {kriter['max_fiyat']:,} ₺ arası**".replace(',', '.'))
        elif kriter['max_fiyat']:
            filtre_etiketleri.append(f"**{kriter['max_fiyat']:,} ₺ altı**".replace(',', '.'))
        elif kriter['min_fiyat']:
            filtre_etiketleri.append(f"**{kriter['min_fiyat']:,} ₺ üstü**".replace(',', '.'))
        if kriter['oda_sayisi']:
            filtre_etiketleri.append(f"**{kriter['oda_sayisi']}**")
        if kriter['esyali']:
            filtre_etiketleri.append("**eşyalı**")
        if kriter['sigarasiz']:
            filtre_etiketleri.append("**sigara içmeyen**")
        if kriter['evcil_dostu']:
            filtre_etiketleri.append("**evcil hayvan dostu**")
        if kriter['faturalar_dahil']:
            filtre_etiketleri.append("**faturalar dahil**")

        kriter_metin = ", ".join(filtre_etiketleri) if filtre_etiketleri else "güncel"
        if gevsetildi:
            yanit = (
                f"Aradığın {kriter_metin} kriterlerine birebir uyan ilan şu an bulunamadı; "
                f"ancak bütçene ve bölgenize en yakın **{len(ilan_kartlari)} alternatifi** aşağıda listeledim 👇"
            )
        else:
            min_f = min(i['fiyat'] for i in ilan_kartlari)
            max_f = max(i['fiyat'] for i in ilan_kartlari)
            yanit = (
                f"Aradığın {kriter_metin} kriterine uyan toplam **{toplam_eslesen} canlı ilan** buldum "
                f"(**{min_f:,} ₺ – {max_f:,} ₺** aralığında). ".replace(',', '.') +
                "En uygunlarını aşağıda tıklanabilir kartlar hâlinde listeledim 👇"
            )
        kaynak = 'kampus_ai'
    else:
        yanit = "Şu anda yayında aktif ilan bulunamadı, istersen ilk ilanı sen yayınlayabilirsin!"
        kaynak = 'kampus_ai'

    return {
        'yanit': yanit,
        'ilanlar': ilan_kartlari,
        'toplam_eslesen': toplam_eslesen,
        'filtre_url': filtre_url if toplam_eslesen > 0 else '',
        'kaynak': kaynak,
        'oneriler': ["10.000 TL altı ilanlar", "Atakum eşyalı 2+1", "Faturalar dahil ilanlar", "En ucuz 5 ilan"],
    }


def ai_ilan_metni_uret(veriler):
    """İlan verme formundaki bilgilerden profesyonel Türkçe başlık ve açıklama üretir."""
    ilan_turu = veriler.get('ilan_turu') or 'Ev Arkadaşı Arayan'
    ilce = veriler.get('ilce') or 'Atakum'
    kampus = veriler.get('kampus_yakinligi') or 'Samsun Üni. Canik Kampüsü'
    oda = veriler.get('oda_sayisi') or '2+1'
    fiyat = str(veriler.get('fiyat') or '').strip()
    esyali = bool(veriler.get('esya_durumu'))
    faturalar = bool(veriler.get('faturalar_dahil'))
    notlar = (veriler.get('notlar') or '').strip()

    prompt = (
        f"Samsun'daki üniversite öğrencileri için KampüsEvim sitesinde yayınlanacak gerçekçi, samimi ve güven verici "
        f"bir ilan başlığı ve açıklaması yaz.\n"
        f"Tür: {ilan_turu}\nİlçe: {ilce}\nYakın Kampüs: {kampus}\nOda: {oda}\n"
        f"Fiyat: {fiyat or 'Belirtilmedi'} TL\nEşyalı: {'Evet' if esyali else 'Hayır'}\n"
        f"Faturalar Dahil: {'Evet' if faturalar else 'Ortak paylaşım'}\nEk öğrenci notu: {notlar or 'Yok'}\n"
        f"Sadece şu JSON formatında yanıt ver: {{\"baslik\": \"...\", \"aciklama\": \"...\"}}"
    )
    gemini_cevap = _gemini_cagir("Sen emlak ve öğrenci konaklama metin yazarısın. Sadece geçerli JSON döndür.", prompt)
    if gemini_cevap:
        try:
            temiz = re.sub(r'^```json\s*|\s*```$', '', gemini_cevap.strip(), flags=re.IGNORECASE)
            parsed = json.loads(temiz)
            if parsed.get('baslik') and parsed.get('aciklama'):
                return {
                    'baslik': parsed['baslik'][:115],
                    'aciklama': parsed['aciklama'],
                    'kaynak': 'gemini',
                }
        except Exception:
            pass

    donanim = "Eşyalı" if esyali else "Geniş"
    if ilan_turu == 'Oda Arayan':
        baslik = f"{ilce} {kampus.split()[0]} Yakını Düzenli Öğrenciden {oda} Oda Arayışı"[:115]
        aciklama = (
            f"Merhaba! Samsun'da üniversite öğrencisiyim ve {ilce} bölgesinde, {kampus} ulaşımı kolay "
            f"bir konumda {oda} ({donanim.lower()}) ev/oda arıyorum.\n\n"
            f"• Aylık bütçem: {fiyat + ' TL' if fiyat else 'karşılıklı görüşülebilir'} "
            f"({'faturalar dahil seçenekler önceliğimdir' if faturalar else 'faturaları ortak paylaşabilirim'}).\n"
            f"• Ortak yaşam kurallarına saygılı, düzenli ve derslerine odaklı bir öğrenciyim.\n"
            f"• .edu.tr ve adli sicil doğrulamam mevcuttur."
        )
    else:
        fatura_etiket = "Faturalar Dahil " if faturalar else ""
        baslik = f"{ilce} {kampus.split()[0]} Yakını {fatura_etiket}{donanim} {oda} Daireye Ev Arkadaşı"[:115]
        aciklama = (
            f"{ilce} bölgesinde, {kampus} ulaşımına çok elverişli konumda bulunan {donanim.lower()} {oda} daireme "
            f"uyumlu, düzenli bir üniversite öğrencisi ev arkadaşı arıyorum.\n\n"
            f"• Aylık kira: {fiyat + ' TL' if fiyat else 'mesaj üzerinden konuşulabilir'} "
            f"({'elektrik, su, doğalgaz ve internet fiyata dahildir' if faturalar else 'faturalar eşit olarak paylaşılmaktadır'}).\n"
            f"• {'Ev tamamen eşyalıdır; çalışma masası, beyaz eşyalar ve internet hazırdır.' if esyali else 'Ev geniş ve aydınlıktır, ortak alanlar düzenli kullanılmaktadır.'}\n"
            f"• Market, toplu taşıma ve kampüs güzergahına yürüme mesafesindedir."
        )

    if notlar:
        aciklama += f"\n• Ek özellikler: {notlar}"
    aciklama += "\n\nDetaylar ve evi görmek için KampüsEvim üzerinden özel mesaj (DM) gönderebilirsiniz."

    return {'baslik': baslik, 'aciklama': aciklama, 'kaynak': 'kampus_ai'}


def ai_uyum_ozeti_uret(ilan, sahip_profili, kullanici=None, kullanici_profili=None):
    """İlan detay sayfası için hızlı, sıfır gecikmeli AI Fiyat/Bütçe, Güven ve Uyum Analizi üretir."""
    ev_ilanlari = Ilan.objects.filter(is_active=True, ilce=ilan.ilce, ilan_turu='Ev Arkadaşı Arayan')
    ortalama_dict = ev_ilanlari.aggregate(ort=Avg('fiyat'))
    if not ortalama_dict['ort']:
        ortalama_dict = Ilan.objects.filter(is_active=True, ilce=ilan.ilce).aggregate(ort=Avg('fiyat'))
    ilce_ort = float(ortalama_dict['ort'] or ilan.fiyat)
    fiyat = float(ilan.fiyat)
    fark_yuzde = round(((fiyat - ilce_ort) / ilce_ort) * 100) if ilce_ort else 0
    ort_metin = f"{int(ilce_ort):,} ₺".replace(',', '.')

    if ilan.ilan_turu == 'Oda Arayan':
        if fark_yuzde >= 5:
            fiyat_etiket = f"Güçlü Bütçe ({ilan.ilce} ev ort: {ort_metin})"
            fiyat_renk = "success"
        elif fark_yuzde <= -12:
            fiyat_etiket = f"Ekonomik Bütçe ({ilan.ilce} ev ort: {ort_metin})"
            fiyat_renk = "warning"
        else:
            fiyat_etiket = f"Gerçekçi Bütçe ({ilan.ilce} ev ort: {ort_metin})"
            fiyat_renk = "primary"
    else:
        if fark_yuzde <= -8:
            fiyat_etiket = f"Fırsat Fiyat ({ilan.ilce} ortalamasının %{abs(fark_yuzde)} altında)"
            fiyat_renk = "success"
        elif fark_yuzde >= 12:
            fiyat_etiket = f"Ortalamanın %{fark_yuzde} Üzerinde ({ilan.ilce} ort: {ort_metin})"
            fiyat_renk = "warning"
        else:
            fiyat_etiket = f"Piyasa Ortalamasında ({ilan.ilce} ort: {ort_metin})"
            fiyat_renk = "primary"

    guven = sahip_profili.guven_skoru
    if guven >= 80:
        guven_notu = f"Yüksek Güven (%{guven}): .edu.tr ve onaylı adli sicil doğrulaması tamamlanmış."
    elif guven >= 50:
        guven_notu = f"Orta-Yüksek Güven (%{guven}): Üniversite öğrencisi doğrulaması aktif."
    else:
        guven_notu = f"Temel Profil (%{guven}): Yüz yüze görüşme ve belge kontrolü önerilir."

    maddeler = []
    if kullanici and kullanici.is_authenticated and kullanici != ilan.kullanici and kullanici_profili:
        if kullanici_profili.sigara_kullanimi == sahip_profili.sigara_kullanimi:
            maddeler.append(f"✅ Sigara tercihiniz birebir örtüşüyor ({sahip_profili.sigara_kullanimi}).")
        elif 'Fark Etmez' not in (kullanici_profili.sigara_kullanimi, sahip_profili.sigara_kullanimi):
            maddeler.append(f"⚠️ Sigara tercihinde fark var (Siz: {kullanici_profili.sigara_kullanimi} / İlan sahibi: {sahip_profili.sigara_kullanimi}).")

        if kullanici_profili.uyku_duzeni == sahip_profili.uyku_duzeni:
            maddeler.append(f"✅ Uyku düzeniniz uyumlu ({sahip_profili.uyku_duzeni}).")
        elif 'Esnek' in (kullanici_profili.uyku_duzeni, sahip_profili.uyku_duzeni):
            maddeler.append("👍 Esnek uyku düzeni sayesinde rahat anlaşabilirsiniz.")
        else:
            maddeler.append(f"⚠️ Uyku saatleri farklı ({kullanici_profili.uyku_duzeni} vs {sahip_profili.uyku_duzeni}).")

        if kullanici_profili.evcil_hayvan == sahip_profili.evcil_hayvan:
            maddeler.append(f"✅ Evcil hayvan yaklaşımınız aynı ({sahip_profili.evcil_hayvan}).")

        if kullanici_profili.temizlik_aliskanligi == sahip_profili.temizlik_aliskanligi:
            maddeler.append(f"✅ Temizlik standardınız birebir aynı ({sahip_profili.temizlik_aliskanligi}).")
    else:
        if ilan.ilan_turu == 'Oda Arayan':
            maddeler.append(f"📍 {ilan.kampus_yakinligi} ulaşımı için {ilan.oda_sayisi} arayış ilanı.")
        else:
            maddeler.append(f"📍 {ilan.kampus_yakinligi} ulaşımına elverişli {ilan.oda_sayisi} daire.")
        if ilan.esya_durumu and ilan.faturalar_dahil:
            maddeler.append("💡 Eşyalı ve faturalar dahil olması ek masraf sürprizini ortadan kaldırır.")
        elif ilan.esya_durumu:
            maddeler.append("🛋️ Tam eşyalı olduğu için taşınma maliyetiniz minimumda kalır.")
        maddeler.append("🤝 Giriş yaptığınızda kendi yaşam alışkanlıklarınıza göre kişisel AI uyum analizi burada görünür.")

    return {
        'fiyat_etiket': fiyat_etiket,
        'fiyat_renk': fiyat_renk,
        'guven_notu': guven_notu,
        'maddeler': maddeler[:4],
    }


# ==============================================================================
# SAMSUN ODAKLI YAPAY ZEKÂ ADRES & TAM KONUM ÇÖZÜMLEYİCİ
# ==============================================================================
SAMSUN_SEMT_KOORDINATLARI = {
    # Atakum
    'mimarsinan': (41.3342, 36.2615, 'Mimarsinan, Atakum, Samsun'),
    'mimar sinan': (41.3342, 36.2615, 'Mimarsinan, Atakum, Samsun'),
    'yenimahalle': (41.3258, 36.2775, 'Yenimahalle, Atakum, Samsun'),
    'yeni mahalle': (41.3258, 36.2775, 'Yenimahalle, Atakum, Samsun'),
    'korfez': (41.3515, 36.2248, 'Körfez, Atakum, Samsun'),
    'kurupelit': (41.3585, 36.2085, 'Kurupelit, Atakum, Samsun'),
    'omu': (41.3672, 36.1885, 'OMÜ Kurupelit Kampüsü, Atakum, Samsun'),
    'atakent': (41.3418, 36.2455, 'Atakent, Atakum, Samsun'),
    'cobanli': (41.3472, 36.2355, 'Çobanlı, Atakum, Samsun'),
    'cumhuriyet': (41.3305, 36.2688, 'Cumhuriyet, Atakum, Samsun'),
    'denizevleri': (41.3185, 36.2905, 'Denizevleri, Atakum, Samsun'),
    'turkis': (41.3378, 36.2545, 'Türkiş, Atakum, Samsun'),
    'omurevleri': (41.3228, 36.2835, 'Ömürevleri, Atakum, Samsun'),
    'guzelyali': (41.3135, 36.2995, 'Güzelyalı, Atakum, Samsun'),
    'esenevler': (41.3242, 36.2725, 'Esenevler, Atakum, Samsun'),
    'balac': (41.3210, 36.2555, 'Balaç, Atakum, Samsun'),
    'mevlana': (41.3285, 36.2602, 'Mevlana, Atakum, Samsun'),
    'buyukoyumca': (41.3465, 36.2165, 'Büyükoyumca, Atakum, Samsun'),
    'incesu': (41.3745, 36.1985, 'İncesu, Atakum, Samsun'),
    'alanli': (41.3160, 36.2395, 'Alanlı, Atakum, Samsun'),
    'yesilyurt': (41.3195, 36.2868, 'Yeşilyurt AVM Çevresi, Atakum, Samsun'),
    # İlkadım
    '56lar': (41.2855, 36.3268, "56'lar (Bahçelievler), İlkadım, Samsun"),
    '56 lar': (41.2855, 36.3268, "56'lar (Bahçelievler), İlkadım, Samsun"),
    'bahcelievler': (41.2855, 36.3268, 'Bahçelievler, İlkadım, Samsun'),
    'ciftlik': (41.2888, 36.3328, 'Çiftlik Caddesi, İlkadım, Samsun'),
    'istasyon': (41.2842, 36.3365, 'İstasyon, İlkadım, Samsun'),
    'baruthane': (41.3075, 36.3112, 'Baruthane, İlkadım, Samsun'),
    'kale': (41.2908, 36.3342, 'Kale, İlkadım, Samsun'),
    'fevzi cakmak': (41.2815, 36.3208, 'Fevzi Çakmak, İlkadım, Samsun'),
    'derebahce': (41.2695, 36.3395, 'Derebahçe, İlkadım, Samsun'),
    'hurriyet': (41.2878, 36.3235, 'Hürriyet, İlkadım, Samsun'),
    'kilicdede': (41.2818, 36.3422, 'Kılıçdede, İlkadım, Samsun'),
    'adalet': (41.2832, 36.3185, 'Adalet, İlkadım, Samsun'),
    'zafer': (41.2868, 36.3302, 'Zafer, İlkadım, Samsun'),
    # Canik
    'kuzey yildizi': (41.2698, 36.3705, 'Kuzey Yıldızı, Canik, Samsun'),
    'karsiyaka': (41.2735, 36.3548, 'Karşıyaka, Canik, Samsun'),
    'belediyeevleri': (41.2682, 36.3742, 'Belediyeevleri, Canik, Samsun'),
    'soguksu': (41.2748, 36.3612, 'Soğuksu, Canik, Samsun'),
    'haskoy': (41.2635, 36.3618, 'Hasköy, Canik, Samsun'),
    'canik kampusu': (41.2738, 36.3645, 'Samsun Üni. Canik Kampüsü, Canik, Samsun'),
    'gaziosmanpasa': (41.2722, 36.3515, 'Gaziosmanpaşa, Canik, Samsun'),
    # 19 Mayıs / Ballıca & Tekkeköy
    'ballica': (41.4882, 36.0775, 'Ballıca Kampüsü, 19 Mayıs, Samsun'),
    'engiz': (41.4955, 36.0852, 'Engiz (19 Mayıs Merkez), Samsun'),
    'tekkekoy': (41.2140, 36.4580, 'Tekkeköy Merkez, Samsun'),
    'sabanoglu': (41.2248, 36.4295, 'Şabanoğlu, Tekkeköy, Samsun'),
}

SAMSUN_ILCE_MERKEZ = {
    'Atakum': (41.3315, 36.2650),
    'İlkadım': (41.2867, 36.3300),
    'Canik': (41.2735, 36.3655),
    '19 Mayıs (Ballıca)': (41.4882, 36.0775),
    'Tekkeköy': (41.2140, 36.4580),
    'Diğer': (41.2928, 36.3313),
}


def _samsun_sinirlari_icinde_mi(lat, lng):
    try:
        return 41.05 <= float(lat) <= 41.62 and 35.75 <= float(lng) <= 36.68
    except (TypeError, ValueError):
        return False


def _koordinat_ayikla(metin):
    """Google Haritalar linki veya düz 'enlem, boylam' metninden Samsun içi kesin koordinat ayıklar."""
    if not metin:
        return None
    desenler = [
        r'!3d(-?\d{2}\.\d{3,8})!4d(-?\d{2}\.\d{3,8})',
        r'@(-?\d{2}\.\d{3,8}),\s*(-?\d{2}\.\d{3,8})',
        r'[?&](?:q|query|ll)=(-?\d{2}\.\d{3,8}),\s*(-?\d{2}\.\d{3,8})',
        r'\b(41\.\d{3,8})\s*[,;\s]\s*(3[56]\.\d{3,8})\b',
    ]
    for desen in desenler:
        m = re.search(desen, metin)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if _samsun_sinirlari_icinde_mi(lat, lng):
                return round(lat, 6), round(lng, 6)
    return None


def _ilce_metinden_bul(sade_metin, secili_ilce):
    """Adres metninde açıkça farklı bir Samsun ilçesi geçiyorsa onu tercih eder."""
    ilce_anahtarlar = [
        ('atakum', 'Atakum'),
        ('ilkadim', 'İlkadım'),
        ('canik', 'Canik'),
        ('19 mayis', '19 Mayıs'),
        ('ondokuzmayis', '19 Mayıs'),
        ('ballica', '19 Mayıs'),
        ('tekkekoy', 'Tekkeköy'),
        ('bafra', 'Bafra'),
        ('carsamba', 'Çarşamba'),
    ]
    for anahtar, ad in ilce_anahtarlar:
        if re.search(r'\b' + re.escape(anahtar) + r'\b', sade_metin):
            return ad
    if not secili_ilce or secili_ilce == 'Diğer':
        return ''
    return '19 Mayıs' if '19 Mayıs' in secili_ilce else secili_ilce


SAMSUN_YEREL_TAKMADLAR = {
    '56lar': 'Bahçelievler Mahallesi, İlkadım',
    "56'lar": 'Bahçelievler Mahallesi, İlkadım',
    '56 lar': 'Bahçelievler Mahallesi, İlkadım',
    'ciftlik': 'İstiklal Caddesi, İlkadım',
    'çiftlik': 'İstiklal Caddesi, İlkadım',
    'turkis': 'Mimarsinan Mahallesi, Atakum',
    'türkiş': 'Mimarsinan Mahallesi, Atakum',
    'piazza': 'Çarşamba Caddesi Piazza AVM, Canik',
    'citymall': 'Atatürk Bulvarı CityMall AVM, Atakum',
    'yesilyurt avm': 'Atatürk Bulvarı Yeşilyurt AVM, Atakum',
    'yeşilyurt avm': 'Atatürk Bulvarı Yeşilyurt AVM, Atakum',
    'canik kampusu': 'Gürgenyatak Samsun Üniversitesi Canik Kampüsü, Canik',
    'canik kampüsü': 'Gürgenyatak Samsun Üniversitesi Canik Kampüsü, Canik',
    'ballica kampusu': 'Ballıca Samsun Üniversitesi Kampüsü, 19 Mayıs',
    'ballıca kampüsü': 'Ballıca Samsun Üniversitesi Kampüsü, 19 Mayıs',
}


def _turkce_adres_ayristir(ham_adres, hedef_ilce):
    """
    Türkçe adresi bileşenlerine (mahalle, sokak/cadde/bulvar, kapı no, site/apartman) ayırır
    ve harita servislerinin (ArcGIS Address, Nominatim structured, Photon) okul/cami yerine
    doğrudan gerçek sokak/site/bina bulmasını sağlayan tertemiz sorgular üretir.
    """
    yapisal = {'mahalle': '', 'sokak': '', 'sokak_no': '', 'kapi_no': '', 'site': '', 'ilce': hedef_ilce}
    if not ham_adres:
        return ([f"{hedef_ilce}, Samsun, Türkiye"] if hedef_ilce else ["Samsun, Türkiye"]), yapisal

    temiz = re.sub(r'\s+', ' ', ham_adres).strip()
    # "293.sokak", "3125.sk", "mh.155" gibi bitişik mobil yazımlara boşluk ekle
    temiz = re.sub(r'\.(?=[A-Za-zÇĞİÖŞÜçğıöşü0-9])', '. ', temiz)

    # Türkçe adres kısaltmalarını resmi biçime aç
    degisimler = [
        (r'\b(mah|mh)\b\.?', ' Mahallesi '),
        (r'\b(sok|sk)\b\.?', ' Sokak '),
        (r'\b(cad|cd)\b\.?', ' Caddesi '),
        (r'\b(blv|bulv)\b\.?', ' Bulvarı '),
        (r'\b(apt)\b\.?', ' Apartmanı '),
        (r'\b(sit)\b\.?', ' Sitesi '),
    ]
    acik = temiz
    for desen, yeni in degisimler:
        acik = re.sub(desen, yeni, acik, flags=re.IGNORECASE)
    acik = re.sub(r'\s+', ' ', acik).strip()

    # Kat / daire / blok / iç kapı / posta kodu gürültüsünü temizle
    temiz_ana = re.sub(
        r'\b(?:[a-zA-Z0-9]\s+blok|blok\s*[:.]?\s*[a-zA-Z0-9]+|kat\s*[:.]?\s*-?\d+|k\s*[:.]\s*\d+|daire\s*[:.]?\s*\d+|d\s*[:.]\s*\d+|ic\s*kapi\s*[:.]?\s*\w+|iç\s*kapı\s*[:.]?\s*\w+|55\d{3})\b',
        ' ',
        acik,
        flags=re.IGNORECASE,
    )
    temiz_ana = re.sub(r'\s+', ' ', temiz_ana).strip(' ,.-')

    def _temizle(s):
        s = re.sub(r'\s*[,/]+\s*', ', ', s)
        s = re.sub(r',\s*,+', ', ', s)
        s = re.sub(r'\s+', ' ', s).strip(' ,.-')
        return s

    # 1) Mahalle yakala (Örn: "Kalkancı Mahallesi" -> "Kalkancı")
    m_mah = re.search(r'([A-Za-zÇĞİÖŞÜçğıöşü0-9]+(?:\s+[A-Za-zÇĞİÖŞÜçğıöşü0-9]+)?)\s+Mahallesi\b', temiz_ana, flags=re.IGNORECASE)
    if m_mah:
        yapisal['mahalle'] = _temizle(m_mah.group(1))

    # 2) Sokak / Cadde / Bulvar + kapı no yakala (Örn: "293. Sokak", "Atatürk Bulvarı No:120")
    m_num_sok = re.search(
        r'\b(\d{1,5})\s*\.?\s*(Sokak|Caddesi|Bulvarı)(?:\s+(?:No\s*[:.]?\s*)?(\d+[a-zA-Z]?)(?:/\w+)?)?',
        temiz_ana,
        flags=re.IGNORECASE,
    )
    if m_num_sok:
        yapisal['sokak_no'] = m_num_sok.group(1)
        yapisal['sokak'] = f"{m_num_sok.group(1)}. {m_num_sok.group(2).capitalize()}"
        if m_num_sok.group(3):
            yapisal['kapi_no'] = m_num_sok.group(3)
    else:
        # İsimli sokak/cadde/bulvar (Mahallesi kelimesinden sonrasını al)
        sok_arama_alani = re.sub(r'^.*?\bMahallesi\b[,\s]*', '', temiz_ana, flags=re.IGNORECASE)
        m_ad_sok = re.search(
            r'([A-Za-zÇĞİÖŞÜçğıöşü]+(?:\s+[A-Za-zÇĞİÖŞÜçğıöşü]+){0,2}\s+(?:Sokak|Caddesi|Bulvarı))(?:\s+(?:No\s*[:.]?\s*)?(\d+[a-zA-Z]?)(?:/\w+)?)?',
            sok_arama_alani,
            flags=re.IGNORECASE,
        )
        if m_ad_sok:
            yapisal['sokak'] = _temizle(m_ad_sok.group(1))
            if m_ad_sok.group(2):
                yapisal['kapi_no'] = m_ad_sok.group(2)

    # 3) Site / Apartman / Rezidans adını EKSİKSİZ yakala (Örn: "Esen Vadi Sitesi")
    site_alani = temiz_ana
    if m_mah:
        site_alani = site_alani.replace(m_mah.group(0), ' ')
    if yapisal['sokak']:
        site_alani = re.sub(r'\b\d{1,5}\s*\.?\s*(?:Sokak|Caddesi|Bulvarı)\b', ' ', site_alani, flags=re.IGNORECASE)
    m_site = re.search(
        r'([A-Za-zÇĞİÖŞÜçğıöşü0-9]+(?:\s+[A-Za-zÇĞİÖŞÜçğıöşü0-9]+){0,2}\s+(?:Sitesi|Apartmanı|Residence|Rezidans|Konutları|Evleri|Park))',
        site_alani,
        flags=re.IGNORECASE,
    )
    if m_site:
        yapisal['site'] = _temizle(m_site.group(1))

    # Samsun yerel öğrenci kısaltmalarını kontrol et
    acik_low = acik.lower()
    yerel_ek = None
    for takma, resmi in SAMSUN_YEREL_TAKMADLAR.items():
        if re.search(r'(?:^|\W)' + re.escape(takma) + r'(?:$|\W)', acik_low):
            yerel_ek = f"{resmi}, Samsun, Türkiye"
            break

    son_ek = f"{hedef_ilce}, Samsun, Türkiye" if hedef_ilce else "Samsun, Türkiye"
    mah_ek = f"{yapisal['mahalle']}, {son_ek}" if yapisal['mahalle'] else son_ek

    adaylar = []
    def _ekle(s):
        s = _temizle(s)
        if s and s not in adaylar:
            adaylar.append(s)

    # Öncelik 1: Tam sokak + kapı no + mahalle + ilçe (en yüksek kesinlik!)
    if yapisal['sokak']:
        if yapisal['kapi_no']:
            _ekle(f"{yapisal['sokak']} No:{yapisal['kapi_no']}, {mah_ek}")
            _ekle(f"{yapisal['sokak']} {yapisal['kapi_no']}, {mah_ek}")
        _ekle(f"{yapisal['sokak']}, {mah_ek}")
        if yapisal['sokak_no']:
            _ekle(f"{yapisal['sokak_no']} Sokak, {mah_ek}")

    # Öncelik 2: Site / Apartman adı tam olarak (kesilmemiş: "Esen Vadi Sitesi, Kalkancı, İlkadım, Samsun, Türkiye")
    if yapisal['site']:
        _ekle(f"{yapisal['site']}, {mah_ek}")
        if yapisal['mahalle']:
            _ekle(f"{yapisal['site']}, {son_ek}")

    # Öncelik 3: Sokak/site yakalanamadıysa sadeleştirilmiş metin
    if not yapisal['sokak'] and not yapisal['site']:
        ham_sade = _temizle(re.sub(r'\bno\s*[:.]?\s*(\d+[a-zA-Z]?)(?:/\w+)?', r'\1', temiz_ana, flags=re.IGNORECASE))
        if ham_sade:
            low = ham_sade.lower()
            if 'samsun' in low:
                _ekle(ham_sade)
            elif hedef_ilce and hedef_ilce.lower() in low:
                _ekle(f"{ham_sade}, Samsun, Türkiye")
            else:
                _ekle(f"{ham_sade}, {son_ek}")

    if yerel_ek:
        if yapisal['sokak'] or yapisal['site']:
            _ekle(yerel_ek)
        else:
            adaylar.insert(0, yerel_ek)

    # Son kademe: Mahalle + İlçe
    if yapisal['mahalle']:
        _ekle(f"{yapisal['mahalle']} Mahallesi, {son_ek}")

    return adaylar[:6], yapisal


def _turkce_adres_sorgulari_uret(ham_adres, hedef_ilce):
    sorgular, _ = _turkce_adres_ayristir(ham_adres, hedef_ilce)
    return sorgular


def ai_konum_bul(ilce, adres_metni, baslik=''):
    """
    Kullanıcının yazdığı adres/mahalle/sokak bilgisini Gemini AI + Türkçe adres ayrıştırıcı ile
    harita servislerinin nokta atışı bulabileceği temiz Samsun sorgularına dönüştürür.
    Koordinat ASLA yapay zekâ tarafından uydurulmaz; gerçek sokak/bina koordinatı tarayıcıda
    OpenStreetMap Nominatim + Photon + ArcGIS servislerinden Samsun sınırlarına kilitli çekilir.
    """
    ilce = (ilce or 'Atakum').strip()
    ham_adres = (adres_metni or '').strip()

    # 1) Kullanıcı adres kutusuna doğrudan Google Haritalar linki veya koordinat yapıştırdıysa anında çöz
    kesin = _koordinat_ayikla(ham_adres)
    if kesin:
        return {
            'ok': True,
            'kesin_koordinat': True,
            'lat': kesin[0],
            'lng': kesin[1],
            'adres': 'Google Haritalar / Doğrudan Koordinat',
            'zoom': 18,
            'kaynak': 'koordinat',
            'sorgular': [],
            'hedef_ilce': ilce,
        }

    sade_adres = _normalize_tr(ham_adres).translate(str.maketrans('ışğüöç', 'isguoc'))
    sade_tum = _normalize_tr(f"{ham_adres} {baslik}".strip()).translate(str.maketrans('ışğüöç', 'isguoc'))
    hedef_ilce = _ilce_metinden_bul(sade_adres, ilce)

    # 2) Deterministik yapısal Türkçe Samsun ayrıştırıcı (sokak, site, mahalle ayrı ayrı!)
    sorgular, yapisal = _turkce_adres_ayristir(ham_adres, hedef_ilce)

    # 3) Gemini AI YALNIZCA metin normalleştirme için kullanılır (ASLA koordinat uydurmaz!)
    if ham_adres and len(ham_adres) >= 4 and getattr(settings, 'GEMINI_API_KEY', '').strip():
        ai_yanit = _gemini_cagir(
            "Sen Samsun (Türkiye) Türkçe adres düzenleme uzmanısın. "
            "Kullanıcının Samsun ev/site adresinden haritada gerçek sokak veya siteyi bulacak temiz sorgular üret. "
            "Kat, daire, blok bilgisini çıkar; sokak/cadde ile site adını ayrı temiz sorgular yap. "
            "ASLA okul, cami, muhtarlık ekleme ve ASLA koordinat yazma. Sadece JSON döndür: "
            '{"sorgular":["293. Sokak, Kalkancı, İlkadım, Samsun, Türkiye","Esen Vadi Sitesi, Kalkancı, İlkadım, Samsun, Türkiye"],"ilce":"İlkadım","sokak":"293. Sokak","mahalle":"Kalkancı","site":"Esen Vadi Sitesi"}',
            f"Seçili İlçe: {ilce}\nAdres: {ham_adres}",
            timeout=4,
        )
        if ai_yanit:
            m = re.search(r'\{.*\}', ai_yanit, flags=re.S)
            if m:
                try:
                    j = json.loads(m.group(0))
                    ai_sorgular = j.get('sorgular') or []
                    if isinstance(ai_sorgular, list):
                        temiz_ai = []
                        for s in ai_sorgular:
                            if isinstance(s, str) and len(s.strip()) >= 4:
                                st = s.strip()
                                if 'samsun' not in st.lower():
                                    st = f"{st}, {hedef_ilce or 'Atakum'}, Samsun, Türkiye"
                                if st not in temiz_ai:
                                    temiz_ai.append(st)
                        if temiz_ai:
                            for eski in sorgular:
                                if eski not in temiz_ai:
                                    temiz_ai.append(eski)
                            sorgular = temiz_ai[:6]
                    ai_ilce = (j.get('ilce') or '').strip()
                    if ai_ilce in ('Atakum', 'İlkadım', 'Canik', '19 Mayıs', 'Tekkeköy', 'Bafra', 'Çarşamba'):
                        hedef_ilce = ai_ilce
                        yapisal['ilce'] = ai_ilce
                    if not yapisal['sokak'] and j.get('sokak'):
                        yapisal['sokak'] = str(j['sokak']).strip()[:60]
                    if not yapisal['mahalle'] and j.get('mahalle'):
                        yapisal['mahalle'] = str(j['mahalle']).strip()[:60]
                    if not yapisal['site'] and j.get('site'):
                        yapisal['site'] = str(j['site']).strip()[:60]
                except Exception:
                    pass

    # 4) Doğrulanmış Samsun semt / ilçe yedeği (kelime sınırı kontrolüyle — yanlış alt-kelime eşleşmesi yok)
    yedek_lat, yedek_lng = SAMSUN_ILCE_MERKEZ.get(ilce, (41.3315, 36.2650))
    yedek_adres = f"{ham_adres + ', ' if ham_adres else ''}{hedef_ilce or ilce}, Samsun"
    yedek_zoom = 14
    yedek_kaynak = 'ilce_merkez'

    # Önce kullanıcının adres metninde, yoksa başlıkta semt ara (uzun anahtarlar öncelikli)
    sirali_semtler = sorted(SAMSUN_SEMT_KOORDINATLARI.items(), key=lambda x: len(x[0]), reverse=True)
    for metin_kaynagi in (sade_adres, sade_tum):
        bulundu = False
        for anahtar, (slat, slng, setiket) in sirali_semtler:
            if re.search(r'(?:^|\W)' + re.escape(anahtar) + r'(?:$|\W)', metin_kaynagi):
                yedek_lat, yedek_lng = round(slat, 6), round(slng, 6)
                yedek_adres = setiket
                yedek_zoom = 16
                yedek_kaynak = 'samsun_semt'
                bulundu = True
                break
        if bulundu:
            break

    return {
        'ok': True,
        'kesin_koordinat': False,
        'sorgular': sorgular,
        'yapisal': yapisal,
        'hedef_ilce': hedef_ilce,
        'lat': yedek_lat,
        'lng': yedek_lng,
        'adres': yedek_adres,
        'zoom': yedek_zoom,
        'kaynak': yedek_kaynak,
    }
