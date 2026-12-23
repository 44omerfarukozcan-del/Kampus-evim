from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from core.image_utils import gorsel_dosyasini_optimize_et


class Command(BaseCommand):
    help = "Mevcut profil ve ilan fotoğraflarını mobil hız için otomatik sıkıştırır."

    def handle(self, *args, **options):
        media_root = Path(settings.MEDIA_ROOT)
        hedefler = [
            (media_root / 'profil_resimleri', 480, 82, 35),
            (media_root / 'ilan_resimleri', 1280, 82, 90),
        ]
        toplam_islenen = 0
        toplam_kazanc = 0

        for klasor, max_kenar, kalite, min_kb in hedefler:
            if not klasor.exists():
                continue
            for dosya in klasor.rglob('*'):
                if not dosya.is_file():
                    continue
                if dosya.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp'):
                    continue
                ok, eski, yeni = gorsel_dosyasini_optimize_et(
                    dosya, max_kenar=max_kenar, kalite=kalite, min_boyut_kb=min_kb
                )
                if ok and eski > yeni:
                    toplam_islenen += 1
                    toplam_kazanc += (eski - yeni)

        self.stdout.write(
            self.style.SUCCESS(
                f"Görsel optimizasyonu tamamlandı: {toplam_islenen} görsel küçültüldü, "
                f"{toplam_kazanc / 1024:.1f} KB tasarruf sağlandı."
            )
        )
