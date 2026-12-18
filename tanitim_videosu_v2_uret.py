"""
KampüsEvim V2 Resmi Türkçe Sesli Tanıtım Filmi Üreticisi (Full HD 1080p + Web 720p)
- 100% Doğal İstanbul Türkçesi Stüdyo Seslendirme (tr-TR-EmelNeural) + EQ Mastering
- Telifsiz Sıcak Kurumsal Fon Müziği (Konuşma sırasında otomatik alçalır)
- Canlı siteden alınmış en güncel ekran görüntüleri (Zorunlu Öğrenci + Adli Sicil PDF,
  Gemini PDF Doğrulama, Tam Konum Samsun Haritası, KampüsAI, Kapora Koruması, Yönetim Paneli)
- Çıktılar:
    1) tanitim_v2_fullhd.mp4               (1920x1080 Full HD — Rektör Sunumu için)
    2) media/tanitim/kampusevim_tanitim.mp4 (1280x720 Web +faststart — Ana sayfa videosu)
    3) media/tanitim/kampusevim_poster.jpg  (1280x720 Yeni Kapak Görseli)
"""

import asyncio
import base64
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

# Eksik paket varsa otomatik kur
def _paket_garanti(modul_adi, pip_adi=None):
    try:
        __import__(modul_adi)
    except ImportError:
        print(f"📦 {pip_adi or modul_adi} kuruluyor...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pip_adi or modul_adi])


_paket_garanti("PIL", "Pillow")
_paket_garanti("edge_tts", "edge-tts")

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJE_DIZIN = Path(__file__).resolve().parent
SHOT_DIZIN = Path(r"C:\Users\44ome\.gemini\antigravity\brain\9c36325c-0a96-4fab-8d74-091195e8e53d\browser_sandbox\screenshots")

SHOTS = {
    "hero": SHOT_DIZIN / "step_4_shot_1.png",
    "kayit_pdf": SHOT_DIZIN / "step_24_shot_2.png",
    "harita": SHOT_DIZIN / "step_28.png",
    "detay": SHOT_DIZIN / "step_39_shot_2_detail18_full.png",
    "ai_analiz": SHOT_DIZIN / "step_46_shot_1_detail18_ai_analysis.png",
    "detay_harita": SHOT_DIZIN / "step_39_shot_1_detail18_map_ai.png",
    "kampus_ai": SHOT_DIZIN / "step_22_shot_1.png",
}

SAHNELER = [
    {
        "id": "01_acilis",
        "tip": "kapak",
        "shot": "hero",
        "etiket": "01 • SAMSUN'UN ÖĞRENCİ PLATFORMU",
        "baslik": "KampüsEvim: Yeni Nesil Güvenli Ev Arkadaşı",
        "alt_baslik": "Samsun'daki tüm üniversite öğrencileri için uçtan uca doğrulamalı, yapay zekâ destekli barınma platformu.",
        "rozetler": [".edu.tr Doğrulama", "Öğrenci & Adli Sicil PDF", "KampüsAI Asistan", "Tam Konum Haritası"],
        "ses": (
            "Samsun'daki üniversite öğrencileri için güven, hız ve akıllı teknoloji bir araya geldi. "
            "Yalnızca üniversite e-postası, güncel öğrenci belgesi ve adli sicil kaydıyla girilebilen "
            "yeni nesil ev arkadaşı platformu: KampüsEvim!"
        ),
        "altyazi": "Yalnızca .edu.tr, Güncel Öğrenci Belgesi ve Adli Sicil doğrulamasıyla girilen güvenli platform: KampüsEvim!",
    },
    {
        "id": "02_zorunlu_kayit",
        "tip": "vitrin",
        "shot": "kayit_pdf",
        "url": "kampüsevim.com/kayit/",
        "etiket": "02 • BELGE YÜKLEMEDEN ÜYELİK YOK",
        "baslik": "Öğrenci Belgesi ve Adli Sicil Kaydı Olmadan Kimse Üye Olamaz!",
        "alt_baslik": "Kayıt anında .edu.tr e-posta, Güncel e-Devlet Öğrenci Belgesi (PDF) ve Adli Sicil Belgesi (PDF) zorunludur.",
        "rozetler": ["Sadece .edu.tr", "Güncel Öğrenci Belgesi", "Adli Sicil & Arşiv Kaydı", "Belgesiz Üyelik Yok"],
        "ses": (
            "Güvenlik daha kapıdan girerken başlıyor. KampüsEvim'de güncel e-Devlet öğrenci belgesi "
            "ve adli sicil kaydı yüklemeden hiç kimse üye olamaz! Kayıt ekranında nokta edu nokta tr "
            "üniversite e-postanızla birlikte her iki PDF belgesini en baştan yüklemeniz zorunludur."
        ),
        "altyazi": "Güncel e-Devlet Öğrenci Belgesi ve Adli Sicil Kaydı yüklemeden hiç kimse üye olamaz!",
    },
    {
        "id": "03_ai_pdf_kvkk",
        "tip": "ozellik_kart",
        "shot": "kayit_pdf",
        "url": "kampüsevim.com/basvuru-durumu/",
        "etiket": "03 • YAPAY ZEKÂ BELGE DOĞRULAMA & KVKK",
        "baslik": "e-Devlet PDF'lerini Saniyeler İçinde Okuyan Yapay Zekâ",
        "alt_baslik": "Google Gemini doğrudan PDF analizi, korumalı gizli klasör, insan incelemesi ve itiraz hakkı.",
        "rozetler": ["Aktif Öğrenci Kontrolü", "Adli Sicil Kaydı Yoktur", "KVKK Gizli Depolama", "İnsan İncelemesi & İtiraz"],
        "ses": (
            "Yüklenen e-Devlet PDF belgeleri, Google Gemini yapay zekâsı ile saniyeler içinde okunur. "
            "Aktif öğrencilik ve temiz adli sicil doğrulandığında hesap otomatik onaylanır; "
            "belirsiz belgeler ise asla otomatik reddedilmez, yönetici incelemesine aktarılır "
            "ve tüm belgeler kişisel verilerin korunması kapsamında özel gizli alanda saklanır."
        ),
        "altyazi": "Gemini AI e-Devlet PDF'lerini anında doğrular; temiz belgeler otomatik onaylanır, veriler KVKK ile korunur.",
    },
    {
        "id": "04_tam_konum_harita",
        "tip": "vitrin",
        "shot": "harita",
        "url": "kampüsevim.com/ilanlar/?gorunum=harita",
        "etiket": "04 • SAMSUN TAM KONUM HARİTASI",
        "baslik": "Sokak ve Site Düzeyinde İnteraktif Harita",
        "alt_baslik": "Atakum, İlkadım, Canik ve Ballıca'daki tüm ilanları gerçek konum pinleri ve fiyatlarıyla keşfedin.",
        "rozetler": ["Tam Konum Pinleri", "Canlı Adres Otomatik Tamamlama", "OpenStreetMap & Uydu", "Google Haritalar Linki"],
        "ses": (
            "Atakum, İlkadım, Canik ve Ballıca çevresindeki tüm öğrenci ilanlarını tam konum pinleriyle "
            "interaktif haritada inceleyin. İlan verirken sokak veya site adınızı yazdığınızda "
            "akıllı konum bulucu haritada yerinizi otomatik işaretler; size sadece onaylamak kalır."
        ),
        "altyazi": "Samsun genelinde tam konum pinleri, canlı sokak/site otomatik tamamlama ve tek tıkla konum onayı.",
    },
    {
        "id": "05_detay_ai_analiz",
        "tip": "vitrin",
        "shot": "ai_analiz",
        "url": "kampüsevim.com/ilan-detay/",
        "etiket": "05 • KAMPÜSAİ AKILLI İLAN ANALİZİ",
        "baslik": "Fiyat Analizi, Çoklu Galeri ve Kişisel Uyum Skoru",
        "alt_baslik": "Yaşam alışkanlıklarınıza göre yüzde uyum puanı ve ilçe ortalamasına göre akıllı kira değerlendirmesi.",
        "rozetler": ["Piyasa Kira Analizi", "Kişisel % Uyum Skoru", "Depozito & Aidat Şeffaflığı", "Güven Skoru Rozeti"],
        "ses": (
            "Her ilanda yüksek çözünürlüklü fotoğraf galerisi, depozito ve aidat şeffaflığı, "
            "bölge ortalamasına göre yapay zekâ fiyat analizi ve sigara, uyku, temizlik ile bütçe "
            "tercihlerinize göre hesaplanan kişisel uyum yüzdesi sizi bekler."
        ),
        "altyazi": "KampüsAI her ilanı ilçe kira ortalamasına ve kişisel yaşam tarzı uyumunuza göre anında analiz eder.",
    },
    {
        "id": "06_guvenli_sohbet",
        "tip": "vitrin",
        "shot": "detay_harita",
        "url": "kampüsevim.com/mesajlar/",
        "etiket": "06 • GÜVENLİ SOHBET, YOL TARİFİ & BİLDİRİMLER",
        "baslik": "Kapora Korumalı Mesajlaşma & Tek Tıkla Yol Tarifi",
        "alt_baslik": "Şüpheli IBAN/kapora uyarısı, kullanıcı engelleme, anlık e-posta bildirimi ve Google Haritalar rotası.",
        "rozetler": ["Kapora / IBAN Uyarısı", "Tek Tıkla Google Yol Tarifi", "Anlık E-Posta Bildirimi", "Engelle & Şikayet Et"],
        "ses": (
            "Beğendiğiniz eve tek tıkla Google Haritalar yol tarifi alabilir, ilan sahibiyle güvenle mesajlaşabilirsiniz. "
            "Sohbette kapora veya IBAN ifadesi geçtiğinde sistem anında dolandırıcılık uyarısı verir; "
            "yeni mesaj ve sorularınız üniversite e-postanıza anlık bildirilir."
        ),
        "altyazi": "Anlık kapora/IBAN dolandırıcılık uyarısı, e-posta bildirimleri ve tek tıkla Google Haritalar yol tarifi.",
    },
    {
        "id": "07_kampusai_yonetim",
        "tip": "vitrin",
        "shot": "kampus_ai",
        "url": "kampüsevim.com",
        "etiket": "07 • 7/24 KAMPÜSAİ & KURUMSAL YÖNETİM PANELİ",
        "baslik": "Doğal Türkçe Yapay Zekâ Asistanı ve 2FA Yönetim",
        "alt_baslik": "Bütçene göre ev bulan KampüsAI, kopya fotoğraf/risk taraması, 2FA yönetici paneli ve Google Analytics.",
        "rozetler": ["7/24 KampüsAI Sohbet", "Kopya Fotoğraf & Risk Taraması", "2FA Yönetici Paneli", "iPhone & Android PWA"],
        "ses": (
            "7 gün 24 saat aktif Kampüs yapay zekâ asistanına aradığınız evi kendi cümlelerinizle yazın, "
            "size en uygun ilanları saniyeler içinde listelesin. İki adımlı güvenlikli yönetim paneli, "
            "kopya fotoğraf ve sahtecilik risk taramasıyla platform her an güvende tutulur."
        ),
        "altyazi": "7/24 KampüsAI asistanı, kopya fotoğraf/sahtecilik taraması, 2FA yönetim paneli ve mobil uygulama deneyimi.",
    },
    {
        "id": "08_kapanis",
        "tip": "kapanis",
        "shot": "detay",
        "etiket": "KAMPÜSEVİM • SAMSUN",
        "baslik": "Güvenli Ev Arkadaşı, Huzurlu Üniversite Hayatı",
        "alt_baslik": "kampüsevim.com  •  0501 579 50 83",
        "rozetler": [".edu.tr Doğrulama", "Öğrenci & Adli Sicil AI", "Tam Konum Haritası", "Ücretsiz Öğrenci Platformu"],
        "ses": (
            "Güvenli öğrenci topluluğu, yapay zekâ destekli belge doğrulaması ve tam şeffaflık. "
            "KampüsEvim; Samsun'daki üniversite öğrencileri için yeni nesil ev arkadaşı platformu. "
            "Hemen keşfedin!"
        ),
        "altyazi": "KampüsEvim — Samsun'daki üniversite öğrencileri için güvenli, yapay zekâ destekli ev arkadaşı platformu!",
    },
]


def _ffmpeg_bul():
    yol = shutil.which("ffmpeg")
    if yol:
        return yol
    _paket_garanti("imageio_ffmpeg", "imageio-ffmpeg")
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _font(boyut, kalin=False):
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
    for y in adaylar:
        if os.path.exists(y):
            return ImageFont.truetype(y, boyut)
    return ImageFont.load_default()


def _satir_sar(draw, metin, font, maks_genislik):
    kelimeler = metin.split()
    satirlar, mevcut = [], ""
    for k in kelimeler:
        deneme = (mevcut + " " + k).strip()
        bbox = draw.textbbox((0, 0), deneme, font=font)
        if bbox[2] - bbox[0] <= maks_genislik:
            mevcut = deneme
        else:
            if mevcut:
                satirlar.append(mevcut)
            mevcut = k
    if mevcut:
        satirlar.append(mevcut)
    return satirlar


def _arka_plan_olustur(W=1920, H=1080):
    img = Image.new("RGB", (W, H), (7, 20, 48))
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        r = int(7 + (18 - 7) * t)
        g = int(20 + (48 - 20) * t)
        b = int(48 + (116 - 48) * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b))

    # Yumuşak altın ve mavi stüdyo ışık parlamaları
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W - 620, -240, W + 260, 560), fill=(251, 191, 36, 48))
    gd.ellipse((-260, H - 480, 560, H + 260), fill=(37, 99, 235, 64))
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    return img


def _yuvarlak_kose(im, yaricap=24):
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.size[0], im.size[1]), radius=yaricap, fill=255)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im.convert("RGBA"), (0, 0), mask)
    return out


def _tarayici_cercevesi(shot_yolu, genislik, yukseklik, url_metni):
    bar_h = 46
    toplam = Image.new("RGBA", (genislik, yukseklik), (15, 23, 42, 255))
    d = ImageDraw.Draw(toplam)
    d.rectangle((0, 0, genislik, bar_h), fill=(15, 28, 60, 255))
    # macOS pencere noktaları
    for idx, renk in enumerate([(239, 68, 68), (245, 158, 11), (34, 197, 94)]):
        cx = 24 + idx * 24
        d.ellipse((cx - 7, 16, cx + 7, 30), fill=renk)
    # Adres çubuğu
    d.rounded_rectangle((110, 9, genislik - 40, bar_h - 9), radius=10, fill=(30, 48, 92, 255))
    d.text((130, 14), f"https://{url_metni}", font=_font(17, False), fill=(203, 213, 225))

    ic_h = yukseklik - bar_h
    if shot_yolu and Path(shot_yolu).exists():
        ham = Image.open(shot_yolu).convert("RGB")
        oran = max(genislik / ham.width, ic_h / ham.height)
        nw, nh = int(ham.width * oran), int(ham.height * oran)
        ham = ham.resize((nw, nh), Image.Resampling.LANCZOS)
        sol = max(0, (nw - genislik) // 2)
        ham = ham.crop((sol, 0, sol + genislik, ic_h))
        toplam.paste(ham.convert("RGBA"), (0, bar_h))

    cerceve = _yuvarlak_kose(toplam, 22)
    # İnce altın parlak kenarlık
    bd = ImageDraw.Draw(cerceve)
    bd.rounded_rectangle((1, 1, genislik - 2, yukseklik - 2), radius=22, outline=(251, 191, 36, 140), width=3)
    return cerceve


def _sahne_gorseli_uret(sahne, hedef_png):
    W, H = 1920, 1080
    tuval = _arka_plan_olustur(W, H).convert("RGBA")

    def _cam_kutu(kutu, yaricap, dolgu_rgba, kenar_rgba=None, kalinlik=2):
        """Yarı saydam cam efektli kutuları gerçek alpha_composite ile çizer (asla beyazlaşmaz!)."""
        katman = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        kd = ImageDraw.Draw(katman)
        kd.rounded_rectangle(kutu, radius=yaricap, fill=dolgu_rgba, outline=kenar_rgba, width=kalinlik if kenar_rgba else 0)
        return Image.alpha_composite(tuval, katman)

    # Üst sol marka çubuğu
    draw = ImageDraw.Draw(tuval)
    draw.rounded_rectangle((68, 42, 318, 96), radius=14, fill=(251, 191, 36, 255))
    draw.text((92, 52), "KampüsEvim", font=_font(31, True), fill=(11, 28, 68))
    draw.text((340, 58), "Samsun Öğrenci Ev Arkadaşı Platformu", font=_font(22, False), fill=(203, 213, 225))

    if sahne["tip"] == "kapanis":
        if SHOTS[sahne["shot"]].exists():
            bg = Image.open(SHOTS[sahne["shot"]]).convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
            bg = bg.filter(ImageFilter.GaussianBlur(14))
            karanlik = Image.new("RGBA", (W, H), (8, 22, 54, 215))
            tuval = Image.alpha_composite(bg.convert("RGBA"), karanlik)

        draw = ImageDraw.Draw(tuval)
        draw.rounded_rectangle((W // 2 - 220, 165, W // 2 + 220, 227), radius=31, fill=(251, 191, 36, 255))
        tb = draw.textbbox((0, 0), sahne["etiket"], font=_font(26, True))
        draw.text((W // 2 - (tb[2] - tb[0]) // 2, 179), sahne["etiket"], font=_font(26, True), fill=(11, 28, 68))

        f_baslik = _font(62, True)
        satirlar = _satir_sar(draw, sahne["baslik"], f_baslik, 1440)
        y = 280
        for s in satirlar:
            b = draw.textbbox((0, 0), s, font=f_baslik)
            draw.text((W // 2 - (b[2] - b[0]) // 2, y), s, font=f_baslik, fill=(255, 255, 255))
            y += 80

        # Web adresi büyük koyu cam kutu (taşmasız!)
        f_url = _font(34, True)
        ub = draw.textbbox((0, 0), sahne["alt_baslik"], font=f_url)
        u_w = (ub[2] - ub[0]) + 110
        tuval = _cam_kutu(
            (W // 2 - u_w // 2, y + 36, W // 2 + u_w // 2, y + 122),
            20,
            (11, 28, 68, 220),
            (251, 191, 36, 230),
            3,
        )
        draw = ImageDraw.Draw(tuval)
        draw.text((W // 2 - (ub[2] - ub[0]) // 2, y + 57), sahne["alt_baslik"], font=f_url, fill=(251, 191, 36))

        # 4 alt rozet
        ry = y + 170
        rx_bas = W // 2 - 645
        for idx, rozet in enumerate(sahne["rozetler"]):
            x1 = rx_bas + idx * 326
            tuval = _cam_kutu((x1, ry, x1 + 308, ry + 64), 16, (15, 37, 87, 230), (96, 165, 250, 175), 2)
            draw = ImageDraw.Draw(tuval)
            rb = draw.textbbox((0, 0), rozet, font=_font(21, True))
            draw.text((x1 + (308 - (rb[2] - rb[0])) // 2, ry + 18), rozet, font=_font(21, True), fill=(248, 250, 252))
    else:
        sol_x = 68
        sol_w = 585

        # Altın sahne etiketi (gerçek koyu altın şeffaf cam + parlak altın yazı!)
        ef = _font(20, True)
        eb = ImageDraw.Draw(tuval).textbbox((0, 0), sahne["etiket"], font=ef)
        tuval = _cam_kutu(
            (sol_x, 142, sol_x + (eb[2] - eb[0]) + 38, 190),
            24,
            (251, 191, 36, 42),
            (251, 191, 36, 210),
            2,
        )
        draw = ImageDraw.Draw(tuval)
        draw.text((sol_x + 19, 152), sahne["etiket"], font=ef, fill=(253, 224, 71))

        # Ana başlık
        bf = _font(45, True)
        y = 216
        for satir in _satir_sar(draw, sahne["baslik"], bf, sol_w):
            draw.text((sol_x, y), satir, font=bf, fill=(255, 255, 255))
            y += 58

        # Açıklama metni
        af = _font(24, False)
        y += 14
        for satir in _satir_sar(draw, sahne["alt_baslik"], af, sol_w):
            draw.text((sol_x, y), satir, font=af, fill=(203, 213, 225))
            y += 35

        # Özellik rozet kartları (2x2 koyu lacivert cam kart + net beyaz yazı!)
        y += 28
        for i, rozet in enumerate(sahne["rozetler"][:4]):
            col = i % 2
            row = i // 2
            rx = sol_x + col * 296
            ry = y + row * 74
            tuval = _cam_kutu(
                (rx, ry, rx + 284, ry + 58),
                14,
                (17, 42, 92, 220),
                (96, 165, 250, 170),
                2,
            )
            draw = ImageDraw.Draw(tuval)
            draw.ellipse((rx + 15, ry + 21, rx + 29, ry + 35), fill=(251, 191, 36, 255))
            rf = _font(19, True)
            draw.text((rx + 40, ry + 17), rozet[:25], font=rf, fill=(248, 250, 252))

        # Sağda gölgeli tarayıcı penceresi içinde canlı ekran görüntüsü
        shot_w, shot_h = 1152, 760
        shot_x, shot_y = 700, 128
        golge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(golge).rounded_rectangle(
            (shot_x + 10, shot_y + 18, shot_x + shot_w + 10, shot_y + shot_h + 18),
            radius=24,
            fill=(2, 6, 23, 175),
        )
        golge = golge.filter(ImageFilter.GaussianBlur(24))
        tuval = Image.alpha_composite(tuval, golge)

        if sahne["tip"] == "ozellik_kart":
            # Sahne 3: AI Belge Doğrulama Akış Şeması + Korumalı PDF Görseli
            kart = Image.new("RGBA", (shot_w, shot_h), (11, 25, 58, 255))
            kd = ImageDraw.Draw(kart)
            kd.rounded_rectangle((2, 2, shot_w - 3, shot_h - 3), radius=22, fill=(11, 25, 58, 255), outline=(251, 191, 36, 180), width=3)
            kd.text((48, 38), "KAMPÜSEVİM YAPAY ZEKÂ BELGE DOĞRULAMA MOTORU", font=_font(24, True), fill=(251, 191, 36))
            kd.text((48, 74), "Kayıt anında yüklenen her 2 e-Devlet PDF'i 4 aşamalı güvenlik hattından geçer:", font=_font(20, False), fill=(203, 213, 225))

            adim_kutulari = [
                ("1", "e-Devlet PDF Magic-Bytes Kontrolü", "Gerçek PDF imza doğrulaması (%PDF-) ve 5 MB sınır kontrolü. Sahte dosya yüklenemez.", (37, 99, 235)),
                ("2", "Google Gemini Doğrudan PDF Okuma", "Gömülü fontlu YÖK Öğrenci ve Adli Sicil PDF'lerinden Ad-Soyad, Üniversite ve Barkod çıkarımı.", (124, 58, 237)),
                ("3", "Çift Kriterli Otomatik Onay", "Aktif Öğrenci + 'Adli Sicil & Arşiv Kaydı Yoktur' + Ad-Soyad eşleşirse anında onaylanır.", (22, 163, 74)),
                ("4", "İnsan İncelemesi, İtiraz & KVKK Koruması", "Belirsiz belgeler otomatik reddedilmez; yönetici paneline düşer ve gizli klasörde korunur.", (217, 119, 6)),
            ]
            ay = 132
            for num, bsl, acik, renk in adim_kutulari:
                kd.rounded_rectangle((48, ay, shot_w - 48, ay + 132), radius=18, fill=(19, 44, 96, 255), outline=(96, 165, 250, 120), width=2)
                kd.rounded_rectangle((70, ay + 32, 134, ay + 96), radius=16, fill=renk + (255,))
                kd.text((93, ay + 45), num, font=_font(32, True), fill=(255, 255, 255))
                kd.text((158, ay + 24), bsl, font=_font(26, True), fill=(255, 255, 255))
                sy = ay + 64
                for ln in _satir_sar(kd, acik, _font(20, False), shot_w - 230):
                    kd.text((158, sy), ln, font=_font(20, False), fill=(203, 213, 225))
                    sy += 27
                ay += 150
            tuval.alpha_composite(_yuvarlak_kose(kart, 22), (shot_x, shot_y))
        else:
            cerceve = _tarayici_cercevesi(SHOTS[sahne["shot"]], shot_w, shot_h, sahne.get("url", "kampüsevim.com"))
            tuval.alpha_composite(cerceve, (shot_x, shot_y))

    # Alt yayın altyazı bandı (gerçek koyu cam kompozit)
    tuval = _cam_kutu((90, H - 104, W - 90, H - 30), 18, (5, 13, 32, 225), (251, 191, 36, 150), 2)
    draw = ImageDraw.Draw(tuval)
    sf = _font(25, True)
    sb = draw.textbbox((0, 0), sahne["altyazi"], font=sf)
    draw.text((W // 2 - (sb[2] - sb[0]) // 2, H - 82), sahne["altyazi"], font=sf, fill=(248, 250, 252))

    tuval.convert("RGB").save(hedef_png, quality=95)


async def _sesleri_uret(gecici_dir):
    import edge_tts

    ses_dosyalari = []
    for sahne in SAHNELER:
        mp3_yol = gecici_dir / f"{sahne['id']}.mp3"
        comm = edge_tts.Communicate(
            sahne["ses"],
            voice="tr-TR-EmelNeural",
            rate="-3%",
            pitch="-1Hz",
        )
        await comm.save(str(mp3_yol))
        ses_dosyalari.append(mp3_yol)
    return ses_dosyalari


def _sure_olc(ffmpeg, dosya):
    # ffmpeg stderr'dan tam süreyi oku (ffprobe gerekmeden çalışır)
    proc = subprocess.run([ffmpeg, "-i", str(dosya)], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", proc.stderr)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 8.0


def _fon_muzigi_uret(wav_yol, sr=22050):
    """Telifsiz, yumuşak ve modern kurumsal ambient fon müziği (16 sn kesintisiz döngü, ~1 sn'de üretilir)."""
    akorlar = [
        (220.00, 261.63, 329.63, 392.00),  # Am7
        (174.61, 220.00, 261.63, 329.63),  # Fmaj7
        (261.63, 329.63, 392.00, 493.88),  # Cmaj7
        (196.00, 246.94, 293.66, 392.00),  # G6
    ]
    akor_sure = 4.0
    dongu_sure = akor_sure * len(akorlar)  # 16.0 saniye
    n_ornek = int(dongu_sure * sr)
    frames = bytearray(n_ornek * 4)
    pack_into = struct.pack_into
    sin = math.sin
    two_pi = 2.0 * math.pi

    for i in range(n_ornek):
        t = i / sr
        akor_idx = int(t // akor_sure) % len(akorlar)
        lokal_t = t % akor_sure
        env = min(1.0, lokal_t / 0.45) * min(1.0, (akor_sure - lokal_t) / 0.45)

        val = 0.0
        for f in akorlar[akor_idx]:
            val += sin(two_pi * f * t) * 0.14 + sin(two_pi * (f * 0.5) * t) * 0.06
        nabiz = 0.85 + 0.15 * sin(two_pi * t)
        s16 = max(-32767, min(32767, int(val * (0.55 + 0.45 * env) * nabiz * 7200)))
        pack_into("<hh", frames, i * 4, s16, s16)

    with wave.open(str(wav_yol), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def _sinema_html_uret(sesler, hedef_html):
    """
    60 FPS taşınabilir, tek dosya, tam ekran Türkçe sesli Sinema HTML sunumu üretir.
    (Kayıt anında zorunlu .edu.tr + Güncel Öğrenci Belgesi + Adli Sicil PDF dahil 8 sahne!)
    """
    kart_detaylari = [
        [
            ("✓", "#10b981", ".edu.tr E-Posta Doğrulaması", "Yalnızca resmi üniversite e-postasıyla gerçek öğrenci üyeliği."),
            ("🎓", "#fbbf24", "Güncel e-Devlet Öğrenci Belgesi", "Aktif öğrencilik doğrulaması — belge yüklemeden üye olunamaz."),
            ("🛡️", "#38bdf8", "e-Devlet Adli Sicil & Arşiv Kaydı", "Kayıt anında zorunlu PDF yükleme ve yapay zekâ güvenlik kontrolü."),
        ],
        [
            ("🔒", "#10b981", "Yüklemeden Üye Olunamaz", "Kayıt ekranında 2 resmi e-Devlet PDF belgesi zorunlu olarak alınır."),
            ("📄", "#fbbf24", "Güncel Öğrenci Belgesi (PDF)", "e-Devlet / YÖK barkodlu aktif öğrencilik belgesi (magic-bytes korumalı)."),
            ("🛡️", "#38bdf8", "Adli Sicil & Arşiv Belgesi (PDF)", "Adli sicil ve arşiv kaydı ayrı değerlendirilir; kimseyle paylaşılmaz."),
        ],
        [
            ("✨", "#10b981", "Google Gemini Doğrudan PDF Okuma", "Gömülü fontlu tüm e-Devlet PDF'lerini saniyeler içinde birebir okur."),
            ("✅", "#fbbf24", "Temiz Belgelere Otomatik Onay", "Aktif Öğrenci + Adli Sicil Kaydı Yoktur + Ad-Soyad eşleşirse anında onay."),
            ("⚖️", "#38bdf8", "İnsan İncelemesi & KVKK Koruması", "Belirsiz belgeler otomatik reddedilmez; itiraz hakkı ve gizli depolama."),
        ],
        [
            ("📌", "#10b981", "Samsun Tam Konum Pinleri", "Atakum, İlkadım, Canik ve Ballıca'daki ilanları gerçek konumlarıyla keşfet."),
            ("🔍", "#fbbf24", "Canlı Sokak & Site Tamamlama", "Adres yazarken Samsun sokak/site önerileri çıkar; tek tıkla konumu onayla."),
            ("🛰️", "#38bdf8", "OpenStreetMap & Uydu Görünümü", "Detaylı sokak numaraları, uydu görünümü ve Google Haritalar link desteği."),
        ],
        [
            ("💰", "#10b981", "Piyasa Kira & Fiyat Analizi", "KampüsAI her ilanı ilçe kira ortalamasına göre anında kıyaslar."),
            ("🤝", "#fbbf24", "Kişisel Yaşam Tarzı % Uyum", "Sigara, uyku, temizlik, misafir ve bütçeye göre akıllı eşleşme puanı."),
            ("🧾", "#38bdf8", "Depozito & Aidat Şeffaflığı", "Tüm ek masraflar, çoklu galeri ve 30 günlük güncel ilan süresi."),
        ],
        [
            ("🚨", "#10b981", "Kapora / IBAN Dolandırıcılık Kalkanı", "Sohbette şüpheli ödeme ifadesi geçtiğinde anında kırmızı güvenlik uyarısı."),
            ("🧭", "#fbbf24", "Tek Tıkla Google Haritalar Rotası", "İlanın tam konumuna doğrudan yol tarifi ve çevre incelemesi."),
            ("📧", "#38bdf8", "Anlık E-Posta Bildirimi", "Yeni mesaj, soru veya cevap geldiğinde .edu.tr adresine anlık bildirim."),
        ],
        [
            ("🤖", "#10b981", "7/24 KampüsAI Sohbet Asistanı", "Doğal Türkçe sorularla bütçene ve kampüsüne en uygun evleri listeler."),
            ("🔐", "#fbbf24", "2FA Korumalı 6 Sekmeli Yönetim", "Belge kuyruğu, kopya fotoğraf/risk taraması, şikayetler ve işlem günlüğü."),
            ("📱", "#38bdf8", "iPhone & Android PWA + Analytics", "Uygulama gibi ana ekrana eklenir; GA4 & KVKK ziyaretçi analizi hazırdır."),
        ],
        [
            ("🎓", "#10b981", ".edu.tr + Zorunlu Çift PDF", "Yalnızca doğrulanmış aktif üniversite öğrencilerinin güvenli topluluğu."),
            ("✨", "#fbbf24", "Yapay Zekâ & Tam Konum Haritası", "Gemini PDF doğrulama, KampüsAI asistan ve sokak düzeyinde Samsun haritası."),
            ("📞", "#38bdf8", "kampüsevim.com", "Resmî Destek Hattı: 0501 579 50 83 • Tamamen Ücretsiz Öğrenci Platformu."),
        ],
    ]

    slayt_verisi = []
    for idx, (sahne, ses_mp3) in enumerate(zip(SAHNELER, sesler)):
        shot_yolu = SHOTS[sahne["shot"]]
        img_b64 = ""
        if shot_yolu.exists():
            im = Image.open(shot_yolu).convert("RGB")
            im.thumbnail((1160, 760), Image.Resampling.LANCZOS)
            buf = tempfile.SpooledTemporaryFile()
            im.save(buf, format="JPEG", quality=86)
            buf.seek(0)
            img_b64 = "data:image/jpeg;base64," + base64.b64encode(buf.read()).decode("ascii")

        mp3_b64 = "data:audio/mpeg;base64," + base64.b64encode(ses_mp3.read_bytes()).decode("ascii")
        # Başlığı 2 tonlu (beyaz + altın) böl
        kelimeler = sahne["baslik"].split()
        bol = max(1, len(kelimeler) // 2)
        slayt_verisi.append({
            "no": f"{idx + 1:02d}",
            "etiket": sahne["etiket"],
            "baslik1": " ".join(kelimeler[:bol]),
            "baslik2": " ".join(kelimeler[bol:]),
            "url": sahne.get("url", "kampüsevim.com"),
            "altyazi": sahne["altyazi"],
            "kartlar": [
                {"ikon": ic, "renk": rn, "baslik": b, "aciklama": a}
                for (ic, rn, b, a) in kart_detaylari[idx]
            ],
            "img": img_b64,
            "audio": mp3_b64,
        })

    veri_json = json.dumps(slayt_verisi, ensure_ascii=False)
    html_icerik = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>KampüsEvim — 60 FPS Sesli Tanıtım Sineması</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0;font-family:'Segoe UI',system-ui,-apple-system,sans-serif}}
body{{background:#050d20;color:#fff;min-height:100vh;display:flex;align-items:center;justify-content:center;overflow:hidden}}
.stage{{position:relative;width:100vw;height:100vh;background:
  radial-gradient(circle at 82% 24%,rgba(37,99,235,.32),transparent 46%),
  radial-gradient(circle at 15% 85%,rgba(251,191,36,.16),transparent 42%),
  linear-gradient(135deg,#071430 0%,#0d2558 55%,#0b1c44 100%);
  overflow:hidden;display:flex;flex-direction:column;justify-content:center;padding:48px 6vw 110px}}
.stage::before{{content:"";position:absolute;inset:0;background-image:
  linear-gradient(rgba(255,255,255,.035) 1px,transparent 1px),
  linear-gradient(90deg,rgba(255,255,255,.035) 1px,transparent 1px);
  background-size:46px 46px;pointer-events:none}}
.top-pill{{position:absolute;top:26px;right:4vw;z-index:5;background:rgba(8,20,48,.75);border:1px solid rgba(255,255,255,.15);
  backdrop-filter:blur(10px);padding:8px 18px;border-radius:999px;font-size:.9rem;font-weight:700;color:#e2e8f0;display:flex;align-items:center;gap:8px}}
.top-pill span.dot{{width:8px;height:8px;border-radius:50%;background:#fbbf24;box-shadow:0 0 10px #fbbf24}}
.grid{{position:relative;z-index:2;display:grid;grid-template-columns:1.05fr 1.15fr;gap:4vw;align-items:center;max-width:1520px;width:100%;margin:0 auto;
  animation:slideIn .55s cubic-bezier(.22,1,.36,1)}}
@keyframes slideIn{{from{{opacity:0;transform:translateY(16px)}}to{{opacity:1;transform:translateY(0)}}}}
.eyebrow{{display:inline-flex;align-items:center;gap:8px;padding:7px 18px;border-radius:999px;border:1px solid rgba(251,191,36,.55);
  background:rgba(251,191,36,.12);color:#fde047;font-size:.82rem;font-weight:800;letter-spacing:.04em;margin-bottom:20px}}
h1{{font-size:clamp(2rem,3.3vw,3.2rem);line-height:1.12;font-weight:800;margin-bottom:28px;letter-spacing:-.02em}}
h1 .gold{{color:#fbbf24;display:block}}
.cards{{display:flex;flex-direction:column;gap:16px}}
.card{{position:relative;display:flex;align-items:center;gap:16px;padding:18px 22px;border-radius:16px;
  background:rgba(10,25,58,.68);border:1px solid rgba(148,163,184,.18);backdrop-filter:blur(10px);overflow:hidden;
  box-shadow:0 12px 28px rgba(2,6,23,.28)}}
.card::before{{content:"";position:absolute;left:0;top:10px;bottom:10px;width:4px;border-radius:4px;background:var(--accent)}}
.card .ic{{width:44px;height:44px;border-radius:50%;display:flex;align-items:center;justify-content:center;flex-shrink:0;
  font-size:1.25rem;background:rgba(255,255,255,.06);border:2px solid var(--accent)}}
.card h3{{font-size:1.06rem;font-weight:700;margin-bottom:4px;color:#fff}}
.card p{{font-size:.9rem;color:#cbd5e1;line-height:1.45}}
.browser{{border-radius:18px;overflow:hidden;background:#0f172a;border:1px solid rgba(251,191,36,.35);
  box-shadow:0 28px 70px rgba(2,6,23,.65);transform:translateZ(0)}}
.b-bar{{height:38px;background:#0b1736;display:flex;align-items:center;padding:0 14px;gap:8px;border-bottom:1px solid rgba(255,255,255,.08)}}
.b-dot{{width:11px;height:11px;border-radius:50%}}
.b-url{{margin:0 auto;background:rgba(255,255,255,.07);padding:4px 18px;border-radius:8px;font-size:.78rem;color:#cbd5e1}}
.b-body{{overflow:hidden;background:#0f172a;aspect-ratio:16/10}}
.b-body img{{width:100%;height:100%;object-fit:cover;object-position:top center;display:block;animation:kenBurns 12s ease-out forwards}}
@keyframes kenBurns{{from{{transform:scale(1)}}to{{transform:scale(1.06)}}}}
.subtitle{{position:absolute;bottom:86px;left:50%;transform:translateX(-50%);z-index:5;max-width:86vw;
  background:rgba(5,13,32,.84);border:1px solid rgba(251,191,36,.35);padding:10px 24px;border-radius:14px;
  font-size:.98rem;font-weight:600;color:#f8fafc;text-align:center;backdrop-filter:blur(8px)}}
.progress{{position:absolute;left:0;right:0;bottom:0;height:4px;background:rgba(255,255,255,.1);z-index:6}}
.progress-fill{{height:100%;background:linear-gradient(90deg,#38bdf8,#fbbf24);transition:width .25s linear}}
.dock{{position:absolute;bottom:18px;left:50%;transform:translateX(-50%);z-index:6;display:flex;align-items:center;gap:10px;
  background:rgba(8,19,44,.86);border:1px solid rgba(255,255,255,.16);backdrop-filter:blur(12px);
  padding:8px 16px;border-radius:999px;box-shadow:0 14px 36px rgba(0,0,0,.45)}}
.dock button{{background:rgba(255,255,255,.09);color:#f8fafc;border:1px solid rgba(255,255,255,.12);
  padding:6px 14px;border-radius:999px;font-size:.84rem;font-weight:700;cursor:pointer;transition:.18s}}
.dock button:hover{{background:#fbbf24;color:#0b1c44}}
.dots{{display:flex;gap:7px;align-items:center;padding:0 6px}}
.dot-btn{{width:9px;height:9px;border-radius:999px;background:rgba(255,255,255,.28);cursor:pointer;transition:.25s}}
.dot-btn.active{{width:26px;background:#fbbf24}}
.start-overlay{{position:fixed;inset:0;z-index:20;background:rgba(5,13,32,.92);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;text-align:center;padding:24px}}
.start-btn{{background:linear-gradient(135deg,#f5b700,#ffd447);color:#0b1c44;border:none;padding:16px 36px;border-radius:999px;font-size:1.15rem;font-weight:800;cursor:pointer;box-shadow:0 14px 36px rgba(245,183,0,.4)}}
@media(max-width:960px){{.grid{{grid-template-columns:1fr;gap:20px}}.stage{{padding:72px 20px 135px;overflow-y:auto}}}}
</style>
</head>
<body>
<div class="start-overlay" id="startOverlay">
  <div style="font-size:3rem">🎬</div>
  <h2 style="font-size:2rem;font-weight:800">KampüsEvim — Türkçe Sesli Sinema Sunumu</h2>
  <p style="color:#cbd5e1;max-width:560px">Zorunlu .edu.tr + Güncel Öğrenci Belgesi + Adli Sicil PDF doğrulaması, Gemini AI, Tam Konum Samsun Haritası ve 2FA Yönetim Paneli dahil 8 sahneli 60 FPS sunum.</p>
  <button class="start-btn" id="btnStart">▶ Sesli Sunumu Başlat</button>
</div>

<div class="stage" id="stage">
  <div class="top-pill"><span class="dot"></span><span>KampüsEvim | <span id="slideCounter">01 / 08</span></span></div>
  <div id="slideMount"></div>
  <div class="subtitle" id="subtitleBox"></div>
  <div class="dock">
    <button id="btnPrev" title="Önceki">◀</button>
    <button id="btnPlay">Duraklat</button>
    <button id="btnNext" title="Sonraki">▶</button>
    <div class="dots" id="dots"></div>
    <button id="btnRestart">Başa Sar</button>
    <button id="btnMute">Ses: Açık</button>
    <button id="btnFs">Tam Ekran</button>
  </div>
  <div class="progress"><div class="progress-fill" id="progressFill" style="width:0%"></div></div>
</div>

<script>
const SLIDES = {veri_json};
let idx = 0, playing = false, muted = false, audioEl = new Audio(), progTimer = null;

const mount = document.getElementById('slideMount');
const counter = document.getElementById('slideCounter');
const subBox = document.getElementById('subtitleBox');
const dotsEl = document.getElementById('dots');
const progFill = document.getElementById('progressFill');
const btnPlay = document.getElementById('btnPlay');
const btnMute = document.getElementById('btnMute');

function renderDots(){{
  dotsEl.innerHTML = '';
  SLIDES.forEach((_, i) => {{
    const d = document.createElement('div');
    d.className = 'dot-btn' + (i === idx ? ' active' : '');
    d.onclick = () => goTo(i, true);
    dotsEl.appendChild(d);
  }});
}}

function goTo(i, autoPlay){{
  idx = (i + SLIDES.length) % SLIDES.length;
  const s = SLIDES[idx];
  counter.textContent = `${{s.no}} / ${{String(SLIDES.length).padStart(2,'0')}}`;
  subBox.textContent = s.altyazi;
  renderDots();
  mount.innerHTML = `
    <div class="grid">
      <div>
        <div class="eyebrow">● ${{s.etiket}}</div>
        <h1>${{s.baslik1}} <span class="gold">${{s.baslik2}}</span></h1>
        <div class="cards">
          ${{s.kartlar.map(k => `
            <div class="card" style="--accent:${{k.renk}}">
              <div class="ic">${{k.ikon}}</div>
              <div><h3>${{k.baslik}}</h3><p>${{k.aciklama}}</p></div>
            </div>`).join('')}}
        </div>
      </div>
      <div class="browser">
        <div class="b-bar">
          <span class="b-dot" style="background:#ef4444"></span>
          <span class="b-dot" style="background:#f59e0b"></span>
          <span class="b-dot" style="background:#22c55e"></span>
          <div class="b-url">🔒 https://${{s.url}}</div>
        </div>
        <div class="b-body"><img src="${{s.img}}" alt="${{s.baslik1}}"></div>
      </div>
    </div>`;
  audioEl.pause();
  audioEl.src = s.audio;
  audioEl.muted = muted;
  clearInterval(progTimer);
  progFill.style.width = ((idx / SLIDES.length) * 100) + '%';
  if (autoPlay) {{
    playing = true;
    btnPlay.textContent = 'Duraklat';
    audioEl.play().catch(()=>{{}});
    progTimer = setInterval(() => {{
      if (audioEl.duration) {{
        const frac = (idx + (audioEl.currentTime / audioEl.duration)) / SLIDES.length;
        progFill.style.width = Math.min(100, frac * 100) + '%';
      }}
    }}, 120);
  }}
}}

audioEl.onended = () => {{
  if (playing && idx < SLIDES.length - 1) setTimeout(() => goTo(idx + 1, true), 550);
  else if (idx === SLIDES.length - 1) {{ playing = false; btnPlay.textContent = 'Oynat'; progFill.style.width = '100%'; }}
}};

document.getElementById('btnStart').onclick = () => {{
  document.getElementById('startOverlay').style.display = 'none';
  goTo(0, true);
}};
btnPlay.onclick = () => {{
  if (playing) {{ playing = false; audioEl.pause(); btnPlay.textContent = 'Devam Et'; }}
  else {{ playing = true; audioEl.play().catch(()=>{{}}); btnPlay.textContent = 'Duraklat'; }}
}};
document.getElementById('btnPrev').onclick = () => goTo(idx - 1, true);
document.getElementById('btnNext').onclick = () => goTo(idx + 1, true);
document.getElementById('btnRestart').onclick = () => goTo(0, true);
btnMute.onclick = () => {{ muted = !muted; audioEl.muted = muted; btnMute.textContent = muted ? 'Ses: Kapalı' : 'Ses: Açık'; }};
document.getElementById('btnFs').onclick = () => {{
  if (!document.fullscreenElement) document.documentElement.requestFullscreen().catch(()=>{{}});
  else document.exitFullscreen().catch(()=>{{}});
}};
document.addEventListener('keydown', e => {{
  if (e.key === 'ArrowRight') goTo(idx + 1, true);
  else if (e.key === 'ArrowLeft') goTo(idx - 1, true);
  else if (e.key === ' ') {{ e.preventDefault(); btnPlay.click(); }}
}});
</script>
</body>
</html>"""
    Path(hedef_html).write_text(html_icerik, encoding="utf-8")


def main():
    ffmpeg = _ffmpeg_bul()
    print(f"🎬 FFmpeg bulundu: {ffmpeg}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        print("🎙️ 1/4 — Türkçe stüdyo seslendirme üretiliyor (tr-TR-EmelNeural)...")
        sesler = asyncio.run(_sesleri_uret(tmp_dir))

        print("🖼️ 2/4 — 8 adet Full HD 1920x1080 tanıtım sahnesi çiziliyor...")
        klip_yollari = []
        toplam_sure = 0.0

        for idx, (sahne, ses_mp3) in enumerate(zip(SAHNELER, sesler)):
            png_yol = tmp_dir / f"{sahne['id']}.png"
            _sahne_gorseli_uret(sahne, png_yol)

            # İlk sahneden yeni kapak posterini kaydet
            if idx == 0:
                poster_hedef = PROJE_DIZIN / "media" / "tanitim" / "kampusevim_poster.jpg"
                poster_hedef.parent.mkdir(parents=True, exist_ok=True)
                Image.open(png_yol).resize((1280, 720), Image.Resampling.LANCZOS).save(poster_hedef, quality=88)

            ses_sure = _sure_olc(ffmpeg, ses_mp3)
            klip_sure = ses_sure + 0.95
            toplam_sure += klip_sure

            klip_mp4 = tmp_dir / f"klip_{idx:02d}.mp4"
            # Sabit tam 1920x1080 çerçeve (hiçbir yazı veya kart dışa taşmaz!) + yumuşak geçiş + stüdyo ses masteringi
            vf = (
                f"scale=1920:1080:flags=lanczos,"
                f"fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.5, klip_sure - 0.35):.2f}:d=0.35"
            )
            af = (
                "adelay=350|350,apad=pad_dur=0.6,"
                "highpass=f=75,equalizer=f=220:t=q:w=1.2:g=2.5,equalizer=f=3200:t=q:w=1.5:g=1.8,"
                "acompressor=threshold=-18dB:ratio=2.8:attack=15:release=140,volume=1.35"
            )
            subprocess.check_call([
                ffmpeg, "-y", "-loglevel", "error",
                "-loop", "1", "-framerate", "30", "-i", str(png_yol),
                "-i", str(ses_mp3),
                "-vf", vf,
                "-af", af,
                "-t", f"{klip_sure:.2f}",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(klip_mp4),
            ])
            klip_yollari.append(klip_mp4)
            print(f"   ✅ Sahne {idx + 1}/8 hazır ({klip_sure:.1f} sn)")

        print("🎵 3/4 — Telifsiz kurumsal fon müziği üretiliyor ve miksleniyor...")
        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in klip_yollari), encoding="utf-8")

        birlesik_mp4 = tmp_dir / "birlesik.mp4"
        subprocess.check_call([
            ffmpeg, "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", str(birlesik_mp4),
        ])

        muzik_wav = tmp_dir / "fon_muzik.wav"
        _fon_muzigi_uret(muzik_wav)

        fullhd_hedef = PROJE_DIZIN / "KampusEvim_Tanitim_FullHD.mp4"
        fade_out_bas = max(1.0, toplam_sure - 2.2)
        subprocess.check_call([
            ffmpeg, "-y", "-loglevel", "error",
            "-i", str(birlesik_mp4),
            "-stream_loop", "-1", "-i", str(muzik_wav),
            "-filter_complex",
            f"[1:a]atrim=0:{toplam_sure:.2f},afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out_bas:.2f}:d=2.0,volume=0.22[bg];"
            "[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I=-15:TP=-1.5:LRA=9[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(fullhd_hedef),
        ])

        print("🌐 4/4 — Ana sayfa için hızlı web sürümü (720p +faststart) sıkıştırılıyor...")
        web_hedef = PROJE_DIZIN / "media" / "tanitim" / "kampusevim_tanitim.mp4"
        web_hedef.parent.mkdir(parents=True, exist_ok=True)
        subprocess.check_call([
            ffmpeg, "-y", "-loglevel", "error",
            "-i", str(fullhd_hedef),
            "-vf", "scale=1280:720:flags=lanczos",
            "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(web_hedef),
        ])

        sinema_html = PROJE_DIZIN / "KampusEvim_Tanitim_Sinema.html"
        _sinema_html_uret(sesler, sinema_html)

        dk = int(toplam_sure // 60)
        sn = int(toplam_sure % 60)
        print("\n🎉 TAMAMLANDI!")
        print(f"   ⏱️ Toplam Süre : {dk:02d}:{sn:02d}")
        print(f"   🎞️ 60fps Sinema: {sinema_html} ({sinema_html.stat().st_size / (1024*1024):.1f} MB)")
        print(f"   🎥 Full HD MP4 : {fullhd_hedef} ({fullhd_hedef.stat().st_size / (1024*1024):.1f} MB)")
        print(f"   🌐 Web AnaSayfa: {web_hedef} ({web_hedef.stat().st_size / (1024*1024):.1f} MB)")
        print(f"   🖼️ Kapak Poster: {PROJE_DIZIN / 'media' / 'tanitim' / 'kampusevim_poster.jpg'}")


if __name__ == "__main__":
    main()
