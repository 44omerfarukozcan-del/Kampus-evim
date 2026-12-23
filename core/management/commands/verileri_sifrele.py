import os
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from core.encryption import DOSYA_ONEK, bayt_sifrele
from core.models import Kullanici, KullaniciProfili, OgrenciBelgesi, SicilBelgesi


class Command(BaseCommand):
    help = "Mevcut tüm hassas PDF belgelerini ve kişisel veritabanı alanlarını AES/Fernet ile diskte şifreler."

    def handle(self, *args, **options):
        sifrelenen_pdf = 0
        sifrelenen_alan = 0

        # 1) Öğrenci belgeleri PDF dosyaları + şifreli alanlar
        for ob in OgrenciBelgesi.objects.all():
            if ob.dosya and not ob.icerik_temizlendi and os.path.exists(ob.dosya.path):
                with open(ob.dosya.path, 'rb') as f:
                    ham = f.read()
                if ham and not ham.startswith(DOSYA_ONEK):
                    with open(ob.dosya.path, 'wb') as f:
                        f.write(bayt_sifrele(ham))
                    sifrelenen_pdf += 1
            ob.save(update_fields=['barkod_no', 'cikarilan_ad_soyad'])
            sifrelenen_alan += 1

        # 2) Adli sicil belgeleri (eski /media/ kopyalarını private_uploads'a şifreli taşı!)
        for sb in SicilBelgesi.objects.all():
            if sb.dosya and not sb.private_dosya and os.path.exists(sb.dosya.path):
                with open(sb.dosya.path, 'rb') as f:
                    ham = f.read()
                ad = os.path.basename(sb.dosya.name)
                sb.private_dosya.save(ad, ContentFile(ham), save=False)
                sb.dosya.delete(save=False)
                sb.dosya = None
                sifrelenen_pdf += 1
            elif sb.private_dosya and not sb.icerik_temizlendi and os.path.exists(sb.private_dosya.path):
                with open(sb.private_dosya.path, 'rb') as f:
                    ham = f.read()
                if ham and not ham.startswith(DOSYA_ONEK):
                    with open(sb.private_dosya.path, 'wb') as f:
                        f.write(bayt_sifrele(ham))
                    sifrelenen_pdf += 1
            sb.save()
            sifrelenen_alan += 1

        # 3) Telefon numaralarını şifreli olarak yeniden yaz
        for u in Kullanici.objects.exclude(telefon_numarasi_dogrulama=''):
            u.save(update_fields=['telefon_numarasi_dogrulama'])
            sifrelenen_alan += 1

        for p in KullaniciProfili.objects.exclude(telefon_numarasi__isnull=True).exclude(telefon_numarasi=''):
            p.save(update_fields=['telefon_numarasi'])
            sifrelenen_alan += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"🔐 Şifreleme tamamlandı: {sifrelenen_pdf} PDF belgesi diskte AES/Fernet ile şifrelendi, "
                f"{sifrelenen_alan} kişisel veri kaydı şifreli olarak güncellendi."
            )
        )
