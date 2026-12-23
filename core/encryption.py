"""
KampüsEvim — KVKK Uyumlu Kişisel Veri & Hassas Belge Şifreleme Modülü
- AES-128-CBC + HMAC-SHA256 (Fernet) ile veritabanı alanları ve PDF dosyalarını diskte şifreli saklar.
- Anahtar: .env içindeki FIELD_ENCRYPTION_KEY (tanımlı değilse SECRET_KEY üzerinden PBKDF2-HMAC-SHA256 ile türetilir).
- Geriye dönük uyumludur: eski şifresiz veriler okunabilir, yeni yazılan veya `verileri_sifrele` komutuyla
  işlenen tüm veriler ve PDF dosyaları diskte okunamaz şifreli biçime dönüştürülür.
"""

import base64
from functools import lru_cache
import hashlib
import hmac
import logging
import os

from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)

DOSYA_ONEK = b'KE_ENC_V1:'
METIN_ONEK = 'enc:v1:'


def _anahtar_kaynagi():
    ham = getattr(settings, 'FIELD_ENCRYPTION_KEY', '') or os.environ.get('FIELD_ENCRYPTION_KEY', '')
    if ham:
        return ham.encode('utf-8')
    return (getattr(settings, 'SECRET_KEY', 'kampusevim-default-key') or 'kampusevim-default-key').encode('utf-8')


@lru_cache(maxsize=4)
def _anahtar_baytlari_onbellekli(kaynak):
    return hashlib.pbkdf2_hmac('sha256', kaynak, b'kampusevim-kvkk-aes-salt-v1', 120_000, dklen=32)


def _anahtar_baytlari():
    return _anahtar_baytlari_onbellekli(_anahtar_kaynagi())


@lru_cache(maxsize=4)
def _fernet_onbellekli(kaynak):
    try:
        from cryptography.fernet import Fernet
        fernet_key = base64.urlsafe_b64encode(_anahtar_baytlari_onbellekli(kaynak))
        return Fernet(fernet_key)
    except Exception:
        return None


def _fernet_al():
    return _fernet_onbellekli(_anahtar_kaynagi())


def _yedek_stream_xor(veri, nonce, anahtar):
    """cryptography yüklü olmayan ortamlarda PBKDF2+SHA256-CTR akış şifresi (yedek)."""
    cikti = bytearray(len(veri))
    blok_no = 0
    pos = 0
    while pos < len(veri):
        maske = hashlib.sha256(anahtar + nonce + blok_no.to_bytes(4, 'big')).digest()
        bitis = min(pos + len(maske), len(veri))
        for i in range(pos, bitis):
            cikti[i] = veri[i] ^ maske[i - pos]
        pos = bitis
        blok_no += 1
    return bytes(cikti)


def bayt_sifrele(ham_bayt):
    """Ham dosya/PDF baytlarını AES/Fernet ile kimlik doğrulamalı olarak şifreler."""
    if not ham_bayt:
        return b''
    ham_bayt = bytes(ham_bayt)
    if ham_bayt.startswith(DOSYA_ONEK):
        return ham_bayt

    f = _fernet_al()
    if f is not None:
        return DOSYA_ONEK + b'F:' + f.encrypt(ham_bayt)

    # Yedek kimlik doğrulamalı şifreleme (HMAC-SHA256 + SHA256-CTR)
    anahtar = _anahtar_baytlari()
    nonce = os.urandom(16)
    sifreli = _yedek_stream_xor(ham_bayt, nonce, anahtar)
    etiket = hmac.new(anahtar, nonce + sifreli, hashlib.sha256).digest()
    return DOSYA_ONEK + b'S:' + nonce + etiket + sifreli


def bayt_coz(veri):
    """Şifreli dosya baytlarını RAM içinde çözer; eski şifresiz dosyaları aynen döndürür."""
    if not veri:
        return b''
    veri = bytes(veri)
    if not veri.startswith(DOSYA_ONEK):
        return veri

    govde = veri[len(DOSYA_ONEK):]
    if govde.startswith(b'F:'):
        f = _fernet_al()
        if f is None:
            raise RuntimeError("Şifreli belgeyi çözmek için cryptography paketi gereklidir.")
        return f.decrypt(govde[2:])

    if govde.startswith(b'S:'):
        parca = govde[2:]
        nonce, etiket, sifreli = parca[:16], parca[16:48], parca[48:]
        anahtar = _anahtar_baytlari()
        beklenen = hmac.new(anahtar, nonce + sifreli, hashlib.sha256).digest()
        if not hmac.compare_digest(etiket, beklenen):
            raise ValueError("Şifreli belge bütünlük doğrulaması başarısız.")
        return _yedek_stream_xor(sifreli, nonce, anahtar)

    return veri


def metin_sifrele(deger):
    """Kişisel metin alanlarını (telefon, barkod, ad-soyad vb.) veritabanı için şifreler."""
    if deger is None:
        return None
    s = str(deger)
    if not s or s.startswith(METIN_ONEK):
        return s
    sifreli_bayt = bayt_sifrele(s.encode('utf-8'))
    return METIN_ONEK + base64.urlsafe_b64encode(sifreli_bayt).decode('ascii')


def metin_coz(deger):
    """Veritabanından okunan şifreli metni çözer; eski düz metinleri aynen döndürür."""
    if deger is None:
        return None
    s = str(deger)
    if not s.startswith(METIN_ONEK):
        return s
    try:
        ham_sifreli = base64.urlsafe_b64decode(s[len(METIN_ONEK):].encode('ascii'))
        return bayt_coz(ham_sifreli).decode('utf-8')
    except Exception:
        logger.warning("Şifreli metin alanı çözülemedi (anahtar değişmiş olabilir).")
        return ''


class EncryptedCharField(models.CharField):
    """
    Şeffaf şifreli CharField:
    - Veritabanına yazılırken otomatik AES/Fernet şifrelenir (`enc:v1:...`).
    - Python/Django tarafından okunurken otomatik düz metne çözülür.
    - Admin / form / şablon kodunda hiçbir değişiklik gerektirmez.
    """

    def __init__(self, *args, **kwargs):
        # Şifreli metin ~140-220 karakter yer kaplar; veritabanı sütunu en az 255 olsun
        kwargs['max_length'] = max(kwargs.get('max_length', 255), 255)
        super().__init__(*args, **kwargs)

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or value == '':
            return value
        return metin_sifrele(value)

    def from_db_value(self, value, expression, connection):
        if value is None or value == '':
            return value
        return metin_coz(value)

    def to_python(self, value):
        value = super().to_python(value)
        if value is None or value == '':
            return value
        return metin_coz(value)
