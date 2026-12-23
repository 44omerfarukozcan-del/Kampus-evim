import json
import logging
import random
import re
import urllib.error
import urllib.request
import zlib
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from .ai_engine import _gemini_cagir, _gemini_pdf_oku, _normalize_tr

logger = logging.getLogger(__name__)


# ==============================================================================
# 1. WHATSAPP 6 HANELİ OTP SİSTEMİ (5 dk geçerlilik, hız & deneme sınırı)
# ==============================================================================
def telefon_normalize(telefon):
    rakamlar = re.sub(r'\D+', '', (telefon or '').strip())
    if rakamlar.startswith('90') and len(rakamlar) == 12:
        return '+' + rakamlar
    if rakamlar.startswith('0') and len(rakamlar) == 11:
        return '+90' + rakamlar[1:]
    if len(rakamlar) == 10 and rakamlar.startswith('5'):
        return '+90' + rakamlar
    return ('+' + rakamlar) if rakamlar else ''


def whatsapp_otp_gonder(kullanici, telefon, request=None):
    """
    6 haneli WhatsApp OTP kodu üretir (5 dk geçerli).
    60 sn tekrar gönderim beklemesi ve saatlik 5 gönderim sınırı uygular.
    WHATSAPP_API_TOKEN tanımlıysa Meta Cloud API'ye gönderir; aksi halde güvenli test/e-posta yedek modunda çalışır.
    Dönüş: (basarili: bool, mesaj: str, kanal: str, test_kodu: str|None)
    """
    norm_tel = telefon_normalize(telefon)
    if not norm_tel or len(norm_tel) < 12:
        return False, "Lütfen geçerli bir Türkiye cep telefonu numarası girin (Örn: 05XX XXX XX XX).", "hata", None

    simdi = timezone.now()
    if kullanici.whatsapp_son_gonderim:
        fark = (simdi - kullanici.whatsapp_son_gonderim).total_seconds()
        if fark < 60:
            return False, f"Yeni kod istemek için lütfen {int(60 - fark)} saniye bekleyin.", "limit", None
        if fark > 3600:
            kullanici.whatsapp_gonderim_sayisi = 0

    if kullanici.whatsapp_gonderim_sayisi >= 5:
        return False, "Saatlik WhatsApp doğrulama kodu sınırına (5) ulaştınız. Lütfen biraz sonra tekrar deneyin.", "limit", None

    kod = str(random.randint(100000, 999999))
    kullanici.telefon_numarasi_dogrulama = norm_tel
    kullanici.whatsapp_kod = kod
    kullanici.whatsapp_kod_son_tarih = simdi + timedelta(minutes=5)
    kullanici.whatsapp_deneme_sayisi = 0
    kullanici.whatsapp_gonderim_sayisi = (kullanici.whatsapp_gonderim_sayisi or 0) + 1
    kullanici.whatsapp_son_gonderim = simdi
    kullanici.save(update_fields=[
        'telefon_numarasi_dogrulama', 'whatsapp_kod', 'whatsapp_kod_son_tarih',
        'whatsapp_deneme_sayisi', 'whatsapp_gonderim_sayisi', 'whatsapp_son_gonderim',
    ])

    # Profil telefon alanını da senkronize et (varsayılan gizli)
    from .models import KullaniciProfili
    profil, _ = KullaniciProfili.objects.get_or_create(kullanici=kullanici)
    if not profil.telefon_numarasi:
        profil.telefon_numarasi = norm_tel
        profil.save(update_fields=['telefon_numarasi'])

    token = getattr(settings, 'WHATSAPP_API_TOKEN', '').strip()
    phone_id = getattr(settings, 'WHATSAPP_PHONE_ID', '').strip()
    if token and phone_id:
        try:
            url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
            payload = {
                "messaging_product": "whatsapp",
                "to": norm_tel.lstrip('+'),
                "type": "text",
                "text": {
                    "body": f"KampüsEvim doğrulama kodunuz: {kod}. Bu kod 5 dakika geçerlidir. Kimseyle paylaşmayın."
                },
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode('utf-8'),
                headers={
                    'Authorization': f'Bearer {token}',
                    'Content-Type': 'application/json',
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=6) as resp:
                if 200 <= resp.status < 300:
                    return True, f"📱 {norm_tel} numaralı WhatsApp hesabınıza 6 haneli doğrulama kodu gönderildi (5 dk geçerli).", "whatsapp", None
        except Exception as e:
            logger.warning("WhatsApp Cloud API gönderim hatası: %s", e)

    # Meta WhatsApp API anahtarı henüz girilmediyse: e-posta yedeği + demo bilgisi
    from .emails import basvuru_durumu_maili_gonder
    basvuru_durumu_maili_gonder(
        request, kullanici,
        "WhatsApp Doğrulama Kodunuz (Yedek İletim)",
        f"WhatsApp doğrulama kodunuz: {kod} (5 dakika geçerlidir)."
    )
    return (
        True,
        f"📱 WhatsApp API henüz aktif olmadığı için 6 haneli kod (.edu.tr e-postanıza ve test ekranına) iletildi. Kod 5 dakika geçerlidir.",
        "fallback",
        kod,
    )


def whatsapp_otp_dogrula(kullanici, girilen_kod, request=None):
    """6 haneli WhatsApp OTP kodunu süre (5 dk) ve maks. 5 deneme sınırı ile doğrular."""
    kod = (girilen_kod or '').strip()
    if not kullanici.whatsapp_kod:
        return False, "Aktif bir doğrulama kodu bulunmuyor. Lütfen yeni kod isteyin."
    if kullanici.whatsapp_deneme_sayisi >= 5:
        return False, "Çok fazla hatalı deneme yaptınız. Güvenlik için yeni doğrulama kodu isteyin."
    if kullanici.whatsapp_kod_son_tarih and timezone.now() > kullanici.whatsapp_kod_son_tarih:
        return False, "Doğrulama kodunun 5 dakikalık süresi doldu. Lütfen yeni kod isteyin."

    if kod == kullanici.whatsapp_kod:
        kullanici.telefon_dogrulandi = True
        kullanici.whatsapp_kod = ''
        kullanici.whatsapp_deneme_sayisi = 0
        kullanici.save(update_fields=['telefon_dogrulandi', 'whatsapp_kod', 'whatsapp_deneme_sayisi'])
        hesap_durumu_guncelle(kullanici, request=request)
        return True, "✅ WhatsApp telefon numaranız başarıyla doğrulandı!"

    kullanici.whatsapp_deneme_sayisi = (kullanici.whatsapp_deneme_sayisi or 0) + 1
    kullanici.save(update_fields=['whatsapp_deneme_sayisi'])
    kalan = max(0, 5 - kullanici.whatsapp_deneme_sayisi)
    return False, f"⚠️ Hatalı kod girdiniz! Kalan deneme hakkı: {kalan}"


# ==============================================================================
# 2. PDF METİN ÇIKARMA & RESMÎ BARKOD DOĞRULAMA KANCASI
# ==============================================================================
def pdf_metin_cikar(dosya_yolu_veya_bayt):
    """
    PDF belgesinden düz metin çıkarır (pypdf varsa onu kullanır, yoksa dahili FlateDecode
    akış çözümleyici ile bağımlılıksız metin çıkarımı yapar).
    """
    ham = b''
    if isinstance(dosya_yolu_veya_bayt, (bytes, bytearray)):
        ham = bytes(dosya_yolu_veya_bayt)
    else:
        try:
            with open(dosya_yolu_veya_bayt, 'rb') as f:
                ham = f.read()
        except Exception:
            return ''

    # 1. pypdf mevcutsa yüksek doğrulukla oku
    try:
        import io
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(ham))
        parcalar = [page.extract_text() or '' for page in reader.pages[:4]]
        metin = '\n'.join(parcalar).strip()
        if metin:
            return metin[:8000]
    except Exception:
        pass

    # 2. Bağımlılıksız yedek PDF metin okuyucu (sıkıştırılmış + ham akışlar)
    cikarilan = []
    # Ham PDF metin blokları
    for m in re.finditer(rb'\(([^()\\]{2,200})\)', ham):
        try:
            cikarilan.append(m.group(1).decode('latin-1', errors='ignore'))
        except Exception:
            pass
    # FlateDecode (zlib) akışları
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', ham, flags=re.S):
        blok = m.group(1)
        try:
            acik = zlib.decompress(blok)
            for tm in re.finditer(rb'\(([^()\\]{2,200})\)', acik):
                cikarilan.append(tm.group(1).decode('utf-8', errors='ignore') or tm.group(1).decode('latin-1', errors='ignore'))
        except Exception:
            continue

    birlesik = ' '.join(cikarilan)
    birlesik = re.sub(r'\s+', ' ', birlesik).strip()
    return birlesik[:8000]


def _barkod_bul(metin):
    """e-Devlet belge barkod/doğrulama kodunu metinden yakalar (PDF tarih damgalarını eler)."""
    if not metin:
        return ''
    desenler = [
        r'\b(YOK[A-Z0-9]{8,24})\b',
        r'(?:barkod|doğrulama\s*kodu|belge\s*no)[^A-Z0-9]{0,12}([A-Z0-9\-]{8,32})',
        r'\b([A-Z]{2,8}[0-9][A-Z0-9]{5,20})\b',
    ]
    for d in desenler:
        for m in re.finditer(d, metin, flags=re.I):
            aday = m.group(1).strip().upper()
            # PDF oluşturma zaman damgasını (20261218113053 gibi saf rakam) barkod sanma
            if re.fullmatch(r'20\d{10,16}', aday) or aday.isdigit():
                continue
            if any(c.isalpha() for c in aday) and any(c.isdigit() for c in aday):
                return aday
    return ''


def _tarih_bul(metin):
    """Belgedeki DD.MM.YYYY veya YYYY-MM-DD tarihini bulur."""
    if not metin:
        return None
    for m in re.finditer(r'\b(\d{2})[./-](\d{2})[./-](20\d{2})\b', metin):
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            continue
    for m in re.finditer(r'\b(20\d{2})-(\d{2})-(\d{2})\b', metin):
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
    return None


def _ad_soyad_eslesir_mi(kullanici, metin, cikarilan_ad=''):
    """Kullanıcının ad ve soyadının belge metninde geçip geçmediğini Türkçe/ASCII ve çift isim toleranslı kontrol eder."""
    def _sade(s):
        s = _normalize_tr(s)
        return s.translate(str.maketrans('ışğüöç', 'isguoc'))

    ad = _sade(kullanici.first_name)
    soyad = _sade(kullanici.last_name)
    if not ad or not soyad:
        return False
    hedef = _sade(f"{cikarilan_ad} {metin}")
    ad_parcalari = [p for p in ad.split() if len(p) >= 2]
    soyad_parcalari = [p for p in soyad.split() if len(p) >= 2]
    if not ad_parcalari or not soyad_parcalari:
        return False
    return all(p in hedef for p in ad_parcalari) and all(p in hedef for p in soyad_parcalari)


# ==============================================================================
# 3. ÖĞRENCİ BELGESİ & ADLİ SİCİL YAPAY ZEKÂ (AI) + PDF OTOMATİK ONAY MOTORU
# ==============================================================================
def ogrenci_belgesi_analiz_et(belge_obj, ham_bayt, request=None):
    """Öğrenci belgesini PDF metin + Gemini Native PDF AI ile okuyup aktif öğrencilik doğrulandığında otomatik onaylar."""
    metin = pdf_metin_cikar(ham_bayt)
    norm = _normalize_tr(metin)
    sade = norm.translate(str.maketrans('ışğüöç', 'isguoc'))
    kullanici = belge_obj.kullanici

    barkod = _barkod_bul(metin)
    tarih = _tarih_bul(metin)
    universite = ''
    ogr_durumu = ''
    cikarilan_ad = ''
    ai_onay_onerisi = False

    uni_m = re.search(r'([A-ZÇĞİÖŞÜa-zçğıöşü\s]{3,55}(?:üniversitesi|universitesi))', metin, flags=re.I)
    if uni_m:
        universite = uni_m.group(1).strip()[:140]
    if any(k in sade for k in ('aktif ogrenci', 'kayitli ogrenci', 'ogrencilik durumu: aktif', 'ogrenci belgesi')):
        ogr_durumu = 'Aktif Öğrenci'
    elif any(k in sade for k in ('pasif', 'mezun', 'kayit silinmis')):
        ogr_durumu = 'Pasif / Mezun'

    if getattr(settings, 'GEMINI_API_KEY', '').strip():
        sistem_prompt = (
            "Sen KampüsEvim öğrenci belgesi doğrulama yapay zekâsısın. Verilen e-Devlet/YÖK öğrenci belgesini dikkatlice oku "
            "ve YALNIZCA geçerli JSON döndür: "
            '{"ad_soyad":"Belgedeki Ad Soyad","universite":"Üniversite Adı","ogrencilik_durumu":"Aktif Öğrenci veya Pasif","barkod_no":"YOK...","belge_tarihi":"YYYY-MM-DD","onayla":true,"not":""}'
        )
        ai_yanit = None
        # Gerçek e-Devlet PDF'lerini (CIDFont/gömülü font sorununu sıfırlamak için) doğrudan Gemini PDF okuyucuya gönder
        if ham_bayt and len(ham_bayt) >= 500:
            ai_yanit = _gemini_pdf_oku(
                sistem_prompt,
                f"Hesap sahibi: {kullanici.get_full_name() or kullanici.username}\nBu PDF öğrenci belgesini okuyup JSON döndür.",
                ham_bayt,
                timeout=18,
            )
        if not ai_yanit and metin:
            ai_yanit = _gemini_cagir(
                sistem_prompt,
                f"Hesap sahibi: {kullanici.get_full_name() or kullanici.username}\nBelge metni:\n{metin[:3500]}",
                timeout=8,
            )
        if ai_yanit:
            m = re.search(r'\{.*\}', ai_yanit, flags=re.S)
            if m:
                try:
                    j = json.loads(m.group(0))
                    cikarilan_ad = (j.get('ad_soyad') or '')[:115]
                    if j.get('universite'):
                        universite = j['universite'][:140]
                    if j.get('ogrencilik_durumu'):
                        ogr_durumu = j['ogrencilik_durumu'][:55]
                    if j.get('barkod_no') and not str(j['barkod_no']).strip().isdigit():
                        barkod = str(j['barkod_no']).strip().upper()[:60]
                    ai_onay_onerisi = bool(j.get('onayla') is True)
                    if j.get('belge_tarihi'):
                        try:
                            tarih = datetime.strptime(str(j['belge_tarihi'])[:10], '%Y-%m-%d').date()
                        except ValueError:
                            pass
                except Exception:
                    pass

    ad_eslesti = _ad_soyad_eslesir_mi(kullanici, metin, cikarilan_ad)
    hesap_adi_eksik = not (kullanici.first_name.strip() and kullanici.last_name.strip())
    tarih_uygun = (tarih is None) or ((date.today() - tarih).days <= 120 and (date.today() - tarih).days >= -2)
    aktif_mi = ('aktif' in _normalize_tr(ogr_durumu))

    otomatik_onay = bool(aktif_mi and ad_eslesti and tarih_uygun) or bool(ai_onay_onerisi and ad_eslesti and aktif_mi)

    if ad_eslesti:
        ad_durum_notu = f"Eşleşti ({cikarilan_ad or kullanici.get_full_name()})"
    elif hesap_adi_eksik:
        ad_durum_notu = f"Hesabınızda Ad/Soyad boş! (Belgedeki: {cikarilan_ad or 'Okunamadı'} — Yönetim/Profilden Ad-Soyad ekleyin)"
    else:
        ad_durum_notu = f"Doğrulanamadı (Hesap: {kullanici.get_full_name()} / Belge: {cikarilan_ad or 'Okunamadı'})"

    notlar = [
        f"Ad-Soyad Eşleşmesi: {ad_durum_notu}",
        f"Üniversite: {universite or 'Tespit edilemedi'}",
        f"Öğrencilik Durumu: {ogr_durumu or 'Belirsiz'}",
        f"Belge Tarihi: {tarih.strftime('%d.%m.%Y') if tarih else 'Belirtilmemiş'}",
        f"Barkod: {barkod or 'Belirtilmemiş'}",
        f"AI Kararı: {'Otomatik Onaylandı' if otomatik_onay else 'Yönetici İncelemesine Aktarıldı'}",
    ]

    belge_obj.barkod_no = barkod
    belge_obj.universite = universite
    belge_obj.ogrencilik_durumu = ogr_durumu
    belge_obj.belge_tarihi = tarih
    belge_obj.cikarilan_ad_soyad = cikarilan_ad or (kullanici.get_full_name() if ad_eslesti else '')
    belge_obj.ad_eslesti = ad_eslesti
    belge_obj.resmi_dogrulandi = otomatik_onay
    belge_obj.ai_ozet = '\n'.join(notlar)

    if otomatik_onay:
        belge_obj.durum = 'Otomatik Onaylandı'
        belge_obj.onay_durumu = True
    else:
        belge_obj.durum = 'İncelemede'
        belge_obj.onay_durumu = False

    belge_obj.save()
    hesap_durumu_guncelle(kullanici, request=request)
    return belge_obj


def sicil_belgesi_analiz_et(belge_obj, ham_bayt, request=None):
    """
    Adli Sicil PDF belgesini okuyup 'Adli Sicil Kaydı Yoktur' ve 'Arşiv Kaydı Yoktur'
    kriterlerini Gemini Native PDF AI + PDF metin analiziyle değerlendirir.
    Temiz olduğu doğrulanan belgeleri YAPAY ZEKÂ OTOMATİK ONAYLAR; belirsiz veya kayıt bulunanları
    otomatik reddetmeden yönetici incelemesine aktarır.
    """
    metin = pdf_metin_cikar(ham_bayt)
    norm = _normalize_tr(metin)
    sade = norm.translate(str.maketrans('ışğüöç', 'isguoc'))
    kullanici = belge_obj.kullanici

    barkod = _barkod_bul(metin)
    tarih = _tarih_bul(metin)
    cikarilan_ad = ''
    ai_onay_onerisi = False

    # Adli sicil kaydı ve arşiv kaydı AYRI değerlendirme (Türkçe ve ASCII toleranslı)
    adli_sicil_temiz = None
    arsiv_kaydi_temiz = None

    if 'adli sicil kaydi yoktur' in sade:
        adli_sicil_temiz = True
    elif 'adli sicil kaydi vardir' in sade:
        adli_sicil_temiz = False

    if 'adli sicil arsiv kaydi yoktur' in sade or 'arsiv kaydi yoktur' in sade:
        arsiv_kaydi_temiz = True
    elif 'arsiv kaydi vardir' in sade:
        arsiv_kaydi_temiz = False

    if getattr(settings, 'GEMINI_API_KEY', '').strip():
        sistem_prompt = (
            "Sen KampüsEvim adli sicil doğrulama yapay zekâsısın. Verilen e-Devlet Adli Sicil PDF belgesini dikkatlice oku. "
            "Belgede 'ADLİ SİCİL KAYDI YOKTUR' yazıyorsa adli_sicil_temiz=true, 'ARŞİV KAYDI YOKTUR' yazıyorsa arsiv_kaydi_temiz=true "
            "ve ikisi de temizse onayla=true döndür. YALNIZCA geçerli JSON döndür: "
            '{"ad_soyad":"","barkod_no":"","belge_tarihi":"YYYY-MM-DD","adli_sicil_temiz":true,"arsiv_kaydi_temiz":true,"onayla":true,"not":""}'
        )
        ai_yanit = None
        if ham_bayt and len(ham_bayt) >= 500:
            ai_yanit = _gemini_pdf_oku(
                sistem_prompt,
                f"Hesap sahibi: {kullanici.get_full_name() or kullanici.username}\nBu PDF adli sicil belgesini okuyup JSON döndür.",
                ham_bayt,
                timeout=18,
            )
        if not ai_yanit and metin:
            ai_yanit = _gemini_cagir(
                sistem_prompt,
                f"Hesap sahibi: {kullanici.get_full_name() or kullanici.username}\nBelge metni:\n{metin[:3500]}",
                timeout=8,
            )
        if ai_yanit:
            m = re.search(r'\{.*\}', ai_yanit, flags=re.S)
            if m:
                try:
                    j = json.loads(m.group(0))
                    cikarilan_ad = (j.get('ad_soyad') or '')[:115]
                    if j.get('barkod_no') and not str(j['barkod_no']).strip().isdigit():
                        barkod = str(j['barkod_no']).strip().upper()[:60]
                    if adli_sicil_temiz is None and isinstance(j.get('adli_sicil_temiz'), bool):
                        adli_sicil_temiz = j['adli_sicil_temiz']
                    if arsiv_kaydi_temiz is None and isinstance(j.get('arsiv_kaydi_temiz'), bool):
                        arsiv_kaydi_temiz = j['arsiv_kaydi_temiz']
                    ai_onay_onerisi = bool(j.get('onayla') is True)
                    if j.get('belge_tarihi'):
                        try:
                            tarih = datetime.strptime(str(j['belge_tarihi'])[:10], '%Y-%m-%d').date()
                        except ValueError:
                            pass
                except Exception:
                    pass

    ad_eslesti = _ad_soyad_eslesir_mi(kullanici, metin, cikarilan_ad)
    hesap_adi_eksik = not (kullanici.first_name.strip() and kullanici.last_name.strip())
    tarih_uygun = (tarih is None) or ((date.today() - tarih).days <= 60 and (date.today() - tarih).days >= -2)

    # 'Adli Sicil Kaydı Yoktur' doğrulanmış ve arşiv kaydı olumsuz değilse + ad eşleşiyorsa AI otomatik onaylar!
    otomatik_onay = bool(
        adli_sicil_temiz is True
        and arsiv_kaydi_temiz is not False
        and ad_eslesti
        and tarih_uygun
    ) or bool(ai_onay_onerisi and adli_sicil_temiz is True and arsiv_kaydi_temiz is not False and ad_eslesti)

    def _etiket(val):
        if val is True:
            return 'Temiz (Kayıt Yoktur)'
        if val is False:
            return 'Kayıt Tespit Edildi — İnsan İncelemesi Zorunlu'
        return 'Belirsiz — İnsan İncelemesi Gerekli'

    if ad_eslesti:
        ad_durum_notu = f"Eşleşti ({cikarilan_ad or kullanici.get_full_name()})"
    elif hesap_adi_eksik:
        ad_durum_notu = f"Hesabınızda Ad/Soyad boş! (Belgedeki: {cikarilan_ad or 'Okunamadı'} — Yönetim/Profilden Ad-Soyad ekleyin)"
    else:
        ad_durum_notu = f"Doğrulanamadı (Hesap: {kullanici.get_full_name()} / Belge: {cikarilan_ad or 'Okunamadı'})"

    notlar = [
        f"Ad-Soyad Eşleşmesi: {ad_durum_notu}",
        f"Adli Sicil Kaydı: {_etiket(adli_sicil_temiz)}",
        f"Adli Sicil Arşiv Kaydı: {_etiket(arsiv_kaydi_temiz)}",
        f"Belge Tarihi: {tarih.strftime('%d.%m.%Y') if tarih else 'Belirtilmemiş'}",
        f"Barkod: {barkod or 'Belirtilmemiş'}",
        f"AI Kararı: {'Otomatik Onaylandı (Adli Sicil Kaydı Yoktur)' if otomatik_onay else 'Yönetici İncelemesine Aktarıldı'}",
    ]

    belge_obj.barkod_no = barkod
    belge_obj.belge_tarihi = tarih
    belge_obj.cikarilan_ad_soyad = cikarilan_ad or (kullanici.get_full_name() if ad_eslesti else '')
    belge_obj.ad_eslesti = ad_eslesti
    belge_obj.adli_sicil_temiz = adli_sicil_temiz
    belge_obj.arsiv_kaydi_temiz = arsiv_kaydi_temiz
    belge_obj.resmi_dogrulandi = otomatik_onay
    belge_obj.ai_ozet = '\n'.join(notlar)

    if otomatik_onay:
        belge_obj.durum = 'Otomatik Onaylandı'
        belge_obj.onay_durumu = True
    else:
        # Olumsuz veya belirsiz sonuçlarda otomatik ret yapılmaz -> İnsan incelemesi & itiraz hakkı
        belge_obj.durum = 'İncelemede'
        belge_obj.onay_durumu = False

    belge_obj.save()
    if otomatik_onay:
        from .emails import sicil_onay_maili_gonder
        sicil_onay_maili_gonder(request, belge_obj)
    hesap_durumu_guncelle(kullanici, request=request)
    return belge_obj


# ==============================================================================
# 4. OTOMATİK HESAP ONAYLAMA & 9 AŞAMALI HESAP DURUMU MOTORU
# ==============================================================================
def hesap_durumu_guncelle(kullanici, request=None, bildirim_gonder=True):
    """
    9 hesap durumundan uygun olanı hesaplar; tüm koşullar tamamsa hesabı otomatik 'Onaylandı' yapar.
    Askıya alındı / Reddedildi durumlarını yönetici aksiyonu dışında ezmez.
    """
    onceki = kullanici.hesap_durumu
    if onceki in ('Askıya alındı', 'Reddedildi'):
        return onceki

    try:
        ogrenci_belge = kullanici.ogrenci_belgesi
    except Exception:
        ogrenci_belge = None

    try:
        sicil_belge = kullanici.sicilbelgesi
    except Exception:
        sicil_belge = None

    yeni_durum = onceki
    oto_onay = False

    if not kullanici.eposta_dogrulandi:
        yeni_durum = 'E-posta bekleniyor'
    elif getattr(settings, 'WHATSAPP_OTP_ACTIVE', False) and not kullanici.telefon_dogrulandi:
        yeni_durum = 'Telefon bekleniyor'
    elif ogrenci_belge is None:
        yeni_durum = 'Belge bekleniyor'
    elif ogrenci_belge.durum == 'Yeniden Belge Gerekli':
        yeni_durum = 'Yeniden belge gerekli'
    elif sicil_belge is None:
        yeni_durum = 'Adli sicil bekleniyor'
    elif sicil_belge.durum == 'Yeniden Belge Gerekli':
        yeni_durum = 'Yeniden belge gerekli'
    elif ogrenci_belge.onay_durumu and sicil_belge.onay_durumu:
        yeni_durum = 'Onaylandı'
        oto_onay = (
            ogrenci_belge.durum == 'Otomatik Onaylandı'
            and sicil_belge.durum == 'Otomatik Onaylandı'
        )
    else:
        yeni_durum = 'İncelemede'

    if yeni_durum != onceki or (oto_onay and not kullanici.otomatik_onaylandi):
        kullanici.hesap_durumu = yeni_durum
        if oto_onay:
            kullanici.otomatik_onaylandi = True
        kullanici.save(update_fields=['hesap_durumu', 'otomatik_onaylandi'])

        if bildirim_gonder and yeni_durum in ('Onaylandı', 'Yeniden belge gerekli', 'İncelemede'):
            from .emails import basvuru_durumu_maili_gonder
            basvuru_durumu_maili_gonder(
                request,
                kullanici,
                f"Başvuru Durumunuz Güncellendi: {yeni_durum}",
                f"KampüsEvim hesap durumunuz '{yeni_durum}' olarak güncellendi. Başvuru Durumu panelinizden tüm adımları takip edebilirsiniz.",
            )
    return yeni_durum


# ==============================================================================
# 5. İLAN SAHTECİLİK, MÜKERRER İLAN & KOPYA FOTOĞRAF TESPİTİ
# ==============================================================================
SUPHELI_ILAN_KELIMELERI = (
    'kapora', 'ön ödeme', 'on odeme', 'peşin havale', 'pesin havale',
    'western union', 'kripto', 'bitcoin', 'komisyon', 'emlakçı', 'emlakci',
    'telegram', 'acil nakit', 'iban', 'hesaba yatır', 'hesaba yatir',
    'evi görmeden', 'evi gormeden', 'anahtarı kargoyla', 'anahtari kargoyla',
)


def ilan_risk_analizi_yap(ilan, foto_hash_listesi=None):
    """
    İlan metninde dolandırıcılık/sahtecilik işaretlerini, mükerrer ilanları ve
    kopyalanmış fotoğraf hash'lerini tespit eder.
    """
    from .models import Ilan, IlanFotograf

    risk = 0
    notlar = []
    mukerrer = False

    norm = _normalize_tr(f"{ilan.baslik} {ilan.aciklama}")
    bulunan_kelimeler = [k for k in SUPHELI_ILAN_KELIMELERI if k in norm]
    if bulunan_kelimeler:
        risk += min(55, 22 + len(bulunan_kelimeler) * 12)
        notlar.append("Şüpheli ödeme/emlak ifadesi: " + ", ".join(bulunan_kelimeler[:5]))

    # Anormal düşük fiyat şüphesi
    try:
        if float(ilan.fiyat) < 1500:
            risk += 20
            notlar.append("Piyasa ortalamasının belirgin altında kira bedeli (< 1.500 TL).")
    except Exception:
        pass

    # Mükerrer ilan kontrolü (aynı kullanıcı veya benzer başlık+ilçe+fiyat)
    benzer_qs = Ilan.objects.exclude(pk=ilan.pk).filter(
        Q(baslik__iexact=ilan.baslik, ilce=ilan.ilce) |
        Q(kullanici=ilan.kullanici, ilce=ilan.ilce, fiyat=ilan.fiyat, oda_sayisi=ilan.oda_sayisi, is_active=True)
    )
    if benzer_qs.exists():
        mukerrer = True
        risk += 35
        notlar.append(f"Benzer/mükerrer ilan tespit edildi (İlan #{benzer_qs.first().id}).")

    # Kopyalanmış fotoğraf (SHA-256 hash) tespiti
    hashler = [h for h in (foto_hash_listesi or []) if h]
    if ilan.foto_hash and ilan.foto_hash not in hashler:
        hashler.append(ilan.foto_hash)
    if hashler:
        kopya_kapak = Ilan.objects.exclude(pk=ilan.pk).filter(foto_hash__in=hashler).first()
        kopya_galeri = IlanFotograf.objects.exclude(ilan_id=ilan.pk).filter(foto_hash__in=hashler).first()
        if kopya_kapak or kopya_galeri:
            mukerrer = True
            risk += 40
            ref_id = kopya_kapak.id if kopya_kapak else kopya_galeri.ilan_id
            notlar.append(f"Kopyalanmış fotoğraf tespit edildi (İlan #{ref_id} ile birebir aynı görsel).")

    ilan.risk_skoru = min(100, risk)
    ilan.mukerrer_uyari = mukerrer
    ilan.risk_notlari = " | ".join(notlar) if notlar else "Otomatik taramada risk bulgusuna rastlanmadı."
    return ilan.risk_skoru, ilan.mukerrer_uyari, ilan.risk_notlari


def tam_onayli_ogrenci_mi(user):
    """
    Katı güvenlik kapısı: Kullanıcı yönetici değilse, ilan detaylarını, açık sokak konumunu,
    soru-cevapları, özel mesajlaşmayı ve ilan vermeyi kullanabilmesi için HEM Güncel Öğrenci
    Belgesi HEM DE Adli Sicil Belgesi onaylı olmalıdır.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_staff or user.is_superuser:
        return True
    try:
        ogrenci_ok = bool(user.ogrenci_belgesi.onay_durumu)
    except Exception:
        ogrenci_ok = False
    try:
        sicil_ok = bool(user.sicilbelgesi.onay_durumu)
    except Exception:
        sicil_ok = False
    return ogrenci_ok and sicil_ok


# ==============================================================================
# 6. MESAJLAŞMA & SORU-CEVAP: DIŞ İLETİŞİM / BYPASS FİLTRESİ, SPAM & KAPORA KALKANI
# ==============================================================================
ODEME_UYARI_DESENLERI = (
    r'\bkapora\b', r'\biban\b', r'\btr\s*\d{2}\s*\d{4}', r'\bön\s*ödeme\b',
    r'\bon\s*odeme\b', r'\bhavale\b', r'\beft\b', r'\bpapara\b',
    r'\bhesap\s*no\b', r'\bpeşinat\b', r'\bpesinat\b', r'\bpara\s*gönder\b',
)

# Telefon numarası, mail, sosyal medya, harici uygulama, link ve IBAN (sıfır taviz anti-bypass)
DIS_ILETISIM_PLATFORM_DESENLERI = (
    # WhatsApp / Telegram / Instagram / Sosyal Medya / Harici Uygulamalar
    r'\bwhat[\s.\-_]*s[\s.\-_]*a+p+\b',
    r'\bwat[\s.\-_]*s[\s.\-_]*a+p+\b',
    r'\bvatsap\b',
    r'\bwp(?:[a-zçğıöşü\']*)?\b',
    r'\bw[\s.\-_]+p\b',
    r'\binsta(?:g|gram)?[a-zçğıöşü\']*\b',
    r'\bi[\s.\-_]*n[\s.\-_]*s[\s.\-_]*t[\s.\-_]*a\b',
    r'\big(?:\s*[:=]|\s+(?:hesab|ad|ver|at|ne|nedir|yaz|ekle|var|mı|mi|kaç|kac))',
    r'\btelegram[a-zçğıöşü\']*\b',
    r'\btg(?:\s*[:=]|\s+(?:hesab|ad|ver|at|ne|yaz|ekle|gel))',
    r'\bsnap(?:chat)?[a-zçğıöşü\']*\b',
    r'\bdiscord[a-zçğıöşü\']*\b',
    r'\btiktok[a-zçğıöşü\']*\b',
    r'\bfacebook[a-zçğıöşü\']*\b',
    r'\bmessenger[a-zçğıöşü\']*\b',
    r'\btwitter[a-zçğıöşü\']*\b',
    r'\blinkedin[a-zçğıöşü\']*\b',
    r'\bsignal\b',
    r'\bviber\b',
    r'\bskype\b',
    r'\bfacetime\b',
    r'\bimessage\b',
    r'\bsms(?:\s+at|\s+yaz|\s+gönder|\s+gonder)?\b',
    # E-posta / Mail / Sağlayıcılar & Uzantılar (İsmail gibi isimleri engellememek için \b ile başlar)
    r'\b(?:e[\s.\-_]*)?mail[a-zçğıöşü\']*\b',
    r'\be[\s.\-_]*posta[a-zçğıöşü\']*\b',
    r'\bgmail[a-zçğıöşü\']*\b',
    r'\bhotmail[a-zçğıöşü\']*\b',
    r'\boutlook[a-zçğıöşü\']*\b',
    r'\bicloud[a-zçğıöşü\']*\b',
    r'\byahoo[a-zçğıöşü\']*\b',
    r'\byandex[a-zçğıöşü\']*\b',
    r'\b(?:et|at)\s+(?:gmail|hotmail|outlook|samsun|omu)\b',
    r'\b[a-z0-9._%+\-]+\s*(?:@|\(at\)|\[at\])\s*[a-z0-9.\-]+\b',
    r'\.(?:com|net|org|edu|gov|tr|me|io|co)\b',
    r'\bnokta\s*(?:com|net|edu|tr)\b',
    # Harici linkler & @kullanıcıadı etiketleri
    r'\bwa\.me\b',
    r'\bt\.me\b',
    r'\bx\.com\b',
    r'https?://',
    r'\bwww\.[a-z0-9\-]+',
    r'(?:^|\s)@[a-z0-9._]{2,30}\b',
)

DIS_ILETISIM_ISTEME_DESENLERI = (
    # Numara / Telefon / Cep / GSM geçerek isteme, paylaşma veya ima etme
    r'\bnumara(?:n|nı|ni|na|m|mı|mi|ma|sını|sini|yı|yi|lar)?[a-zçğıöşü\']*\b',
    r'\b(?:tel|telefon|cep|gsm)(?:in|ini|un|unu|im|imi|um|umu|dan|den|la|le|no|numara)[a-zçğıöşü\']*\b',
    r'\b(?:tel|telefon|cep|gsm)\b(?:\s+[a-zçğıöşü]+){0,3}\s+(?:ver|at|yaz|paylaş|paylas|gönder|gonder|bırak|birak|alabilir|alayım|alayim|yolla|söyle|soyle|kaç|kac|ne|nedir|no|numara|konuş|konus|ara)[a-zçğıöşü]*',
    r'\btel\s*no\b',
    r'\b(?:beni\s+ara|ara\s+beni|arayayım|arayayim|arayabilir\s+miyim|çaldır|caldir|çağrı\s+at|cagri\s+at)\b',
    r'\b(?:sosyal\s*medya|dışarıdan|disaridan|site\s*dışı|site\s*disi|buradan\s*değil|buradan\s*degil|özelden\s*yaz|ozelden\s*yaz)\b',
    r'\b(?:hesabın|hesabin|kullanıcı\s*adın|kullanici\s*adin)[a-zçğıöşü]*\s*(?:ne|nedir|ver|at|yaz|söyle|soyle|paylaş|paylas)[a-zçğıöşü]*',
)

RAKAM_KELIMELERI = {
    'sıfır', 'sifir', 'bir', 'iki', 'üç', 'uc', 'dört', 'dort',
    'beş', 'bes', 'altı', 'alti', 'yedi', 'sekiz', 'dokuz',
}


def dis_iletisim_ihlali_tespit_et(icerik):
    """
    Sohbet (DM) ve Soru-Cevap alanlarında telefon numarası, yazıyla kodlanmış numara,
    WhatsApp/Instagram/Telegram, e-posta, harici bağlantı veya IBAN paylaşımını/istenmesini tespit eder.
    Dönüş: (ihlal_var: bool, engel_mesaji: str)
    """
    temiz = (icerik or '').strip()
    if not temiz:
        return False, ""

    norm = _normalize_tr(temiz)
    sade = norm.translate(str.maketrans('ışğüöç', 'isguoc'))

    # 1) Ham IBAN paylaşımı (TR + 24 hane)
    iban_aday = re.sub(r'[\s\-_.]', '', sade)
    if re.search(r'tr\d{24}', iban_aday):
        return True, (
            "🛡️ Güvenliğiniz için sohbet üzerinden IBAN paylaşımı engellenmiştir. "
            "Evi bizzat görmeden ve sözleşme yapmadan kesinlikle ön ödeme/kapora göndermeyin."
        )

    # 2) Telefon numarası (05xx, +905xx, 5xx..., boşluklu/noktalı/tireli rakam dizileri)
    rakam_bloklari = re.findall(r'(?:\+?\d[\s.\-_/()]*){7,}', temiz)
    for blok in rakam_bloklari:
        sadece_rakam = re.sub(r'\D', '', blok)
        # 10-12 haneli TR cep/sabit no veya 7+ ardışık numara (fiyat/oda gibi 4-5 hane hariç)
        if (
            (len(sadece_rakam) >= 10 and (sadece_rakam.startswith(('05', '905', '5', '02', '03', '04', '08'))))
            or len(sadece_rakam) >= 10
        ):
            return True, (
                "🛡️ Güvenliğiniz için sohbet üzerinden telefon numarası paylaşmak engellenmiştir. "
                "Tüm görüşmelerinizi KampüsEvim güvencesiyle platform içinden sürdürün."
            )

    # Metnin tamamında parçalara bölünmüş 10+ rakam (örn: "0 5 3 2 ... 4 5 6 7")
    tum_rakamlar = re.sub(r'\D', '', temiz)
    if len(tum_rakamlar) >= 10 and ('05' in tum_rakamlar or tum_rakamlar.startswith(('5', '905', '0362'))):
        return True, (
            "🛡️ Güvenliğiniz için telefon numarasını bölerek paylaşmak engellenmiştir. "
            "Lütfen iletişiminizi KampüsEvim sohbet ekranından sürdürün."
        )

    # 3) Yazıyla telefon numarası gizleme ("sıfır beş üç iki...")
    kelimeler = re.findall(r'[a-zçğıöşü]+', norm)
    rakam_kelime_sayisi = sum(1 for k in kelimeler if k in RAKAM_KELIMELERI)
    if rakam_kelime_sayisi >= 5:
        return True, (
            "🛡️ Güvenliğiniz için yazıyla telefon numarası paylaşmak engellenmiştir. "
            "Lütfen görüşmelerinizi KampüsEvim platformu içinden devam ettirin."
        )

    # 4) WhatsApp / Instagram / Telegram / E-posta / Harici link / @handle (boşlukla gizlenenler dahil)
    bosluksuz = re.sub(r'[\s.\-_]+', '', sade)
    gizli_platformlar = (
        'whatsapp', 'watsap', 'vatsap', 'instagram', 'telegram', 'snapchat',
        'discord', 'tiktok', 'facebook', 'linkedin', 'gmail', 'hotmail',
        'outlook', 'icloud', 'eposta', 'facetime', 'imessage',
    )
    if any(p in bosluksuz for p in gizli_platformlar):
        return True, (
            "🛡️ Güvenliğiniz için telefon, e-posta, WhatsApp, Instagram veya herhangi bir dış iletişim "
            "kanalı paylaşmak/istemek kesinlikle engellenmiştir. Tüm görüşmelerinizi yalnızca KampüsEvim "
            "sohbet ekranından güvenle sürdürebilirsiniz."
        )

    for desen in DIS_ILETISIM_PLATFORM_DESENLERI:
        if re.search(desen, norm) or re.search(desen, sade):
            return True, (
                "🛡️ Güvenliğiniz için telefon, e-posta, WhatsApp, Instagram veya herhangi bir dış iletişim "
                "kanalı paylaşmak/istemek kesinlikle engellenmiştir. Tüm görüşmelerinizi yalnızca KampüsEvim "
                "sohbet ekranından güvenle sürdürebilirsiniz."
            )

    # 5) Karşı taraftan numara / dış iletişim isteme
    for desen in DIS_ILETISIM_ISTEME_DESENLERI:
        if re.search(desen, norm) or re.search(desen, sade):
            return True, (
                "🛡️ Güvenliğiniz için diğer öğrencilerden telefon numarası veya harici sosyal medya "
                "hesabı istemek engellenmiştir. KampüsEvim üzerinden güvenle yazışabilirsiniz."
            )

    return False, ""


def mesaj_guvenlik_kontrolu(gonderen, alici, icerik):
    """
    1) Engelleme kontrolü
    2) Spam hız/tekrar kontrolü
    3) Dış iletişim / telefon / sosyal medya / IBAN engelleme (Anti-Bypass)
    4) Kapora / şüpheli ödeme uyarısı tespiti
    Dönüş: (izin_var: bool, engel_mesaji: str, supheli_odeme: bool)
    """
    from .models import Engelleme, Mesaj

    if Engelleme.objects.filter(
        Q(engelleyen=alici, engellenen=gonderen) | Q(engelleyen=gonderen, engellenen=alici)
    ).exists():
        return False, "🚫 Engelleme nedeniyle bu kullanıcıyla mesajlaşma kapalıdır.", False

    simdi = timezone.now()
    son_dk = Mesaj.objects.filter(gonderen=gonderen, tarih__gte=simdi - timedelta(seconds=60))
    if son_dk.count() >= 10:
        return False, "⚠️ Spam koruması: 1 dakika içinde en fazla 10 mesaj gönderebilirsiniz.", False

    temiz = (icerik or '').strip()
    if len(temiz) > 3:
        son_uc = list(Mesaj.objects.filter(gonderen=gonderen, alici=alici).order_by('-tarih').values_list('icerik', flat=True)[:2])
        if len(son_uc) == 2 and all(m.strip().lower() == temiz.lower() for m in son_uc):
            return False, "⚠️ Aynı mesajı art arda tekrar gönderemezsiniz (Spam koruması).", False

    # Dış iletişim / numara / sosyal medya / IBAN engeli (siteyi aradan çıkarma koruması)
    ihlal_var, engel_msj = dis_iletisim_ihlali_tespit_et(temiz)
    if ihlal_var:
        return False, engel_msj, False

    norm = _normalize_tr(temiz)
    supheli_odeme = any(re.search(p, norm) for p in ODEME_UYARI_DESENLERI)
    return True, "", supheli_odeme
