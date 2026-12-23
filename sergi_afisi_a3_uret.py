"""
KampüsEvim — Samsun Üniversitesi TBMYO Bilişim Sergisi 2026
Baskıya Hazır 300 DPI A3 Dikey Sergi Afişi Üreticisi (PNG + PDF)

Özellikler:
- Tam A3 Dikey Baskı Boyutu: 297 x 420 mm @ 300 DPI (3508 x 4961 px)
- Resmi Samsun Üniversitesi ve TBMYO logoları (şablondan otomatik kesim)
- Gerçek KampüsEvim masaüstü & harita ekran görüntüleri (MacBook + iPhone mockup)
- Gerçek taranabilir QR Kod (https://xn--kampsevim-t9a.com -> kampüsevim.com)
- Danışman Hoca (Furkan Durmuş) ve Bilişim Sergisi kurallarına %100 uyumlu yerleşim:
    * Ortada proje açıklaması, problem/çözüm ve teknolojiler
    * Alt kısımda BÜYÜK puntoyla Ad Soyad (ÖMER FARUK ÖZCAN)
    * Hemen altında daha küçük puntoyla Proje Adı (Proje: KampüsEvim)
    * Danışman Hoca (Furkan Durmuş) ve Gerçek QR Kod

Çıktılar:
- KampusEvim_Bilism_Sergisi_A3.png (300 DPI Yüksek Çözünürlük PNG)
- KampusEvim_Bilism_Sergisi_A3.pdf (300 DPI Matbaa / Baskı PDF)
"""

import subprocess
import sys
from pathlib import Path


def _paket_garanti(modul_adi, pip_adi=None):
    try:
        __import__(modul_adi)
    except ImportError:
        print(f"📦 {pip_adi or modul_adi} kuruluyor...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pip_adi or modul_adi])


_paket_garanti("PIL", "Pillow")
_paket_garanti("qrcode", "qrcode[pil]")

import qrcode
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# A3 Dikey @ 300 DPI (297mm x 420mm)
W, H = 3508, 4961

PROJE_DIZIN = Path(__file__).resolve().parent
BRAIN_DIZIN = Path(r"C:\Users\44ome\.gemini\antigravity\brain\b08b57d3-5db9-43c0-aa27-7dd3a948485b")
SHOT_DIZIN = Path(r"C:\Users\44ome\.gemini\antigravity\brain\9c36325c-0a96-4fab-8d74-091195e8e53d\browser_sandbox\screenshots")

SABLON_GORSEL = BRAIN_DIZIN / ".user_uploaded" / "media_1797606560826_7c60615a.jpg"
UPLOAD_DIZIN = BRAIN_DIZIN / ".user_uploaded"
LOGO_SU_HD = UPLOAD_DIZIN / "media_1797607822833_7362eea6.png"
LOGO_TBMYO_HD = UPLOAD_DIZIN / "media_1797607837525_e6d1e255.png"
LOGO_BT_HD = UPLOAD_DIZIN / "media_1797607814533_d1fa61c5.png"
HERO_BG_GORSEL = BRAIN_DIZIN / "kampusevim_hero_bg_1797606757993.jpg"
LAPTOP_SHOT = SHOT_DIZIN / "step_4_shot_1.png"
TELEFON_SHOT = SHOT_DIZIN / "step_28.png"


def font_bul(boyut, kalin=False):
    adaylar = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
        ]
        if kalin
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
        ]
    )
    for yol in adaylar:
        if Path(yol).exists():
            return ImageFont.truetype(yol, boyut)
    return ImageFont.load_default()


def metin_sar(draw, metin, font, max_w):
    kelimeler = metin.split()
    satirlar = []
    mevcut = ""
    for k in kelimeler:
        aday = f"{mevcut} {k}".strip()
        bbox = draw.textbbox((0, 0), aday, font=font)
        if (bbox[2] - bbox[0]) <= max_w or not mevcut:
            mevcut = aday
        else:
            satirlar.append(mevcut)
            mevcut = k
    if mevcut:
        satirlar.append(mevcut)
    return satirlar


def dairesel_logo_kirp(sablon_img, x1_r, y1_r, x2_r, y2_r, hedef_boyut):
    """Şablon görseldeki belirli bölgeden renkli logoyu otomatik sınırlayıp beyaz rozet içinde döndürür."""
    sw, sh = sablon_img.size
    bolge = sablon_img.crop((int(sw * x1_r), int(sh * y1_r), int(sw * x2_r), int(sh * y2_r))).convert("RGB")
    bw, bh = bolge.size
    px = bolge.load()

    # Renkli logo piksellerinin bounding box'ını bul (açık gri şablon zeminini yoksay)
    min_x, min_y, max_x, max_y = bw, bh, 0, 0
    for y in range(bh):
        for x in range(bw):
            r, g, b = px[x, y]
            doygunluk = max(r, g, b) - min(r, g, b)
            if doygunluk > 22 or (r < 175 and g < 175 and b < 175):
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y

    if max_x <= min_x or max_y <= min_y:
        kirpik = bolge
    else:
        pad = 3
        kirpik = bolge.crop((
            max(0, min_x - pad),
            max(0, min_y - pad),
            min(bw, max_x + pad),
            min(bh, max_y + pad),
        ))

    # Kare beyaz rozet içine büyük ve keskin şekilde oturt + dairesel maske
    rozet = Image.new("RGBA", (hedef_boyut, hedef_boyut), (255, 255, 255, 0))
    maske = Image.new("L", (hedef_boyut, hedef_boyut), 0)
    md = ImageDraw.Draw(maske)
    md.ellipse((0, 0, hedef_boyut - 1, hedef_boyut - 1), fill=255)

    ic = Image.new("RGBA", (hedef_boyut, hedef_boyut), (255, 255, 255, 255))
    ic_alan = int(hedef_boyut * 0.90)
    kirpik = kirpik.resize((ic_alan, int(ic_alan * kirpik.height / max(1, kirpik.width))), Image.Resampling.LANCZOS)
    if kirpik.height > ic_alan:
        kirpik = kirpik.resize((int(ic_alan * kirpik.width / max(1, kirpik.height)), ic_alan), Image.Resampling.LANCZOS)
    ox = (hedef_boyut - kirpik.width) // 2
    oy = (hedef_boyut - kirpik.height) // 2
    ic.paste(kirpik, (ox, oy))
    rozet.paste(ic, (0, 0), maske)

    # İnce beyaz-gümüş dış halka
    rd = ImageDraw.Draw(rozet)
    rd.ellipse((4, 4, hedef_boyut - 5, hedef_boyut - 5), outline=(255, 255, 255, 235), width=8)
    return rozet


def hd_rozet_logo_hazirla(logo_yol, hedef_boyut, beyaz_zemin=True, cerceve_renk=(255, 255, 255, 235), doluluk=0.88):
    """Yüksek çözünürlüklü orijinal PNG logoyu bozulma olmadan dairesel rozete yerleştirir."""
    rozet = Image.new("RGBA", (hedef_boyut, hedef_boyut), (0, 0, 0, 0))
    maske = Image.new("L", (hedef_boyut, hedef_boyut), 0)
    ImageDraw.Draw(maske).ellipse((0, 0, hedef_boyut - 1, hedef_boyut - 1), fill=255)

    ic = Image.new("RGBA", (hedef_boyut, hedef_boyut), (255, 255, 255, 255) if beyaz_zemin else (11, 29, 68, 255))
    if logo_yol.exists():
        im = Image.open(logo_yol).convert("RGBA")
        ic_alan = int(hedef_boyut * doluluk)
        im.thumbnail((ic_alan, ic_alan), Image.Resampling.LANCZOS)
        ox = (hedef_boyut - im.width) // 2
        oy = (hedef_boyut - im.height) // 2
        ic.alpha_composite(im, (ox, oy))

    rozet.paste(ic, (0, 0), maske)
    if cerceve_renk:
        ImageDraw.Draw(rozet).ellipse((4, 4, hedef_boyut - 5, hedef_boyut - 5), outline=cerceve_renk, width=8)
    return rozet


def golgeli_kutu(tuval, bbox, radius, dolgu, golge_ofset=(0, 24), golge_blur=36, golge_opak=130):
    x1, y1, x2, y2 = bbox
    pad = golge_blur * 2
    g = Image.new("RGBA", (x2 - x1 + pad * 2, y2 - y1 + pad * 2), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    gd.rounded_rectangle(
        (pad, pad, pad + (x2 - x1), pad + (y2 - y1)),
        radius=radius,
        fill=(6, 14, 34, golge_opak),
    )
    g = g.filter(ImageFilter.GaussianBlur(golge_blur))
    tuval.alpha_composite(g, (x1 - pad + golge_ofset[0], y1 - pad + golge_ofset[1]))

    katman = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    kd = ImageDraw.Draw(katman)
    kd.rounded_rectangle(bbox, radius=radius, fill=dolgu)
    tuval.alpha_composite(katman)


def laptop_mockup_ciz(tuval, shot_path, x, y, w, h):
    # Laptop dış kasa + gölge
    golgeli_kutu(tuval, (x, y, x + w, y + h), radius=42, dolgu=(18, 26, 44, 255), golge_ofset=(0, 32), golge_blur=42, golge_opak=165)

    # İnce metalik çerçeve
    kat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    kd = ImageDraw.Draw(kat)
    kd.rounded_rectangle((x, y, x + w, y + h), radius=42, outline=(148, 163, 184, 190), width=6)
    # Üst webcam noktası
    cx = x + w // 2
    kd.ellipse((cx - 8, y + 18, cx + 8, y + 34), fill=(71, 85, 105, 255))
    tuval.alpha_composite(kat)

    # Ekran içeriği
    bezel_x, bezel_top, bezel_bot = 36, 52, 46
    sw = w - bezel_x * 2
    sh = h - bezel_top - bezel_bot
    if shot_path.exists():
        img = Image.open(shot_path).convert("RGB")
        # Üstten kırparak tam doldur (cover)
        oran_hedef = sw / sh
        oran_img = img.width / img.height
        if oran_img > oran_hedef:
            yeni_w = int(img.height * oran_hedef)
            sol = (img.width - yeni_w) // 2
            img = img.crop((sol, 0, sol + yeni_w, img.height))
        else:
            yeni_h = int(img.width / oran_hedef)
            img = img.crop((0, 0, img.width, min(img.height, yeni_h)))
        img = img.resize((sw, sh), Image.Resampling.LANCZOS)
        ekran_maske = Image.new("L", (sw, sh), 0)
        ImageDraw.Draw(ekran_maske).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=14, fill=255)
        tuval.paste(img, (x + bezel_x, y + bezel_top), ekran_maske)

    # Alt metalik klavye tabanı
    taban = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(taban)
    bx1 = x - 140
    bx2 = x + w + 140
    by1 = y + h - 4
    by2 = by1 + 54
    td.rounded_rectangle((bx1, by1, bx2, by2), radius=24, fill=(203, 213, 225, 255))
    td.rectangle((bx1 + 16, by1, bx2 - 16, by1 + 22), fill=(226, 232, 240, 255))
    td.rounded_rectangle((cx - 130, by1, cx + 130, by1 + 18), radius=8, fill=(148, 163, 184, 255))
    tuval.alpha_composite(taban)


def telefon_mockup_ciz(tuval, shot_path, x, y, w, h):
    golgeli_kutu(tuval, (x, y, x + w, y + h), radius=76, dolgu=(15, 23, 42, 255), golge_ofset=(16, 30), golge_blur=42, golge_opak=185)
    kat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    kd = ImageDraw.Draw(kat)
    kd.rounded_rectangle((x, y, x + w, y + h), radius=76, outline=(148, 163, 184, 210), width=7)
    tuval.alpha_composite(kat)

    pad = 24
    sw, sh = w - pad * 2, h - pad * 2
    ekran = Image.new("RGB", (sw, sh), (15, 36, 77))
    ed = ImageDraw.Draw(ekran)

    # Telefon üst durum/başlık çubuğu (KampüsEvim mobil görünüm)
    ed.rectangle((0, 0, sw, 155), fill=(15, 42, 92))
    f_logo = font_bul(44, kalin=True)
    f_sub = font_bul(26, kalin=False)
    ed.text((44, 66), "KampüsEvim", font=f_logo, fill=(251, 191, 36))
    ed.text((sw - 220, 78), "Samsun Harita", font=f_sub, fill=(226, 232, 240))

    # Harita ekran görüntüsünü ortaya yerleştir
    if shot_path.exists():
        img = Image.open(shot_path).convert("RGB")
        # Harita odaklı orta-sağ kırpma
        mw, mh = img.size
        harita_alan = img.crop((int(mw * 0.14), int(mh * 0.18), int(mw * 0.86), int(mh * 0.92)))
        hedef_h = sh - 360
        harita_alan = harita_alan.resize((sw, hedef_h), Image.Resampling.LANCZOS)
        ekran.paste(harita_alan, (0, 155))

    # Telefon alt rozet kartları
    alt_y = sh - 205
    ed.rectangle((0, alt_y, sw, sh), fill=(248, 250, 252))
    f_k1 = font_bul(30, kalin=True)
    f_k2 = font_bul(24, kalin=False)
    ed.rounded_rectangle((24, alt_y + 24, sw - 24, sh - 24), radius=24, fill=(255, 255, 255), outline=(226, 232, 240), width=3)
    # Vektörel yeşil onay ikonu (Segoe UI kutu karakterini önler)
    ed.ellipse((50, alt_y + 46, 86, alt_y + 82), fill=(16, 185, 129))
    ed.line((59, alt_y + 64, 66, alt_y + 72, 78, alt_y + 56), fill=(255, 255, 255), width=4)
    ed.text((100, alt_y + 45), ".edu.tr + e-Devlet Onaylı", font=f_k1, fill=(15, 42, 92))
    ed.text((52, alt_y + 92), "Atakum • İlkadım • Canik • Ballıca", font=f_k2, fill=(71, 85, 105))
    ed.text((52, alt_y + 130), "İnteraktif Harita & KampüsAI", font=f_k2, fill=(37, 99, 235))

    maske = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(maske).rounded_rectangle((0, 0, sw - 1, sh - 1), radius=54, fill=255)
    tuval.paste(ekran, (x + pad, y + pad), maske)

    # Dynamic Island çentiği
    notch = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    nd = ImageDraw.Draw(notch)
    cx = x + w // 2
    nd.rounded_rectangle((cx - 88, y + 36, cx + 88, y + 72), radius=18, fill=(10, 14, 24, 255))
    tuval.alpha_composite(notch)


def qr_kod_uret(url, boyut):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=14,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0B1F47", back_color="white").convert("RGB")
    return img.resize((boyut, boyut), Image.Resampling.NEAREST)


def afis_uret():
    print("🎨 300 DPI A3 Dikey Sergi Afişi hazırlanıyor (3508 x 4961 px)...")
    tuval = Image.new("RGBA", (W, H), (247, 249, 252, 255))
    draw = ImageDraw.Draw(tuval)

    # =========================================================================
    # 1. ÜST KURUMSAL HEADER BANDI (Lacivert + Resmi Samsun Üni & TBMYO Logoları)
    # =========================================================================
    HEADER_H = 430
    draw.rectangle((0, 0, W, HEADER_H), fill=(11, 29, 68, 255))
    # Altına ince altın-mavi vurgu çizgisi
    draw.rectangle((0, HEADER_H - 10, W // 2, HEADER_H), fill=(56, 189, 248, 255))
    draw.rectangle((W // 2, HEADER_H - 10, W, HEADER_H), fill=(245, 158, 11, 255))

    # Orijinal HD PNG Logolar (Solda: Samsun Üniversitesi, Sağda: TBMYO + Bilişim Teknolojileri)
    if LOGO_SU_HD.exists():
        sol_logo = hd_rozet_logo_hazirla(LOGO_SU_HD, 290, beyaz_zemin=True, doluluk=0.86)
        tuval.alpha_composite(sol_logo, (145, 68))
    if LOGO_TBMYO_HD.exists():
        tbmyo_logo = hd_rozet_logo_hazirla(LOGO_TBMYO_HD, 266, beyaz_zemin=True, doluluk=0.90)
        tuval.alpha_composite(tbmyo_logo, (2740, 80))
    if LOGO_BT_HD.exists():
        bt_logo = hd_rozet_logo_hazirla(LOGO_BT_HD, 266, beyaz_zemin=False, cerceve_renk=(56, 189, 248, 255), doluluk=1.0)
        tuval.alpha_composite(bt_logo, (3065, 80))

    # Dikey ayırıcı çizgiler
    draw.line((515, 88, 515, 340), fill=(148, 163, 184, 150), width=4)
    draw.line((2670, 88, 2670, 340), fill=(148, 163, 184, 150), width=4)

    f_uni = font_bul(72, kalin=True)
    f_myo = font_bul(52, kalin=False)
    f_sergi = font_bul(62, kalin=True)

    # Orta kurumsal metni sol-sağ ayırıcıların tam ortasına hizala
    orta_merkez_x = (515 + 2670) // 2
    for metin, fnt, y_pos, renk in [
        ("SAMSUN ÜNİVERSİTESİ", f_uni, 76, (255, 255, 255)),
        ("TEKNİK BİLİMLER MESLEK YÜKSEKOKULU", f_myo, 174, (226, 232, 240)),
        ("BİLİŞİM SERGİSİ 2026", f_sergi, 260, (251, 191, 36)),
    ]:
        bb = draw.textbbox((0, 0), metin, font=fnt)
        tw = bb[2] - bb[0]
        draw.text((orta_merkez_x - tw // 2, y_pos), metin, font=fnt, fill=renk)

    # =========================================================================
    # 2. HERO / KAMPÜS ARKA PLANI + KAMPÜSEVİM BAŞLIĞI + LAPTOP & TELEFON
    # =========================================================================
    HERO_Y = HEADER_H
    HERO_H = 1890
    if HERO_BG_GORSEL.exists():
        bg = Image.open(HERO_BG_GORSEL).convert("RGB")
        # Tam kapla (cover)
        oran_h = W / HERO_H
        oran_b = bg.width / bg.height
        if oran_b > oran_h:
            yw = int(bg.height * oran_h)
            sol = (bg.width - yw) // 2
            bg = bg.crop((sol, 0, sol + yw, bg.height))
        else:
            yh = int(bg.width / oran_h)
            bg = bg.crop((0, 0, bg.width, min(bg.height, yh)))
        bg = bg.resize((W, HERO_H), Image.Resampling.LANCZOS).convert("RGBA")
        tuval.alpha_composite(bg, (0, HERO_Y))
    else:
        draw.rectangle((0, HERO_Y, W, HERO_Y + HERO_H), fill=(15, 36, 77, 255))

    # Üst kısma okunaklılık gradyanı
    grad = Image.new("RGBA", (W, 560), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for row in range(560):
        alpha = int(225 * (1 - row / 560) ** 1.35)
        gd.line((0, row, W, row), fill=(8, 22, 54, alpha))
    tuval.alpha_composite(grad, (0, HERO_Y))

    # Dev Başlık: KAMPÜSEVİM
    f_baslik = font_bul(235, kalin=True)
    f_alt = font_bul(70, kalin=True)
    bx = 165
    by = HERO_Y + 62
    t1 = "KAMPÜS"
    t2 = "EVİM"
    bb1 = draw.textbbox((0, 0), t1, font=f_baslik)
    # Hafif metin gölgesi
    draw.text((bx + 6, by + 8), t1, font=f_baslik, fill=(5, 12, 30, 180))
    draw.text((bx + (bb1[2] - bb1[0]) + 6, by + 8), t2, font=f_baslik, fill=(5, 12, 30, 180))
    draw.text((bx, by), t1, font=f_baslik, fill=(255, 255, 255))
    draw.text((bx + (bb1[2] - bb1[0]), by), t2, font=f_baslik, fill=(251, 191, 36))

    # Alt başlık + vurgu çizgisi
    draw.rectangle((bx, by + 264, bx + 280, by + 278), fill=(56, 189, 248, 255))
    draw.text((bx, by + 300), "Yapay Zekâ Destekli Güvenli Öğrenci Barınma Platformu", font=font_bul(64, kalin=True), fill=(241, 245, 249))

    # Sağ üst Hero cam efektli canlı erişim rozetleri (üst sağ görsel denge)
    rozet_kat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rkd = ImageDraw.Draw(rozet_kat)
    f_r_ust = font_bul(38, kalin=True)
    f_r_alt = font_bul(44, kalin=True)
    rx1, ry1, rx2, ry2 = W - 980, HERO_Y + 95, W - 165, HERO_Y + 345
    rkd.rounded_rectangle((rx1, ry1, rx2, ry2), radius=30, fill=(11, 29, 68, 205), outline=(56, 189, 248, 210), width=4)
    # Yeşil canlı yayın noktası
    rkd.ellipse((rx1 + 44, ry1 + 52, rx1 + 74, ry1 + 82), fill=(16, 185, 129, 255))
    rkd.text((rx1 + 94, ry1 + 42), "CANLI WEB & ANDROID", font=f_r_ust, fill=(125, 211, 252, 255))
    rkd.text((rx1 + 44, ry1 + 112), "kampüsevim.com", font=font_bul(56, kalin=True), fill=(255, 255, 255, 255))
    rkd.text((rx1 + 44, ry1 + 184), "Samsun Üni. & OMÜ Öğrencilerine Özel", font=font_bul(34, kalin=False), fill=(226, 232, 240, 245))
    tuval.alpha_composite(rozet_kat)

    # Laptop + Telefon Mockup'ları (Gerçek KampüsEvim ekranları)
    laptop_mockup_ciz(tuval, LAPTOP_SHOT, x=230, y=HERO_Y + 495, w=2210, h=1270)
    telefon_mockup_ciz(tuval, TELEFON_SHOT, x=2495, y=HERO_Y + 635, w=800, h=1195)

    # =========================================================================
    # 3. ORTA BÖLÜM — PROJEYİ ANLATAN KISIM (Hocanın Kuralı: Ortada!)
    # =========================================================================
    MID_Y = HERO_Y + HERO_H
    FOOTER_H = 740
    FOOTER_Y = H - FOOTER_H

    # Temiz açık krem/beyaz zemin
    draw.rectangle((0, MID_Y, W, FOOTER_Y), fill=(248, 250, 252, 255))
    # Üst ince şerit
    draw.rectangle((0, MID_Y, W, MID_Y + 10), fill=(15, 42, 92, 255))

    MX = 170
    MW = W - MX * 2
    cur_y = MID_Y + 72

    f_sec = font_bul(84, kalin=True)
    f_body = font_bul(50, kalin=False)
    f_col_h = font_bul(68, kalin=True)
    f_item_t = font_bul(44, kalin=True)
    f_item_b = font_bul(42, kalin=False)

    # --- PROJE ÖZETİ ---
    draw.text((MX, cur_y), "PROJE ÖZETİ", font=f_sec, fill=(11, 29, 68))
    draw.rectangle((MX, cur_y + 104, MX + 320, cur_y + 116), fill=(245, 158, 11, 255))
    cur_y += 142

    ozet = (
        "KampüsEvim, Samsun'daki üniversite öğrencilerinin (Samsun Üniversitesi ve Ondokuz Mayıs Üniversitesi) "
        "güvenle ev veya oda arkadaşı bulabilmesi için geliştirilmiş, yapay zekâ destekli barınma platformudur. "
        "Yalnızca kurumsal .edu.tr e-postası, güncel e-Devlet Öğrenci Belgesi ve Adli Sicil Kaydı doğrulanan "
        "öğrencilere açık yapısıyla barınma sürecini şeffaf, hızlı ve güvenli hâle getirir."
    )
    for satir in metin_sar(draw, ozet, f_body, MW):
        draw.text((MX, cur_y), satir, font=f_body, fill=(30, 41, 59))
        cur_y += 68

    cur_y += 48

    # --- PROBLEM & ÇÖZÜM (İki Zengin Maddeli Kart) ---
    col_gap = 78
    col_w = (MW - col_gap) // 2
    card_h = 715

    def maddeli_kart_ciz(kx, ky, baslik, vurgu_renk, maddeler):
        golgeli_kutu(tuval, (kx, ky, kx + col_w, ky + card_h), radius=34, dolgu=(255, 255, 255, 255), golge_ofset=(0, 14), golge_blur=22, golge_opak=36)
        draw.rounded_rectangle((kx, ky, kx + col_w, ky + card_h), radius=34, outline=(226, 232, 240, 255), width=4)
        # Üst ince renkli vurgu barı
        draw.rounded_rectangle((kx, ky, kx + col_w, ky + 14), radius=8, fill=(*vurgu_renk, 255))
        draw.rectangle((kx + 46, ky + 48, kx + 60, ky + 122), fill=(*vurgu_renk, 255))
        draw.text((kx + 84, ky + 44), baslik, font=f_col_h, fill=(11, 29, 68))
        draw.rectangle((kx + 46, ky + 138, kx + col_w - 46, ky + 144), fill=(241, 245, 249, 255))

        my = ky + 170
        for m_baslik, m_metin in maddeler:
            # Vektörel renkli madde ikonu
            draw.ellipse((kx + 48, my + 12, kx + 72, my + 36), fill=(*vurgu_renk, 255))
            draw.text((kx + 92, my), m_baslik, font=f_item_t, fill=(15, 23, 42))
            my += 52
            for sat in metin_sar(draw, m_metin, f_item_b, col_w - 138):
                draw.text((kx + 92, my), sat, font=f_item_b, fill=(71, 85, 105))
                my += 52
            my += 20

    problem_maddeleri = [
        (
            "Kimlik ve Dolandırıcılık Riski",
            "Sosyal medya ve açık sitelerde sahte ilanlar, kimliği belirsiz hesaplar ve kapora dolandırıcılığı öğrencileri mağdur ediyor.",
        ),
        (
            "Uyumsuz Ev Arkadaşlığı",
            "Bütçe, uyku düzeni, sigara ve temizlik alışkanlıkları bilinmeden yapılan eşleşmeler kısa sürede huzursuzluk yaratıyor.",
        ),
        (
            "Gizlilik İhlali ve Zaman Kaybı",
            "Açık adreslerin herkese görünmesi güvenlik açığı doğuruyor; dağınık ilanlar arasında kampüse yakın ev bulmak zorlaşıyor.",
        ),
    ]
    cozum_maddeleri = [
        (
            "Üç Katmanlı Yapay Zekâ Doğrulama",
            "Zorunlu .edu.tr e-postası, e-Devlet Öğrenci Belgesi ve Adli Sicil Kaydı Google Gemini AI ile saniyeler içinde incelenir.",
        ),
        (
            "Uyum Skoru ve 7/24 KampüsAI",
            "Yaşam tarzı uyum yüzdesi, interaktif Samsun haritası ve akıllı sohbet asistanı ile en doğru ev arkadaşı kolayca bulunur.",
        ),
        (
            "Hibrit Gizlilik ve Kapora Kalkanı",
            "Tam adres ve kullanıcı kimliği misafirlere gizlenir; güvenli mesajlaşmada şüpheli ön ödeme/IBAN ifadeleri anında uyarılır.",
        ),
    ]

    maddeli_kart_ciz(MX, cur_y, "ÇÖZÜLEN PROBLEM", (220, 38, 38), problem_maddeleri)
    maddeli_kart_ciz(MX + col_w + col_gap, cur_y, "KAMPÜSEVİM ÇÖZÜMÜ", (16, 185, 129), cozum_maddeleri)

    cur_y += card_h + 52

    # --- KULLANILAN TEKNOLOJİLER & MİMARİ (2 Tam Dengeli Satır) ---
    draw.text((MX, cur_y), "KULLANILAN TEKNOLOJİLER & MİMARİ", font=font_bul(68, kalin=True), fill=(11, 29, 68))
    draw.rectangle((MX, cur_y + 84, W - MX, cur_y + 92), fill=(56, 189, 248, 255))
    cur_y += 120

    teknoloji_satirlari = [
        [
            "Python & Django",
            "Google Gemini AI (PDF & Sohbet)",
            "Android Uygulama (TWA / PWA)",
            "Leaflet Harita & GeoJSON",
        ],
        [
            "REST API v1 & OpenAPI 3.0",
            "Hetzner Cloud • Nginx • Gunicorn",
            "SQLite WAL ORM",
            "KVKK • HTTPS SSL • 2FA",
        ],
    ]
    f_chip_u = font_bul(40, kalin=True)
    chip_h = 88
    chip_gap = 24
    for s_idx, satir_et in enumerate(teknoloji_satirlari):
        cy_row = cur_y + s_idx * (chip_h + 24)
        # Her satırı MW genişliğine orantılı eşit dağıt (sağ kenar jilet gibi hizalı!)
        metin_wler = [draw.textbbox((0, 0), et, font=f_chip_u)[2] - draw.textbbox((0, 0), et, font=f_chip_u)[0] for et in satir_et]
        toplam_metin = sum(metin_wler)
        kalan_bosluk = MW - toplam_metin - chip_gap * (len(satir_et) - 1)
        ekstra_pad = kalan_bosluk // len(satir_et)
        cx_row = MX
        for i_et, et in enumerate(satir_et):
            cw = metin_wler[i_et] + ekstra_pad
            if i_et == len(satir_et) - 1:
                cw = (MX + MW) - cx_row
            draw.rounded_rectangle(
                (cx_row, cy_row, cx_row + cw, cy_row + chip_h),
                radius=22,
                fill=(239, 246, 255, 255),
                outline=(147, 197, 253, 255),
                width=4,
            )
            tx = cx_row + (cw - metin_wler[i_et]) // 2
            draw.text((tx, cy_row + 19), et, font=f_chip_u, fill=(15, 42, 92))
            cx_row += cw + chip_gap

    # --- ALT ÖNE ÇIKAN 4 GÜVENLİK & SİSTEM KARTI ---
    strip_y = cur_y + 2 * (chip_h + 24) + 36
    strip_h = 205
    strip_gap = 34
    strip_w = (MW - strip_gap * 3) // 4
    ozellikler = [
        ("01 • AI DOĞRULAMA", "e-Devlet Öğrenci & Adli Sicil analizi + KampüsAI", (37, 99, 235)),
        ("02 • HİBRİT GİZLİLİK", "Gizli açık adres, tek cihaz oturumu & kapora kalkanı", (217, 119, 6)),
        ("03 • KAMPÜS HARİTASI", "Atakum, İlkadım, Canik ve Ballıca konum filtreleri", (5, 150, 105)),
        ("04 • WEB & ANDROID", "Canlı kampüsevim.com & Google Play mobil uygulama", (79, 70, 229)),
    ]
    f_oz_h = font_bul(38, kalin=True)
    f_oz_b = font_bul(34, kalin=False)
    for idx, (ust, alt_t, renk) in enumerate(ozellikler):
        ox = MX + idx * (strip_w + strip_gap)
        golgeli_kutu(tuval, (ox, strip_y, ox + strip_w, strip_y + strip_h), radius=24, dolgu=(255, 255, 255, 255), golge_ofset=(0, 10), golge_blur=16, golge_opak=28)
        draw.rounded_rectangle((ox, strip_y, ox + strip_w, strip_y + strip_h), radius=24, outline=(226, 232, 240, 255), width=3)
        draw.rounded_rectangle((ox, strip_y, ox + strip_w, strip_y + 14), radius=6, fill=(*renk, 255))
        draw.text((ox + 28, strip_y + 34), ust, font=f_oz_h, fill=(*renk, 255))
        for si, sat in enumerate(metin_sar(draw, alt_t, f_oz_b, strip_w - 56)):
            draw.text((ox + 28, strip_y + 90 + si * 44), sat, font=f_oz_b, fill=(51, 65, 85))

    # =========================================================================
    # 4. ALT KISIM — HOCANIN KURALINA %100 UYGUN FOOTER
    #    * BÜYÜK: AD SOYAD (ÖMER FARUK ÖZCAN)
    #    * HEMEN ALTINDA DAHA KÜÇÜK: Proje: KampüsEvim
    #    * DANIŞMAN HOCA: Furkan Durmuş
    #    * GERÇEK TARANABİLİR QR KOD (https://xn--kampsevim-t9a.com)
    # =========================================================================
    draw.rectangle((0, FOOTER_Y, W, H), fill=(11, 29, 68, 255))
    draw.rectangle((0, FOOTER_Y, W, FOOTER_Y + 14), fill=(245, 158, 11, 255))

    # Sol dikey vurgu çubuğu
    draw.rectangle((165, FOOTER_Y + 120, 195, FOOTER_Y + 620), fill=(56, 189, 248, 255))

    # 1) AD SOYAD — EN BÜYÜK PUNTO (Ayırıcı çizgiye taşmayacak şekilde dinamik boyut)
    div1_x = 1880
    ad_metin = "ÖMER FARUK ÖZCAN"
    ad_boyut = 132
    f_ad_soyad = font_bul(ad_boyut, kalin=True)
    while (draw.textbbox((0, 0), ad_metin, font=f_ad_soyad)[2] > (div1_x - 240 - 50)) and ad_boyut > 80:
        ad_boyut -= 4
        f_ad_soyad = font_bul(ad_boyut, kalin=True)

    f_proje_adi = font_bul(70, kalin=True)
    f_proje_alt = font_bul(44, kalin=False)

    draw.text((240, FOOTER_Y + 132), ad_metin, font=f_ad_soyad, fill=(255, 255, 255))
    # Hemen altında ad soyaddan DAHA KÜÇÜK proje adı
    draw.text((242, FOOTER_Y + 306), "Proje: KampüsEvim", font=f_proje_adi, fill=(251, 191, 36))
    draw.text((242, FOOTER_Y + 408), "Güvenli Öğrenci Ev & Oda Arkadaşı Platformu", font=f_proje_alt, fill=(203, 213, 225))
    draw.text((242, FOOTER_Y + 486), "kampüsevim.com", font=font_bul(48, kalin=True), fill=(56, 189, 248))

    # Dikey ayırıcı 1 (Danışman Hoca bölümü)
    draw.line((div1_x, FOOTER_Y + 120, div1_x, FOOTER_Y + 620), fill=(148, 163, 184, 140), width=4)

    # Dikey ayırıcı 2 (QR Kod bölümü)
    div2_x = 2740
    draw.line((div2_x, FOOTER_Y + 120, div2_x, FOOTER_Y + 620), fill=(148, 163, 184, 140), width=4)

    f_dan_lbl = font_bul(46, kalin=True)
    dan_metin = "Öğr. Gör. Furkan Durmuş"
    dan_boyut = 74
    f_dan_ad = font_bul(dan_boyut, kalin=True)
    while (draw.textbbox((0, 0), dan_metin, font=f_dan_ad)[2] > (div2_x - div1_x - 110)) and dan_boyut > 48:
        dan_boyut -= 2
        f_dan_ad = font_bul(dan_boyut, kalin=True)

    draw.text((div1_x + 56, FOOTER_Y + 204), "DANIŞMAN HOCA", font=f_dan_lbl, fill=(148, 163, 184))
    draw.text((div1_x + 56, FOOTER_Y + 280), dan_metin, font=f_dan_ad, fill=(255, 255, 255))
    f_dan_bolum = font_bul(38, kalin=False)
    bolum_satirlar = metin_sar(draw, "Yazılım, Uygulama Geliştirme ve Çözümleme Bölümü", f_dan_bolum, div2_x - div1_x - 110)
    for bi, bsat in enumerate(bolum_satirlar):
        draw.text((div1_x + 56, FOOTER_Y + 398 + bi * 50), bsat, font=f_dan_bolum, fill=(203, 213, 225))

    qr_lbl = "PROJE QR KODU"
    f_qr_lbl = font_bul(44, kalin=True)
    qr_bb = draw.textbbox((0, 0), qr_lbl, font=f_qr_lbl)
    qr_center_x = div2_x + (W - div2_x - 100) // 2
    draw.text((qr_center_x - (qr_bb[2] - qr_bb[0]) // 2, FOOTER_Y + 66), qr_lbl, font=f_qr_lbl, fill=(251, 191, 36))

    qr_boyut = 400
    qr_img = qr_kod_uret("https://xn--kampsevim-t9a.com", qr_boyut)
    qr_x = qr_center_x - qr_boyut // 2
    qr_y = FOOTER_Y + 162
    # Beyaz çerçeve + QR
    draw.rounded_rectangle((qr_x - 20, qr_y - 20, qr_x + qr_boyut + 20, qr_y + qr_boyut + 20), radius=28, fill=(255, 255, 255, 255))
    tuval.paste(qr_img, (qr_x, qr_y))

    qr_sub = "kampüsevim.com"
    f_qr_sub = font_bul(42, kalin=True)
    sb = draw.textbbox((0, 0), qr_sub, font=f_qr_sub)
    draw.text((qr_center_x - (sb[2] - sb[0]) // 2, qr_y + qr_boyut + 36), qr_sub, font=f_qr_sub, fill=(226, 232, 240))

    # =========================================================================
    # 5. KAYDET: 300 DPI PNG + 300 DPI BASKI PDF
    # =========================================================================
    rgb = tuval.convert("RGB")
    png_yol = PROJE_DIZIN / "KampusEvim_Bilisim_Sergisi_A3.png"
    pdf_yol = PROJE_DIZIN / "KampusEvim_Bilisim_Sergisi_A3.pdf"

    rgb.save(png_yol, "PNG", dpi=(300, 300))
    rgb.save(pdf_yol, "PDF", resolution=300.0)

    print(f"✅ 300 DPI A3 PNG kaydedildi: {png_yol}")
    print(f"✅ 300 DPI A3 PDF kaydedildi: {pdf_yol}")
    print("🖨️  Matbaaya/kırtasiyeye direkt PDF dosyasını verip A3 Dikey renkli çıktı alabilirsiniz!")


if __name__ == "__main__":
    afis_uret()
