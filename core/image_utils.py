"""
KampüsEvim — Otomatik Mobil Görsel Sıkıştırma & EXIF Yön Düzeltme Yardımcıları
- Profil fotoğraflarını en fazla 480x480 px (~15-35 KB) yapar.
- İlan kapak ve galeri fotoğraflarını en fazla 1280x1280 px (~60-120 KB) yapar.
- iPhone/Android dikey fotoğraflarının EXIF yönünü korur.
"""

import os
from pathlib import Path


def gorsel_dosyasini_optimize_et(dosya_yolu, max_kenar=1280, kalite=82, min_boyut_kb=60):
    """Disk üzerindeki görseli boyut ve dosya ağırlığı açısından güvenli şekilde optimize eder."""
    if not dosya_yolu:
        return False, 0, 0
    yol = Path(dosya_yolu)
    if not yol.exists() or not yol.is_file():
        return False, 0, 0
    if 'default.png' in yol.name.lower():
        return False, 0, 0

    eski_boyut = yol.stat().st_size
    try:
        from PIL import Image, ImageOps
    except Exception:
        return False, eski_boyut, eski_boyut

    try:
        with Image.open(yol) as im:
            im = ImageOps.exif_transpose(im)
            w, h = im.size
            buyuk_mu = max(w, h) > max_kenar
            agir_mi = eski_boyut > (min_boyut_kb * 1024)
            if not buyuk_mu and not agir_mi:
                return False, eski_boyut, eski_boyut

            if buyuk_mu:
                im.thumbnail((max_kenar, max_kenar), Image.Resampling.LANCZOS)

            uzanti = yol.suffix.lower()
            gecici = yol.with_suffix(yol.suffix + '.opt_tmp')
            if uzanti in ('.jpg', '.jpeg'):
                im.convert('RGB').save(gecici, format='JPEG', quality=kalite, optimize=True, progressive=True)
            elif uzanti == '.webp':
                im.save(gecici, format='WEBP', quality=kalite, method=4)
            elif uzanti == '.png':
                if im.mode in ('RGBA', 'LA') or ('transparency' in im.info):
                    im.save(gecici, format='PNG', optimize=True)
                else:
                    im.convert('RGB').save(gecici, format='JPEG', quality=kalite, optimize=True, progressive=True)
            else:
                return False, eski_boyut, eski_boyut

        yeni_boyut = gecici.stat().st_size
        if yeni_boyut > 0 and (yeni_boyut < eski_boyut or buyuk_mu):
            os.replace(gecici, yol)
            return True, eski_boyut, yeni_boyut
        else:
            gecici.unlink(missing_ok=True)
            return False, eski_boyut, eski_boyut
    except Exception:
        try:
            gecici = yol.with_suffix(yol.suffix + '.opt_tmp')
            if gecici.exists():
                gecici.unlink(missing_ok=True)
        except Exception:
            pass
        return False, eski_boyut, eski_boyut
