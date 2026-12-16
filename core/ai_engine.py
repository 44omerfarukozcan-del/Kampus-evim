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


def _normalize_tr(metin):
    """Türkçe karakterleri küçük harfe güvenli biçimde çevirir."""
    if not metin:
        return ''
    tablo = str.maketrans('İIŞĞÜÖÇ', 'iışğüöç')
    return metin.translate(tablo).lower().strip()


def _gemini_cagir(sistem_talimati, kullanici_mesaji, timeout=7):
    """GEMINI_API_KEY tanımlıysa Google Gemini REST API'yi çağırır; hata olursa None döner."""
    api_key = getattr(settings, 'GEMINI_API_KEY', '').strip()
    if not api_key:
        return None

    model = getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash')
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "system_instruction": {"parts": [{"text": sistem_talimati}]},
        "contents": [{"role": "user", "parts": [{"text": kullanici_mesaji}]}],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 450,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }

    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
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
    except Exception:
        logger.warning("Gemini API erişilemedi, yerel KampüsAI motoruna düşülüyor.", exc_info=True)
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
        'sadece_yardim': False,
    }

    # Yardım / güvenlik sorusu mu?
    yardim_kelimeleri = ['sicil', 'kvkk', 'güvenli', 'guvenli', 'nasıl kayıt', 'nasil kayit', 'nasıl ilan', 'nasil ilan', 'edu.tr', 'doğrulama', 'dogrulama', 'şikayet', 'sikayet', 'mail']
    ilan_kelimeleri = ['ilan', 'ev', 'oda', 'daire', 'kira', 'bütçe', 'butce', 'öner', 'oner', 'bul', 'atakum', 'canik', 'ilkadım', 'ilkadim', 'ballıca', 'ballica', 'tekkeköy', 'tekkekoy', 'omü', 'omu', 'ucuz', 'fiyat']
    if any(k in norm for k in yardim_kelimeleri) and not any(k in norm for k in ['atakum', 'canik', 'ilkadım', 'ilkadim', 'ballıca', 'ballica', 'tekkeköy', 'tekkekoy', 'öner', 'oner', 'ucuz', 'fiyat', 'bütçe', 'butce', 'oda', 'daire']):
        kriter['sadece_yardim'] = True
        return kriter

    # İlçe
    if 'atakum' in norm or 'türkiş' in norm or 'turkis' in norm or 'denizevleri' in norm or 'körfez' in norm or 'korfez' in norm or 'kurupelit' in norm or 'mimar sinan' in norm:
        kriter['ilce'] = 'Atakum'
    elif 'canik' in norm or 'kuzey yıldızı' in norm or 'kuzey yildizi' in norm:
        kriter['ilce'] = 'Canik'
    elif 'ilkadım' in norm or 'ilkadim' in norm or 'çiftlik' in norm or 'ciftlik' in norm or '56' in norm or 'meydan' in norm:
        kriter['ilce'] = 'İlkadım'
    elif 'ballıca' in norm or 'ballica' in norm or '19 mayıs' in norm or '19 mayis' in norm:
        kriter['ilce'] = '19 Mayıs (Ballıca)'
    elif 'tekkeköy' in norm or 'tekkekoy' in norm:
        kriter['ilce'] = 'Tekkeköy'

    # Kampüs
    if 'canik kamp' in norm or ('canik' in norm and 'kampüs' in norm) or ('canik' in norm and 'kampus' in norm):
        kriter['kampus'] = 'Samsun Üni. Canik Kampüsü'
    elif 'ballıca' in norm or 'ballica' in norm or 'havacılık' in norm or 'havacilik' in norm:
        kriter['kampus'] = 'Samsun Üni. Ballıca Kampüsü'
    elif 'omü' in norm or 'omu' in norm or 'kurupelit' in norm:
        kriter['kampus'] = 'OMÜ Kurupelit Kampüsü'
    elif 'tramvay' in norm or 'sahil' in norm:
        kriter['kampus'] = 'Tramvay Hattı / Merkez'

    # Bütçe / Fiyat (Örn: "7000", "7.000", "7 bin", "6500 tl altı")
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
    elif 'ev arkadaşı' in norm or 'ev arkadasi' in norm or 'boş oda' in norm or 'bos oda' in norm:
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
    if any(k in norm for k in ['titiz', 'çok temiz', 'cok temiz', 'düzenli', 'duzenli']):
        kriter['titiz'] = True
    if any(k in norm for k in ['eşyalı', 'esyali']):
        kriter['esyali'] = True
    if any(k in norm for k in ['fatura dahil', 'faturalar dahil', 'her şey dahil', 'her sey dahil']):
        kriter['faturalar_dahil'] = True
    if any(k in norm for k in ['ucuz', 'ekonomik', 'uygun fiyat', 'en uygun', 'bütçe dostu', 'butce dostu']):
        kriter['ucuz_sirala'] = True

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
    """KampüsAI asistanı: hibrit Gemini + akıllı Türkçe veritabanı eşleştirme yanıtı üretir."""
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
            'yanit': "Merhaba! Ben KampüsAI 🤖 Samsun'da bütçene, kampüsüne ve yaşam alışkanlıklarına en uygun ev arkadaşını bulmana yardımcı olabilirim. Ne arıyorsun?",
            'ilanlar': [],
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    # Kısa selamlama
    if norm in ('merhaba', 'selam', 'slm', 'hey', 'naber', 'iyi günler', 'iyi gunler', 'selamlar'):
        ad = f" {user.first_name}" if (user and user.is_authenticated and user.first_name) else ""
        return {
            'yanit': f"Merhaba{ad}! 👋 Ben **KampüsAI**, KampüsEvim'in akıllı öğrenci asistanıyım. Bana aradığın semti, bütçeni veya alışkanlıklarını yazman yeterli — örneğin *'Atakum'da 7000 TL altı sigara içmeyen ev arkadaşı'* diyebilirsin!",
            'ilanlar': [],
            'kaynak': 'kampus_ai',
            'oneriler': varsayilan_oneriler,
        }

    kriter = _kriterleri_cikar(metin)

    # Güvenlik / Platform yardım soruları
    if kriter['sadece_yardim']:
        if 'sicil' in norm or 'belge' in norm:
            yerel_yanit = (
                "🛡️ **Adli Sicil Doğrulama Süreci:**\n"
                "1. e-Devlet'ten barkodlu Adli Sicil Kaydı PDF belgenizi indirin.\n"
                "2. **Profilim → Adli Sicil Belgesi Yükle** sayfasından PDF'i yükleyin.\n"
                "3. Yönetici onayladığında size otomatik **e-posta bildirimi** gelir, güven skorunuz **+40 puan** artar ve ilan yayınlama yetkiniz açılır.\n"
                "Belgeniz KVKK kapsamında başka hiçbir kullanıcıyla paylaşılmaz."
            )
        elif 'kvkk' in norm or 'gizlilik' in norm or 'güven' in norm or 'guven' in norm or 'şikayet' in norm or 'sikayet' in norm:
            yerel_yanit = (
                "🔒 **KampüsEvim 3 Katmanlı Güvenlik Sistemi:**\n"
                "• **Sadece .edu.tr:** Yalnızca üniversite öğrencileri kayıt olabilir.\n"
                "• **Adli Sicil Onayı:** İlan verebilmek için yönetici onaylı e-Devlet sicil kaydı zorunludur.\n"
                "• **Anında Moderasyon:** Her ilan ve sohbette bulunan **Şikayet Et** butonuyla şüpheli içerikleri tek tıkla bildirebilirsiniz."
            )
        elif 'mail' in norm or 'bildirim' in norm:
            yerel_yanit = (
                "📧 **Akıllı E-Posta Bildirimleri:**\n"
                "Size yeni bir özel mesaj (DM) geldiğinde, ilanınıza soru sorulduğunda, sorduğunuz soru cevaplandığında veya adli sicil belgeniz onaylandığında kayıtlı `.edu.tr` adresinize anında bilgilendirme e-postası gönderilir."
            )
        else:
            yerel_yanit = (
                "🎓 **KampüsEvim Nasıl Çalışır?**\n"
                "1. `.edu.tr` üniversite e-postanızla kayıt olun.\n"
                "2. Profilinizde sigara, uyku, temizlik ve evcil hayvan tercihlerinizi belirleyin.\n"
                "3. İlanları haritada inceleyip **% uyum skorunuzu** görün ve güvenle mesajlaşın!"
            )

        gemini_yanit = _gemini_cagir(
            "Sen KampüsEvim platformunun (Samsun üniversite öğrencileri için .edu.tr ve adli sicil doğrulamalı ev arkadaşı platformu) yardımcı yapay zeka asistanı KampüsAI'sın. Kısa, samimi, güven verici ve Türkçe yanıt ver.",
            metin,
        )
        return {
            'yanit': gemini_yanit or yerel_yanit,
            'ilanlar': [],
            'kaynak': 'gemini' if gemini_yanit else 'kampus_ai',
            'oneriler': ["Canik Kampüsü yakını ilanlar", "Atakum'da faturalar dahil evler", "En ucuz ilanlar hangileri?"],
        }

    # Canlı ilan eşleştirme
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

    # Gemini API aktifse canlı ilan bağlamıyla doğal yanıt üret
    gemini_yanit = None
    if ilan_kartlari:
        sistem = (
            "Sen KampüsEvim'in yapay zeka asistanı KampüsAI'sın. Samsun'daki üniversite öğrencilerine "
            "aşağıdaki GERÇEK platform ilanlarına göre en fazla 3-4 cümlelik samimi, net Türkçe öneri sun. "
            "Listede olmayan sahte ilan uydurma. Kartlar zaten altta gösterilecek, bu yüzden neden bu seçeneklerin uygun olduğunu kısaca özetle."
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
        'oneriler': ["Atakum tramvay yakını evler", "Faturalar dahil ilanlar", "Ballıca Kampüsü çevresi", "Güvenlik nasıl sağlanıyor?"],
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

    # Akıllı yerel Türkçe ilan metni üreticisi (anında ve sıfır hata)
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
    """İlan detay sayfası için hızlı, sıfır gecikmeli AI Fiyat, Güven ve Uyum Analizi üretir."""
    # 1. İlçe ortalama fiyat karşılaştırması
    ortalama_dict = Ilan.objects.filter(is_active=True, ilce=ilan.ilce).aggregate(ort=Avg('fiyat'))
    ilce_ort = float(ortalama_dict['ort'] or ilan.fiyat)
    fiyat = float(ilan.fiyat)
    fark_yuzde = round(((fiyat - ilce_ort) / ilce_ort) * 100) if ilce_ort else 0

    if fark_yuzde <= -8:
        fiyat_etiket = f"Fırsat Fiyat ({ilan.ilce} ortalamasının %{abs(fark_yuzde)} altında)"
        fiyat_renk = "success"
    elif fark_yuzde >= 12:
        fiyat_etiket = f"Ortalamanın %{fark_yuzde} Üzerinde ({ilan.ilce} ort: {int(ilce_ort):,} ₺)".replace(',', '.')
        fiyat_renk = "warning"
    else:
        fiyat_etiket = f"Piyasa Ortalamasında ({ilan.ilce} ort: {int(ilce_ort):,} ₺)".replace(',', '.')
        fiyat_renk = "primary"

    # 2. Güven analizi
    guven = sahip_profili.guven_skoru
    if guven >= 80:
        guven_notu = f"Yüksek Güven (%{guven}): .edu.tr ve onaylı adli sicil doğrulaması tamamlanmış."
    elif guven >= 50:
        guven_notu = f"Orta-Yüksek Güven (%{guven}): Üniversite öğrencisi doğrulaması aktif."
    else:
        guven_notu = f"Temel Profil (%{guven}): Yüz yüze görüşme ve belge kontrolü önerilir."

    # 3. Kişiselleştirilmiş alışkanlık analizi
    maddeler = []
    if kullanici and kullanici.is_authenticated and kullanici != ilan.kullanici and kullanici_profili:
        if kullanici_profili.sigara_kullanimi == sahip_profili.sigara_kullanimi:
            maddeler.append(f"✅ Sigara tercihiniz birebir örtüşüyor ({sahip_profili.sigara_kullanimi}).")
        elif 'Fark Etmez' not in (kullanici_profili.sigara_kullanimi, sahip_profili.sigara_kullanimi):
            maddeler.append(f"⚠️ Sigara tercihinde fark var (Siz: {kullanici_profili.sigara_kullanimi} / İlan sahibi: {sahip_profili.sigara_kullanimi}).")

        if kullanici_profili.uyku_duzeni == sahip_profili.uyku_duzeni:
            maddeler.append(f"✅ Uyku düzeniniz uyumlu ({sahip_profili.uyku_duzeni}).")
        elif 'Esnek' in (kullanici_profili.uyku_duzeni, sahip_profili.uyku_duzeni):
            maddeler.append(f"👍 Esnek uyku düzeni sayesinde rahat anlaşabilirsiniz.")
        else:
            maddeler.append(f"⚠️ Uyku saatleri farklı ({kullanici_profili.uyku_duzeni} vs {sahip_profili.uyku_duzeni}).")

        if kullanici_profili.evcil_hayvan == sahip_profili.evcil_hayvan:
            maddeler.append(f"✅ Evcil hayvan yaklaşımınız aynı ({sahip_profili.evcil_hayvan}).")

        if kullanici_profili.temizlik_aliskanligi == sahip_profili.temizlik_aliskanligi:
            maddeler.append(f"✅ Temizlik standardınız birebir aynı ({sahip_profili.temizlik_aliskanligi}).")
    else:
        maddeler.append(f"📍 {ilan.kampus_yakinligi} ulaşımı için konumlandırılmış {ilan.oda_sayisi} ilan.")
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
