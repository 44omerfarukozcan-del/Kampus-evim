"""
KampüsEvim — Apple App Store (iOS) Resmi İkon, Splash ve 6.7" iPhone Ekran Görüntüsü Üreticisi

Üretilen Dosyalar:
  1) ios_app/ios/App/App/Assets.xcassets/AppIcon.appiconset/AppIcon-512@2x.png (1024x1024 RGB, şeffaflıksız)
  2) ios_app/ios/App/App/Assets.xcassets/Splash.imageset/splash-2732x2732*.png  (2732x2732 RGB)
  3) appstore_paket/01_app_icon_1024x1024.png                                    (1024x1024 RGB)
  4) appstore_paket/iphone67_01_ana_sayfa.png                                   (1290x2796 RGB — 6.7" iPhone)
  5) appstore_paket/iphone67_02_harita.png                                      (1290x2796 RGB — 6.7" iPhone)
  6) appstore_paket/iphone67_03_guvenlik.png                                    (1290x2796 RGB — 6.7" iPhone)
  7) appstore_paket/iphone67_04_kampus_ai.png                                   (1290x2796 RGB — 6.7" iPhone)
  8) appstore_paket/APP_STORE_METINLERI.txt                                     (App Store Connect hazır metinler)
"""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJE_DIZIN = Path(__file__).resolve().parent
CIKTI_DIZIN = PROJE_DIZIN / "appstore_paket"
IOS_ASSETS = PROJE_DIZIN / "ios_app" / "ios" / "App" / "App" / "Assets.xcassets"

SHOT_DIZIN = Path(
    r"C:\Users\44ome\.gemini\antigravity\brain\a141060b-4c94-46c6-af81-a245abeb84aa"
    r"\browser_sandbox\screenshots"
)
MOBIL_HOME_SHOT = SHOT_DIZIN / "step_12_shot_1_mobile_01_home.png"
MOBIL_MAP_SHOT = SHOT_DIZIN / "step_17_shot_1_mobile_02_map.png"
MOBIL_REG_SHOT = SHOT_DIZIN / "step_21_shot_1_mobile_03_register.png"
MOBIL_AI_SHOT = SHOT_DIZIN / "step_29_shot_1_mobile_04_ai_v3.png"


def font_bul(boyut, kalin=False):
    adaylar = (
        [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
        if kalin
        else [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for yol in adaylar:
        if Path(yol).exists():
            return ImageFont.truetype(yol, boyut)
    return ImageFont.load_default()


def gradyan_rgb(w, h, ust, alt):
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(ust[0] + (alt[0] - ust[0]) * t)
        g = int(ust[1] + (alt[1] - ust[1]) * t)
        b = int(ust[2] + (alt[2] - ust[2]) * t)
        d.line((0, y, w, y), fill=(r, g, b))
    return im


def yuksek_cozunurluklu_ikon_ciz(boyut=1024):
    """2x süper-örnekleme ile Apple şartlarına uygun (şeffaflıksız RGB) 1024x1024 ikon çizer."""
    S = boyut * 2
    im = gradyan_rgb(S, S, (7, 21, 56), (29, 78, 216))
    d = ImageDraw.Draw(im)

    # Dış altın çerçeve (iOS ikon maskesinde zarif görünüm)
    pad = int(S * 0.11)
    d.rounded_rectangle(
        (pad, pad, S - pad, S - pad),
        radius=int(S * 0.18),
        outline=(250, 190, 15),
        width=int(S * 0.028),
    )

    # Altın çatı (üçgen)
    d.polygon(
        [
            (S * 0.50, S * 0.22),
            (S * 0.21, S * 0.50),
            (S * 0.79, S * 0.50),
        ],
        fill=(250, 190, 15),
    )

    # Beyaz ev gövdesi
    d.rounded_rectangle(
        (int(S * 0.28), int(S * 0.47), int(S * 0.72), int(S * 0.78)),
        radius=int(S * 0.036),
        fill=(255, 255, 255),
    )

    # Sol & sağ sıcak altın pencereler
    d.rounded_rectangle(
        (int(S * 0.32), int(S * 0.55), int(S * 0.395), int(S * 0.625)),
        radius=int(S * 0.015),
        fill=(245, 158, 11),
    )
    d.rounded_rectangle(
        (int(S * 0.605), int(S * 0.55), int(S * 0.68), int(S * 0.625)),
        radius=int(S * 0.015),
        fill=(245, 158, 11),
    )

    # Lacivert kapı
    d.rounded_rectangle(
        (int(S * 0.435), int(S * 0.60), int(S * 0.565), int(S * 0.79)),
        radius=int(S * 0.025),
        fill=(11, 29, 68),
    )

    return im.resize((boyut, boyut), Image.Resampling.LANCZOS).convert("RGB")


def ikonlari_uret():
    ikon = yuksek_cozunurluklu_ikon_ciz(1024)
    paket_hedef = CIKTI_DIZIN / "01_app_icon_1024x1024.png"
    ikon.save(paket_hedef, "PNG")

    xc_hedef = IOS_ASSETS / "AppIcon.appiconset" / "AppIcon-512@2x.png"
    xc_hedef.parent.mkdir(parents=True, exist_ok=True)
    ikon.save(xc_hedef, "PNG")
    return paket_hedef, xc_hedef, ikon


def splash_uret(ikon_1024):
    W, H = 2732, 2732
    tuval = gradyan_rgb(W, H, (9, 23, 56), (17, 46, 110))
    d = ImageDraw.Draw(tuval)

    # Ortada yuvarlatılmış ikon amblemi
    amblem_boyut = 420
    amblem = ikon_1024.resize((amblem_boyut, amblem_boyut), Image.Resampling.LANCZOS)
    mask = Image.new("L", (amblem_boyut, amblem_boyut), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, amblem_boyut - 1, amblem_boyut - 1), radius=96, fill=255
    )
    ax = (W - amblem_boyut) // 2
    ay = int(H * 0.36)
    tuval.paste(amblem, (ax, ay), mask)

    # Marka adı
    f_marka = font_bul(136, True)
    t1, t2 = "Kampüs", "Evim"
    w1 = d.textbbox((0, 0), t1, font=f_marka)[2]
    w2 = d.textbbox((0, 0), t2, font=f_marka)[2]
    bx = (W - (w1 + w2)) // 2
    by = ay + amblem_boyut + 68
    d.text((bx, by), t1, font=f_marka, fill=(255, 255, 255))
    d.text((bx + w1, by), t2, font=f_marka, fill=(251, 191, 36))

    # Alt slogan
    f_alt = font_bul(48, False)
    alt = "Samsun Öğrenci Ev & Oda Arkadaşı Platformu"
    ab = d.textbbox((0, 0), alt, font=f_alt)
    d.text(((W - (ab[2] - ab[0])) // 2, by + 165), alt, font=f_alt, fill=(203, 213, 225))

    splash_dir = IOS_ASSETS / "Splash.imageset"
    splash_dir.mkdir(parents=True, exist_ok=True)
    dosyalar = []
    for ad in ("splash-2732x2732.png", "splash-2732x2732-1.png", "splash-2732x2732-2.png"):
        hedef = splash_dir / ad
        tuval.save(hedef, "PNG")
        dosyalar.append(hedef)
    return dosyalar


def iphone67_ekran_uret(dosya_adi, ust_etiket, baslik1, baslik2, alt_metin, shot_yol):
    """App Store Connect 6.7 inç iPhone (1290 x 2796 px, pure RGB) ekran görüntüsü üretir."""
    W, H = 1290, 2796
    tuval = gradyan_rgb(W, H, (9, 23, 56), (22, 55, 128)).convert("RGBA")
    d = ImageDraw.Draw(tuval)

    # Üst vurgu şeridi
    d.rectangle((0, 0, W // 2, 16), fill=(56, 189, 248, 255))
    d.rectangle((W // 2, 0, W, 16), fill=(245, 158, 11, 255))

    # Üst etiket hapı
    f_et = font_bul(36, True)
    bb = d.textbbox((0, 0), ust_etiket, font=f_et)
    ew = (bb[2] - bb[0]) + 76
    ex = (W - ew) // 2
    d.rounded_rectangle((ex, 112, ex + ew, 188), radius=38, fill=(251, 191, 36, 255))
    d.text((ex + 38, 128), ust_etiket, font=f_et, fill=(11, 29, 68))

    # 2 Satır Ana Başlık
    f_b = font_bul(92, True)
    for idx, sat in enumerate((baslik1, baslik2)):
        sb = d.textbbox((0, 0), sat, font=f_b)
        d.text(
            ((W - (sb[2] - sb[0])) // 2, 238 + idx * 112),
            sat,
            font=f_b,
            fill=(255, 255, 255) if idx == 0 else (251, 191, 36),
        )

    # Alt açıklama
    f_alt = font_bul(42, False)
    ab = d.textbbox((0, 0), alt_metin, font=f_alt)
    d.text(((W - (ab[2] - ab[0])) // 2, 490), alt_metin, font=f_alt, fill=(203, 213, 225))

    # iPhone 15/16 Pro Max çerçevesi
    px, py, pw, ph = 115, 610, 1060, 2080
    golge = Image.new("RGBA", (pw + 100, ph + 100), (0, 0, 0, 0))
    ImageDraw.Draw(golge).rounded_rectangle(
        (50, 50, pw + 50, ph + 50), radius=104, fill=(2, 6, 23, 190)
    )
    golge = golge.filter(ImageFilter.GaussianBlur(32))
    tuval.alpha_composite(golge, (px - 50, py - 26))

    d = ImageDraw.Draw(tuval)
    d.rounded_rectangle(
        (px, py, px + pw, py + ph),
        radius=100,
        fill=(15, 23, 42, 255),
        outline=(148, 163, 184, 220),
        width=9,
    )

    sw, sh = pw - 52, ph - 52
    shot_path = Path(shot_yol)
    if shot_path.exists():
        im = Image.open(shot_path).convert("RGB")
        # Windows tarayıcı sağ kaydırma çubuğunu (17px) temizle
        if im.width >= 360:
            im = im.crop((0, 0, im.width - 17, im.height))
        # Üstte iOS Dynamic Island için güvenli lacivert durum çubuğu alanı bırak
        status_h = 96
        ic_h = sh - status_h
        ekran_tuval = Image.new("RGB", (sw, sh), (9, 23, 56))

        hedef_oran = sw / ic_h
        mevcut_oran = im.width / im.height
        if mevcut_oran > hedef_oran:
            yw = int(im.height * hedef_oran)
            sol = (im.width - yw) // 2
            im = im.crop((sol, 0, sol + yw, im.height))
        else:
            yh = int(im.width / hedef_oran)
            im = im.crop((0, 0, im.width, min(im.height, yh)))
        im = im.resize((sw, ic_h), Image.Resampling.LANCZOS)
        ekran_tuval.paste(im, (0, status_h))

        # Durum çubuğu saat & pil sade göstergesi
        sd = ImageDraw.Draw(ekran_tuval)
        sd.text((64, 30), "9:41", font=font_bul(34, True), fill=(255, 255, 255))
        sd.rounded_rectangle((sw - 126, 36, sw - 64, 66), radius=8, outline=(255, 255, 255), width=3)
        sd.rounded_rectangle((sw - 120, 42, sw - 74, 60), radius=4, fill=(255, 255, 255))

        mask = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=76, fill=255)
        tuval.paste(ekran_tuval, (px + 26, py + 26), mask)

    # Dynamic Island (durum çubuğu içinde temizce konumlanır)
    d.rounded_rectangle(
        (W // 2 - 125, py + 48, W // 2 + 125, py + 94),
        radius=23,
        fill=(6, 10, 18, 255),
    )

    hedef = CIKTI_DIZIN / dosya_adi
    tuval.convert("RGB").save(hedef, "PNG")
    return hedef


def metin_dosyasi_uret():
    metin = """====================================================================
KAMPÜSEVİM — APPLE APP STORE CONNECT HAZIR KOPYALA-YAPIŞTIR PAKETİ
====================================================================

1) BUNDLE ID (Apple Developer -> Identifiers):
com.kampusevim.ios

2) UYGULAMA ADI (Name — en fazla 30 karakter):
KampüsEvim

3) ALT BAŞLIK (Subtitle — en fazla 30 karakter):
Öğrenci Ev & Oda Arkadaşı

4) TANITIM METNİ (Promotional Text — en fazla 170 karakter):
Samsun üniversite öğrencilerine özel .edu.tr ve e-Devlet doğrulamalı güvenli ev ve oda arkadaşı platformu. Yapay zekâ destekli akıllı arama ve harita!

5) ANAHTAR KELİMELER (Keywords — en fazla 100 karakter, virgülle ayrılmış):
öğrenci evi,ev arkadaşı,oda arkadaşı,samsun,atakum,omü,samsun üniversitesi,kiralık oda,kampüs,yurt

6) AÇIKLAMA (Description):
KampüsEvim, Samsun'daki üniversite öğrencilerinin (Samsun Üniversitesi ve Ondokuz Mayıs Üniversitesi) güvenle ev veya oda arkadaşı bulması için geliştirilen öğrenci odaklı barınma platformudur.

NEDEN KAMPÜSEVİM?
• Yalnızca Doğrulanmış Öğrenciler: Üyelik için .edu.tr kurumsal e-posta adresi, güncel e-Devlet Öğrenci Belgesi (PDF) ve e-Devlet Adli Sicil Kaydı (PDF) zorunludur.
• Yapay Zekâ Belge Doğrulaması: Yüklenen resmi e-Devlet belgeleri saniyeler içinde incelenir; belirsiz belgeler yönetici onay sürecinden geçer.
• Üst Düzey Gizlilik & Şifreleme: Yüklenen belgeler ve hassas kişisel bilgiler diskte AES şifrelemesiyle korunur; açık sokak/site adresi, tam harita pini ve ilan sahibi bilgileri yalnızca çift belgesi onaylı öğrencilere açılır.
• İnteraktif Samsun Haritası: Atakum, İlkadım, Canik ve Ballıca çevresindeki tüm ilanları kampüslere yakınlığına ve bütçene göre haritada incele, tek tıkla yol tarifi al.
• 7/24 KampüsAI Asistanı: "10.000 TL altı eşyalı ilanlar" gibi doğal cümlelerle sor; yapay zekâ canlı ilanları filtreleyip yaşam tarzına göre % uyum skoruyla önersin.
• Güvenli Site İçi Mesajlaşma & Şikayet Sistemi: Telefon/IBAN/dış iletişim paylaşımına ve kapora dolandırıcılığına karşı anlık güvenlik filtresi, tek tıkla kullanıcı engelleme ve ilan bildirme özelliği.
• %100 Ücretsiz & KVKK Uyumlu: Uygulama içindeki "Hesabımı Kalıcı Olarak Sil" ekranından tüm verilerini ve belgelerini dilediğin an tek tıkla silebilirsin.

7) URL'LER & KATEGORİ:
- Birincil Kategori (Primary Category): Lifestyle (Yaşam Tarzı)
- İkincil Kategori (Secondary Category): Education (Eğitim)
- Destek URL (Support URL): https://xn--kampsevim-t9a.com/yardim/
- Pazarlama URL (Marketing URL): https://xn--kampsevim-t9a.com
- Gizlilik Politikası URL (Privacy Policy URL): https://xn--kampsevim-t9a.com/gizlilik-politikasi/
- Telif Hakkı (Copyright): 2026 KampüsEvim
- Yaş Sınırı (Age Rating): 17+ veya 12+ (Kullanıcı içerikleri ve mesajlaşma nedeniyle anketi doldurun; 18+ üniversite öğrencileri hedeflenir)
- Fiyat: Ücretsiz (Free)

8) APP REVIEW BİLGİLERİ (App Store Review Information -> Sign-in Required):
- Sign-in Required: İŞARETLE (Evet)
- User Name: googleplaytest
- Password: KampusTest2026#

- Review Notes (İngilizce — Apple inceleme ekibi için kopyalayıp yapıştırın):
Hello Apple Review Team,
KampüsEvim is a verified student housing and roommate-matching platform exclusively for university students in Samsun, Turkey (Samsun University & Ondokuz Mayıs University).

1. Demo Account: Because new registrations require a valid Turkish university .edu.tr email plus official e-Devlet Student Certificate and Criminal Record PDFs, please use our pre-verified demo student account above (googleplaytest / KampusTest2026#) to inspect full listing addresses, interactive maps, compatibility scores, messaging, AI search, and native iOS sharing.
2. UGC Safety (Guideline 1.2): Users can report listings/messages, block abusive users, and all chats are protected by an automated real-time anti-scam and anti-off-platform contact filter.
3. Account Deletion (Guideline 5.1.1(v)): Users can permanently delete their account and all associated encrypted documents/photos directly inside the app via Profile -> "Hesabımı Sil" (/hesap-sil/).
4. Native iOS Features: Includes native iOS Share Sheet (on every listing detail page), native Haptic Feedback, native Status Bar & Splash Screen integration, and a branded offline fallback screen.

====================================================================
"""
    hedef = CIKTI_DIZIN / "APP_STORE_METINLERI.txt"
    hedef.write_text(metin, encoding="utf-8")
    return hedef


def main():
    CIKTI_DIZIN.mkdir(parents=True, exist_ok=True)
    print("🍎 Apple App Store iOS ikon, splash ve 6.7\" ekran görüntüleri üretiliyor...")
    paket_ikon, xc_ikon, ikon_im = ikonlari_uret()
    print(f"  ✅ İkon (RGB, şeffaflıksız): {paket_ikon} | {xc_ikon}")

    splash_dosyalari = splash_uret(ikon_im)
    print(f"  ✅ Splash ({len(splash_dosyalari)} dosya): {splash_dosyalari[0].parent}")

    ekranlar = [
        (
            "iphone67_01_ana_sayfa.png",
            "KAMPÜSEVİM • SAMSUN",
            "Güvenli Öğrenci",
            "Ev Arkadaşını Bul",
            "Samsun Üniversitesi & OMÜ öğrencilerine özel",
            MOBIL_HOME_SHOT,
        ),
        (
            "iphone67_02_harita.png",
            "TAM KONUM HARİTASI",
            "Atakum, İlkadım,",
            "Canik & Ballıca",
            "Kampüslere yakın tüm ilanları haritada keşfet",
            MOBIL_MAP_SHOT,
        ),
        (
            "iphone67_03_guvenlik.png",
            "ÜST DÜZEY GÜVENLİK",
            "Zorunlu .edu.tr +",
            "Çift e-Devlet PDF",
            "Şifreli Öğrenci Belgesi ve Adli Sicil doğrulaması",
            MOBIL_REG_SHOT,
        ),
        (
            "iphone67_04_kampus_ai.png",
            "7/24 YAPAY ZEKÂ",
            "Gemini Destekli",
            "KampüsAI Asistan",
            "Bütçene ve yaşam tarzına göre akıllı filtreleme",
            MOBIL_AI_SHOT,
        ),
    ]
    for ad, et, b1, b2, alt, shot in ekranlar:
        yol = iphone67_ekran_uret(ad, et, b1, b2, alt, shot)
        print(f"  ✅ Ekran (1290x2796 RGB): {yol}")

    metin_yol = metin_dosyasi_uret()
    print(f"  ✅ Metin paketi: {metin_yol}")
    print("\n🎉 TÜM APPLE APP STORE DOSYALARI HAZIR!")


if __name__ == "__main__":
    main()
