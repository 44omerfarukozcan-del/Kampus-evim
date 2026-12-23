import hashlib
import logging
import os
import time
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage

from .encryption import bayt_sifrele

logger = logging.getLogger(__name__)


class EncryptedPrivateDocStorage(FileSystemStorage):
    """
    Hassas e-Devlet belgelerini (Öğrenci Belgesi & Adli Sicil PDF) herkese açık /media/
    dışındaki özel klasöre diske yazmadan önce AES/Fernet ile şifreleyerek kaydeder.
    """

    def _save(self, name, content):
        try:
            content.seek(0)
        except Exception:
            pass
        ham_bayt = content.read()
        sifreli_icerik = ContentFile(bayt_sifrele(ham_bayt))
        return super()._save(name, sifreli_icerik)


# Hassas belgeler (Adli Sicil & Öğrenci Belgesi) herkese açık /media/ dışındaki özel klasörde ŞİFRELİ saklanır
PRIVATE_UPLOAD_ROOT = getattr(settings, 'PRIVATE_UPLOAD_ROOT', Path(settings.BASE_DIR) / 'private_uploads')
os.makedirs(PRIVATE_UPLOAD_ROOT, exist_ok=True)
private_doc_storage = EncryptedPrivateDocStorage(location=str(PRIVATE_UPLOAD_ROOT))

# İzin verilen görsel sihirli baytları (magic bytes)
IMAGE_MAGIC_SIGNATURES = (
    b'\xff\xd8\xff',        # JPEG
    b'\x89PNG\r\n\x1a\n',   # PNG
    b'RIFF',                # WEBP (RIFF....WEBP)
    b'GIF87a',              # GIF87a
    b'GIF89a',              # GIF89a
)


def dosya_ilk_baytlar(dosya, adet=16):
    """Yüklenen dosyanın ilk baytlarını konumunu bozmadan okur."""
    if not dosya:
        return b''
    pos = None
    try:
        pos = dosya.tell()
    except Exception:
        pass
    try:
        dosya.seek(0)
        head = dosya.read(adet)
    finally:
        try:
            dosya.seek(pos if pos is not None else 0)
        except Exception:
            pass
    return head or b''


def pdf_magic_dogrula(dosya, maks_mb=5):
    """
    PDF yüklemelerinde uzantı, MIME türü, boyut ve gerçek '%PDF-' içerik imzasını doğrular.
    Dönüş: (gecerli_mi: bool, hata_mesaji: str)
    """
    if not dosya:
        return False, "Lütfen bir PDF dosyası seçin."
    ad = (getattr(dosya, 'name', '') or '').lower()
    if not ad.endswith('.pdf'):
        return False, "Yalnızca e-Devlet'ten alınan PDF (.pdf) belgeleri kabul edilir."
    if dosya.size > maks_mb * 1024 * 1024:
        return False, f"Dosya boyutu en fazla {maks_mb} MB olabilir."
    if dosya.size < 10:
        return False, "Yüklenen PDF dosyası geçersiz veya boş görünüyor."

    ctype = (getattr(dosya, 'content_type', '') or '').lower()
    if ctype and ctype not in ('application/pdf', 'application/octet-stream', 'application/x-pdf'):
        return False, "Dosyanın MIME türü geçerli bir PDF belgesiyle eşleşmiyor."

    head = dosya_ilk_baytlar(dosya, 8)
    if not head.startswith(b'%PDF-'):
        return False, "Dosya içeriği geçerli bir PDF belgesi değil (imza doğrulaması başarısız)."
    return True, ""


def gorsel_magic_dogrula(dosya, maks_mb=6):
    """Görsel yüklemelerinde uzantı, MIME, boyut ve magic bytes doğrulaması yapar."""
    if not dosya:
        return False, "Görsel seçilmedi."
    ad = (getattr(dosya, 'name', '') or '').lower()
    if not ad.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif')):
        return False, "Sadece JPG, PNG veya WEBP görselleri yüklenebilir."
    if dosya.size > maks_mb * 1024 * 1024:
        return False, f"Görsel boyutu en fazla {maks_mb} MB olabilir."
    ctype = (getattr(dosya, 'content_type', '') or '').lower()
    if ctype and not ctype.startswith('image/'):
        return False, "Geçersiz görsel içerik türü."

    head = dosya_ilk_baytlar(dosya, 12)
    if not any(head.startswith(sig) for sig in IMAGE_MAGIC_SIGNATURES):
        return False, "Görsel içeriği bozuk veya geçersiz dosya formatı."
    if head.startswith(b'RIFF') and b'WEBP' not in head:
        return False, "Geçersiz WEBP görsel dosyası."
    return True, ""


def dosya_sha256_hesapla(dosya):
    """Kopyalanmış fotoğraf ve mükerrer belge tespiti için SHA-256 parmak izi üretir."""
    if not dosya:
        return ''
    pos = None
    try:
        pos = dosya.tell()
    except Exception:
        pass
    h = hashlib.sha256()
    try:
        dosya.seek(0)
        for chunk in iter(lambda: dosya.read(65536), b''):
            h.update(chunk)
    except Exception:
        return ''
    finally:
        try:
            dosya.seek(pos if pos is not None else 0)
        except Exception:
            pass
    return h.hexdigest()


def istemci_ip_getir(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '').strip() or '0.0.0.0'


# --- BRUTE-FORCE GİRİŞ HIZ SINIRLAYICI ---
def _giris_cache_anahtari(request, kimlik):
    ip = istemci_ip_getir(request)
    raw = f"{ip}|{(kimlik or '').lower().strip()}"
    return "ke_login_fail_" + hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]


def giris_engelli_mi(request, kimlik):
    """15 dakikada 5 başarısız giriş denemesinden sonra geçici kilit uygular."""
    anahtar = _giris_cache_anahtari(request, kimlik)
    veri = cache.get(anahtar)
    if not veri:
        return False, 0
    if veri.get('sayi', 0) >= 5:
        kalan = max(1, int(veri.get('bitis', time.time()) - time.time()))
        return True, kalan
    return False, 0


def giris_hata_kaydet(request, kimlik):
    anahtar = _giris_cache_anahtari(request, kimlik)
    simdi = time.time()
    pencere = 15 * 60
    veri = cache.get(anahtar) or {'sayi': 0, 'bitis': simdi + pencere}
    veri['sayi'] = veri.get('sayi', 0) + 1
    veri['bitis'] = simdi + pencere
    cache.set(anahtar, veri, timeout=pencere)
    return veri['sayi']


def giris_hata_temizle(request, kimlik):
    cache.delete(_giris_cache_anahtari(request, kimlik))


# --- YÖNETİCİ İŞLEM GEÇMİŞİ (AUDIT LOG) ---
def yonetici_islem_logla(yonetici, islem, hedef_tipi='', hedef_id='', detay='', request=None):
    from .models import YoneticiIslemKaydi
    try:
        ip = istemci_ip_getir(request) if request else ''
        YoneticiIslemKaydi.objects.create(
            yonetici=yonetici if (yonetici and getattr(yonetici, 'is_authenticated', False)) else None,
            islem=islem[:120],
            hedef_tipi=hedef_tipi[:50],
            hedef_id=str(hedef_id)[:40],
            detay=(detay or '')[:1000],
            ip_adresi=ip[:45],
        )
    except Exception:
        logger.exception("Yönetici işlem kaydı yazılamadı.")


def yonetici_yetkili_mi(user, gerekli_roller=None):
    """Rol bazlı yönetici yetki kontrolü."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or getattr(user, 'yonetici_rolu', 'YOK') == 'SUPER':
        return True
    if not user.is_staff:
        return False
    if not gerekli_roller:
        return True
    rol = getattr(user, 'yonetici_rolu', 'SUPER')
    # Eski staff hesapları geriye dönük uyumluluk için SUPER sayılır
    if rol == 'YOK' and user.is_staff:
        return True
    return rol in gerekli_roller
