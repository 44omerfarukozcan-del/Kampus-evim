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
    "Sen KampüsEvim platformunun (Samsun Üniversitesi ve OMÜ öğrencileri için .edu.tr ve adli sicil doğrulamalı "
    "güvenli ev arkadaşı bulma platformu) yapay zeka asistanı KampüsAI'sın.\n"
    "Platform sayfaları ve özellikleri:\n"
    "- Profilim (/profil/): Profil fotoğrafı ekleme (+10 güven puanı), telefon (+10), bölüm ve yaşam alışkanlıkları (sigara, uyku, evcil hayvan, temizlik) güncelleme.\n"
    "- Adli Sicil Belgesi (/belge-yukle/): e-Devlet PDF belgesi yükleme; yönetici onaylayınca +40 güven puanı, e-posta bildirimi ve ilan yayınlama yetkisi açılır.\n"
    "- İlan Ver (/ilan-ekle/): Kapak + 6 galeri fotoğrafı, haritada konum seçme ve KampüsAI ile otomatik ilan metni yazma.\n"
    "- Tüm İlanlar (/ilanlar/): İlçe (Atakum, İlkadım, Canik, 19 Mayıs/Ballıca, Tekkeköy), kampüs, bütçe, yaşam tarzı filtreleri ve interaktif harita görünümü.\n"
    "- Favoriler (/favorilerim/): İlan kartlarındaki kalp butonuyla kaydetme.\n"
    "- Mesajlar (/mesajlar/) ve Soru-Cevap: Canlı sohbet; yeni mesaj, yeni soru ve cevap geldiğinde Sahibinden tarzı e-posta bildirimi.\n"
    "- Güvenlik & KVKK (/gizlilik-politikasi/): Sadece .edu.tr kayıt, ilan/kullanıcı şikayet bildirimi ve moderasyon.\n"
    "Her zaman kısa, samimi, net ve Türkçe yanıt ver."
)


def _normalize_tr(metin):
    """Türkçe karakterleri küçük harfe güvenli biçimde çevirir."""
    if not metin:
        return ''
    tablo = str.maketrans('İIŞĞÜÖÇ', 'iışğüöç')
    return metin.translate(tablo).lower().strip()


def _gemini_cagir(sistem_talimati, kullanici_mesaji, timeout=8):
    """GEMINI_API_KEY tanımlıysa Google Gemini REST API'yi çağırır; başarısızsa None döner."""
    api_key = getattr(settings, 'GEMINI_API_KEY', '').strip()
    if not api_key:
        return None

    birincil = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')
    modeller = [birincil]
    for yedek in ('gemini-3.5-flash-lite', 'gemini-3.8-flash', 'gemini-2.5-flash'):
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

    birincil = getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash')
    modeller = []
    for aday in ('gemini-2.5-flash', 'gemini-2.0-flash', birincil):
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
    if any(k in norm for k in ['sicil', 'belge', 'e-devlet', 'edevlet']):
        return (
            "🛡️ **Adli Sicil Doğrulama Süreci:**\n"
            "1. e-Devlet'ten barkodlu **Adli Sicil Kaydı (PDF)** belgenizi indirin.\n"
            "2. **Profilim → Adli Sicil Belgesi Yükle** sayfasından PDF'i yükleyin.\n"
            "3. Yönetici onayladığında size otomatik **e-posta bildirimi** gelir, güven skorunuz **+40 puan** yükselir ve ilan verme yetkiniz açılır.\n"
            "Belgeniz KVKK kapsamında başka hiçbir kullanıcıyla paylaşılmaz."
        )
    if any(k in norm for k in ['şifre', 'sifre', 'parola', 'unuttum']):
        return (
            "🔐 **Şifre Sıfırlama:**\n"
            "Giriş Yap sayfasındaki **Şifremi Unuttum?** linkine tıklayıp `.edu.tr` adresinizi girin; sıfırlama bağlantısı e-postanıza hemen gönderilir."
        )
    if any(k in norm for k in ['ilan ver', 'ilan ekle', 'ilan nasıl', 'ilan nasil', 'ilan sil', 'ilan düzenle', 'ilan duzenle', 'ilanım', 'ilanim']):
        return (
            "🏠 **İlan Yayınlama & Yönetme:**\n"
            "• Yeni ilan için üst menüdeki sarı **İlan Ver** butonuna tıklayın (adli sicil onaylı hesaplar yayınlayabilir).\n"
            "• İlan formunda **KampüsAI İlan Yazarı** ile tek tıkla başlık/açıklama oluşturabilir, 6 adede kadar galeri fotoğrafı ve harita konumu ekleyebilirsiniz.\n"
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
            "**Tüm İlanlar** sayfasında sağ üstteki **Harita Görünümü** butonuna tıklayarak Samsun'daki tüm ilanları fiyat pinleriyle, **Canik**, **Ballıca** ve **OMÜ** kampüslerine göre görebilirsiniz."
        )
    if any(k in norm for k in ['uyum', 'eşleşme', 'eslesme', 'güven skoru', 'guven skoru']):
        return (
            "🤝 **Uyum Yüzdesi & Güven Skoru:**\n"
            "• **Uyum Skoru (%):** Profilinizdeki sigara, uyku düzeni, evcil hayvan ve temizlik alışkanlıklarının ilan sahibiyle eşleşme oranını hesaplar.\n"
            "• **Güven Skoru (%):** `.edu.tr` (+40), onaylı adli sicil (+40), profil fotoğrafı (+10) ve telefon (+10) toplamından oluşur."
        )
    if any(k in norm for k in ['kvkk', 'gizlilik', 'güvenli', 'guvenli', 'şikayet', 'sikayet', 'edu.tr', 'nasıl kayıt', 'nasil kayit']):
        return (
            "🔒 **KampüsEvim 3 Katmanlı Güvenlik Sistemi:**\n"
            "• **Sadece .edu.tr:** Yalnızca üniversite öğrencileri kayıt olabilir.\n"
            "• **Adli Sicil Onayı:** İlan verebilmek için yönetici onaylı e-Devlet sicil belgesi zorunludur.\n"
            "• **Şikayet & Moderasyon:** Her ilan ve sohbetteki **Bildir** butonuyla şüpheli durumları tek tıkla ekibimize iletebilirsiniz."
        )
    return None


def _kriterleri_cikar(metin):
    """Kullanıcının doğal Türkçe cümlesinden ilan arama kriterlerini çıkarır."""
    norm = _normalize_tr(metin)
    kriter = {
        'ilce': None,
        'kampus': None,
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

    # Bütçe / Fiyat
    bin_eslesme = re.search(r'(\d+(?:[.,]\d+)?)\s*bin', norm)
    if bin_eslesme:
        try:
            kriter['max_fiyat'] = int(float(bin_eslesme.group(1).replace(',', '.')) * 1000)
        except ValueError:
            pass
    else:
        sayi_eslesme = re.search(r'\b(\d{1,2}[.,]?\d{3})\b', norm)
        if sayi_eslesme:
            temiz = sayi_eslesme.group(1).replace('.', '').replace(',', '')
            if temiz.isdigit() and 1500 <= int(temiz) <= 40000:
                kriter['max_fiyat'] = int(temiz)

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
    if any(k in norm for k in ['ucuz', 'ekonomik', 'uygun fiyat', 'en uygun', 'bütçe dostu', 'butce dostu']):
        kriter['ucuz_sirala'] = True

    # Gerçekten ilan arama niyeti var mı?
    arama_tetikleyicileri = [
        'ev öner', 'ev oner', 'ilan öner', 'ilan oner', 'oda öner', 'oda oner',
        'ev bul', 'oda bul', 'ilan bul', 'ev arıyorum', 'ev ariyorum', 'oda arıyorum', 'oda ariyorum',
        'kiralık', 'kiralik', 'daire', 'kira', 'bütçe', 'butce', 'evler', 'ilanlar', 'yakını', 'yakini',
    ]
    kriter['ilan_arama_niyeti'] = bool(
        kriter['ilce'] or kriter['kampus'] or kriter['max_fiyat'] or kriter['oda_sayisi'] or
        kriter['ilan_turu'] or kriter['sigarasiz'] or kriter['evcil_dostu'] or
        kriter['esyali'] or kriter['faturalar_dahil'] or kriter['ucuz_sirala'] or
        any(t in norm for t in arama_tetikleyicileri)
    )
    return kriter


def _ilanlari_puanla(kriter, user=None):
    """Canlı veritabanındaki aktif ilanları kullanıcının sorusuna ve profiline göre puanlar."""
    ilanlar = list(
        Ilan.objects.filter(is_active=True)
        .select_related('kullanici', 'kullanici__profil')
        .order_by('-olusturulma_tarihi')
    )
    if not ilanlar:
        return []

    kullanici_profili = None
    if user and user.is_authenticated:
        try:
            kullanici_profili = user.profil
        except KullaniciProfili.DoesNotExist:
            kullanici_profili = None

    sonuclar = []
    for ilan in ilanlar:
        skor = 10
        nedenler = []
        try:
            profil = ilan.kullanici.profil
        except KullaniciProfili.DoesNotExist:
            profil = None

        if kriter['ilce']:
            if ilan.ilce == kriter['ilce']:
                skor += 35
                nedenler.append(f"📍 {ilan.ilce}")
            else:
                skor -= 15

        if kriter['kampus']:
            if ilan.kampus_yakinligi == kriter['kampus']:
                skor += 35
                nedenler.append(f"🎓 {ilan.kampus_yakinligi}")
            elif kriter['kampus'].split()[0].lower() in ilan.aciklama.lower():
                skor += 15

        if kriter['max_fiyat']:
            if int(ilan.fiyat) <= kriter['max_fiyat']:
                skor += 30
                nedenler.append(f"💰 Bütçenize uygun ({int(ilan.fiyat):,} ₺)".replace(',', '.'))
            else:
                skor -= 25

        if kriter['oda_sayisi']:
            if kriter['oda_sayisi'] in ilan.oda_sayisi:
                skor += 20
                nedenler.append(f"🏠 {ilan.oda_sayisi}")
            else:
                skor -= 10

        if kriter['ilan_turu']:
            if ilan.ilan_turu == kriter['ilan_turu']:
                skor += 15

        if kriter['esyali'] and ilan.esya_durumu:
            skor += 12
            nedenler.append("🛋️ Eşyalı")

        if kriter['faturalar_dahil']:
            if ilan.faturalar_dahil:
                skor += 28
                nedenler.append("💡 Faturalar dahil")
            else:
                skor -= 12

        if profil:
            if kriter['sigarasiz']:
                if profil.sigara_kullanimi == 'Hayır':
                    skor += 25
                    nedenler.append("🚭 Sigara içmiyor")
                else:
                    skor -= 15
            if kriter['evcil_dostu']:
                if profil.evcil_hayvan == 'Var / Severim':
                    skor += 28
                    nedenler.append("🐾 Evcil hayvan dostu")
                elif profil.evcil_hayvan == 'İstemiyorum':
                    skor -= 20
            if kriter['erken_yatan'] and profil.uyku_duzeni == 'Erken Yatarım':
                skor += 18
                nedenler.append("🌙 Erken uyku düzeni")
            if kriter['gece_kusu'] and profil.uyku_duzeni == 'Gece Kuşuyum':
                skor += 18
                nedenler.append("🌙 Gece kuşu uyumu")
            if kriter['titiz'] and profil.temizlik_aliskanligi == 'Çok Titizim':
                skor += 18
                nedenler.append("✨ Çok titiz")

            if kullanici_profili and ilan.kullanici != user:
                uyum = kullanici_profili.eslesme_puani_hesapla(profil)
                skor += int(uyum * 0.25)
                if uyum >= 75:
                    nedenler.append(f"🤝 %{uyum} profil uyumu")

        if kriter['ucuz_sirala']:
            skor += max(0, int((10000 - float(ilan.fiyat)) / 120))

        sonuclar.append((skor, float(ilan.fiyat), ilan, nedenler))

    if kriter['ucuz_sirala'] and not any([kriter['ilce'], kriter['kampus'], kriter['evcil_dostu'], kriter['faturalar_dahil']]):
        sonuclar.sort(key=lambda x: x[1])
    else:
        sonuclar.sort(key=lambda x: (-x[0], x[1]))

    return sonuclar[:3]


def ai_sohbet_yanitla(mesaj, user=None):
    """KampüsAI asistanı: hibrit Gemini + akıllı Türkçe site rehberi ve ilan eşleştirme motoru."""
    metin = (mesaj or '').strip()
    norm = _normalize_tr(metin)

    varsayilan_oneriler = [
        "Canik Kampüsü yakını ilanlar",
        "6.500 TL altı en uygun evler",
        "Evcil hayvan dostu ilanlar",
        "Adli sicil ve güvenlik nasıl işliyor?",
    ]

    if not metin:
        return {
            'yanit': "Merhaba! Ben KampüsAI 🤖 Samsun'da bütçene, kampüsüne ve yaşam alışkanlıklarına en uygun ev arkadaşını bulmana ya da site kullanımında yardımcı olabilirim. Ne sormak istersin?",
            'ilanlar': [],
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    # 1. Kısa selamlama
    if norm in ('merhaba', 'selam', 'slm', 'hey', 'naber', 'iyi günler', 'iyi gunler', 'selamlar'):
        ad = f" {user.first_name}" if (user and user.is_authenticated and user.first_name) else ""
        return {
            'yanit': f"Merhaba{ad}! 👋 Ben **KampüsAI**, KampüsEvim'in akıllı öğrenci asistanıyım. İstersen sana uygun ev arkadaşı önerebilir (*'Atakum'da 7000 TL altı sigara içmeyen ev'*), istersen profil, belge yükleme veya güvenlik hakkında sorularını yanıtlayabilirim!",
            'ilanlar': [],
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    kriter = _kriterleri_cikar(metin)

    # 2. Site kullanımı / Profil / Güvenlik / Nasıl yapılır soruları (ilan araması DEĞİLSE)
    if not kriter['ilan_arama_niyeti']:
        yerel_yardim = _yardim_yaniti_bul(norm)
        gemini_yanit = _gemini_cagir(SITE_REHBERI, metin)
        if gemini_yanit:
            return {
                'yanit': gemini_yanit,
                'ilanlar': [],
                'kaynak': 'gemini',
                'oneriler': varsayilan_oneriler,
            }
        if yerel_yardim:
            return {
                'yanit': yerel_yardim,
                'ilanlar': [],
                'kaynak': 'kampus_ai',
                'oneriler': varsayilan_oneriler,
            }
        return {
            'yanit': (
                "Sana şu konularda anında yardımcı olabilirim 🤖:\n"
                "• **İlan Önerisi:** *'Atakum'da 7000 TL altı eşyalı ev'*, *'Canik Kampüsü yakını'*, *'Evcil hayvan dostu'*\n"
                "• **Profil & Fotoğraf:** Profil resmi, telefon ve yaşam kriteri güncelleme\n"
                "• **Güvenlik & Sicil:** e-Devlet adli sicil yükleme, KVKK ve şikayet sistemi\n"
                "• **İlan Verme & Mesajlaşma:** Çoklu fotoğraf, harita ve e-posta bildirimleri"
            ),
            'ilanlar': [],
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    # 3. Canlı ilan eşleştirme
    eslesenler = _ilanlari_puanla(kriter, user=user)
    ilan_kartlari = []
    ozet_satirlar = []
    for skor, fiyat, ilan, nedenler in eslesenler:
        if not nedenler:
            nedenler = [f"📍 {ilan.ilce}", f"🏠 {ilan.oda_sayisi}"]
            if ilan.esya_durumu:
                nedenler.append("🛋️ Eşyalı")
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
            f"- {ilan.baslik} ({ilan.ilce}, {ilan.kampus_yakinligi}, {ilan.oda_sayisi}, {int(ilan.fiyat)} TL, Eşyalı: {ilan.esya_durumu}, Faturalar dahil: {ilan.faturalar_dahil})"
        )

    gemini_yanit = None
    if ilan_kartlari:
        sistem = (
            SITE_REHBERI + "\n"
            "Öğrenciye aşağıdaki GERÇEK platform ilanlarına göre en fazla 3-4 cümlelik samimi, net Türkçe öneri sun. "
            "Listede olmayan sahte ilan uydurma. Kartlar zaten altta gösterilecek."
        )
        prompt = f"Öğrencinin sorusu: {metin}\n\nVeritabanından eşleşen en iyi ilanlar:\n" + "\n".join(ozet_satirlar)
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
        if kriter['max_fiyat']:
            filtre_etiketleri.append(f"**{kriter['max_fiyat']:,} ₺ altı**".replace(',', '.'))
        if kriter['sigarasiz']:
            filtre_etiketleri.append("**sigara içmeyen**")
        if kriter['evcil_dostu']:
            filtre_etiketleri.append("**evcil hayvan dostu**")
        if kriter['faturalar_dahil']:
            filtre_etiketleri.append("**faturalar dahil**")

        if filtre_etiketleri:
            giris = f"Aradığınız {', '.join(filtre_etiketleri)} kriterlerine göre canlı ilanları analiz ettim. "
        else:
            giris = "Samsun'daki güncel ve onaylı öğrenci ilanlarını senin için analiz ettim. "

        en_iyi = ilan_kartlari[0]
        yanit = (
            f"{giris}En güçlü eşleşme **{en_iyi['ilce']}** bölgesindeki "
            f"**{en_iyi['fiyat']:,} ₺/Ay** fiyatlı ilan görünüyor. ".replace(',', '.') +
            "Aşağıdaki kartlara tıklayarak fotoğrafları, harita konumunu ve uyum skorunu hemen inceleyebilirsin 👇"
        )
        kaynak = 'kampus_ai'
    else:
        yanit = "Şu anda aktif ilan bulunamadı, istersen ilk ilanı sen yayınlayabilirsin!"
        kaynak = 'kampus_ai'

    return {
        'yanit': yanit,
        'ilanlar': ilan_kartlari,
        'kaynak': kaynak,
        'oneriler': ["Atakum tramvay yakını evler", "Faturalar dahil ilanlar", "Ballıca Kampüsü çevresi", "Profil fotoğrafı nasıl eklenir?"],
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


def _turkce_adres_sorgulari_uret(ham_adres, hedef_ilce):
    """
    Türkçe adres metnini harita servislerinin (ArcGIS, Photon, OpenStreetMap Nominatim)
    nokta atışı bulabileceği temiz, kademeli Samsun sorgularına dönüştürür.
    Kat, daire, blok, apartman adı gibi haritalarda bulunmayan ekleri temizler.
    """
    if not ham_adres:
        return [f"{hedef_ilce}, Samsun, Türkiye"] if hedef_ilce else ["Samsun, Türkiye"]

    temiz = re.sub(r'\s+', ' ', ham_adres).strip()
    # "3125.sk" veya "mh.155" gibi bitişik mobil yazımlara boşluk ekle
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

    # Samsun yerel öğrenci kısaltmalarını (56lar, Türkiş, Çiftlik vb.) resmi karşılıkla zenginleştir
    acik_low = acik.lower()
    yerel_ek = None
    for takma, resmi in SAMSUN_YEREL_TAKMADLAR.items():
        if re.search(r'(?:^|\W)' + re.escape(takma) + r'(?:$|\W)', acik_low):
            yerel_ek = f"{resmi}, Samsun, Türkiye"
            break

    # Kat / daire / iç kapı / blok gürültüsünü temizle (harita servisleri bunları indekslemez)
    sokak_odakli = re.sub(
        r'\b(?:kat|k|daire|d|ic\s*kapi|iç\s*kapı|blok)\s*[:.]?\s*[a-zA-Z0-9/-]+',
        '',
        acik,
        flags=re.IGNORECASE,
    )
    # "No: 12/5" -> "12" (iç kapı no'sunu at, dış kapı no'sunu tut)
    sokak_odakli = re.sub(r'\bno\s*[:.]?\s*(\d+[a-zA-Z]?)(?:/\w+)?', r'\1', sokak_odakli, flags=re.IGNORECASE)
    # "Yıldız Apartmanı" / "Deniz Sitesi" gibi bina isimlerini çıkarılmış sürüm üret
    bina_siz = re.sub(
        r'\b[A-Za-zÇĞİÖŞÜçğıöşü0-9-]+\s+(?:Apartmanı|Sitesi|Residence|Rezidans|Konutları|Evleri)\b',
        '',
        sokak_odakli,
        flags=re.IGNORECASE,
    )
    # Kapı numarasız sadece sokak+mahalle sürümü
    kapi_siz = re.sub(r'(\b(?:Sokak|Caddesi|Bulvarı))\s+\d+[a-zA-Z]?\b', r'\1', bina_siz, flags=re.IGNORECASE)
    # Sayısal sokaklarda hem noktalı ("155. Sokak") hem noktasız ("155 Sokak") varyant
    noktali_sokak = re.sub(r'\b(\d{1,4})\s+(Sokak)\b', r'\1. \2', kapi_siz, flags=re.IGNORECASE)
    noktasiz_sokak = re.sub(r'\b(\d{1,4})\.\s*(Sokak)\b', r'\1 \2', kapi_siz, flags=re.IGNORECASE)
    # "Mahallesi" kelimesiz sade sürüm (Photon/OSM bazen "Mimarsinan" olarak eşler)
    mahallesiz = re.sub(r'\bMahallesi\b', '', noktali_sokak, flags=re.IGNORECASE)

    def _temizle(s):
        s = re.sub(r'\s*[,/]+\s*', ', ', s)
        s = re.sub(r',\s*,+', ', ', s)
        s = re.sub(r'\s+', ' ', s).strip(' ,.-')
        return s

    son_ek = f"{hedef_ilce}, Samsun, Türkiye" if hedef_ilce else "Samsun, Türkiye"

    adaylar = []
    for parca in (
        _temizle(bina_siz),
        _temizle(noktali_sokak),
        _temizle(mahallesiz),
        _temizle(noktasiz_sokak),
        _temizle(sokak_odakli),
    ):
        if not parca:
            continue
        low = parca.lower()
        if 'samsun' in low:
            sorgu = parca
        elif hedef_ilce and hedef_ilce.lower() in low:
            sorgu = f"{parca}, Samsun, Türkiye"
        else:
            sorgu = f"{parca}, {son_ek}"
        if sorgu not in adaylar:
            adaylar.append(sorgu)

    if yerel_ek and yerel_ek not in adaylar:
        if re.search(r'\b(?:Sokak|Caddesi|Bulvarı)\b', acik, flags=re.IGNORECASE):
            adaylar.append(yerel_ek)
        else:
            adaylar.insert(0, yerel_ek)

    # Mahalle adı yakalanabiliyorsa son kademe olarak ekle
    m_mah = re.search(r'([A-Za-zÇĞİÖŞÜçğıöşü0-9\s]{2,35}\bMahallesi)\b', acik, flags=re.IGNORECASE)
    if m_mah:
        mah_sorgu = f"{_temizle(m_mah.group(1))}, {son_ek}"
        if mah_sorgu not in adaylar:
            adaylar.append(mah_sorgu)

    return adaylar[:6]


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

    # 2) Deterministik temiz Türkçe Samsun arama sorguları
    sorgular = _turkce_adres_sorgulari_uret(ham_adres, hedef_ilce)

    # 3) Gemini AI YALNIZCA metin normalleştirme için kullanılır (ASLA koordinat uydurmaz!)
    if ham_adres and len(ham_adres) >= 4 and getattr(settings, 'GEMINI_API_KEY', '').strip():
        ai_yanit = _gemini_cagir(
            "Sen Samsun (Türkiye) Türkçe adres düzenleme uzmanısın. "
            "Kullanıcının dağınık yazdığı Samsun adresinden OpenStreetMap/Nominatim harita aramasında "
            "sokak veya bina düzeyinde eşleşecek en fazla 3 temiz arama sorgusu üret. "
            "Apartman adı, kat, daire, blok, 'yakını', 'karşısı' gibi ifadeleri arama sorgusundan çıkar. "
            "Kısaltmaları aç (mh->Mahallesi, sk->Sokak, cd->Caddesi, blv->Bulvarı). "
            "ASLA koordinat veya enlem/boylam yazma. Sadece JSON döndür: "
            '{"sorgular":["Sokak/Cadde No, Mahalle, İlçe, Samsun, Türkiye","Sokak/Cadde, Mahalle, İlçe, Samsun, Türkiye","Mahalle, İlçe, Samsun, Türkiye"],"ilce":"Atakum"}',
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
        'hedef_ilce': hedef_ilce,
        'lat': yedek_lat,
        'lng': yedek_lng,
        'adres': yedek_adres,
        'zoom': yedek_zoom,
        'kaynak': yedek_kaynak,
    }
