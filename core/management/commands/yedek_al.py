import gzip
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "SQLite veritabanını bütünlük testi yaparak backups/ klasörüne sıkıştırılmış yedekler."

    def add_arguments(self, parser):
        parser.add_argument('--keep', type=int, default=14, help='Saklanacak son yedek sayısı (varsayılan: 14)')

    def handle(self, *args, **options):
        db_path = Path(settings.DATABASES['default']['NAME'])
        if not db_path.exists():
            self.stderr.write(self.style.ERROR(f"Veritabanı bulunamadı: {db_path}"))
            return

        # Bütünlük kontrolü (PRAGMA integrity_check)
        conn = sqlite3.connect(str(db_path))
        try:
            check = conn.execute("PRAGMA integrity_check;").fetchone()
            if not check or check[0] != 'ok':
                self.stderr.write(self.style.ERROR(f"Veritabanı bütünlük hatası: {check}"))
                return
        finally:
            conn.close()

        backup_dir = Path(settings.BASE_DIR) / 'backups'
        backup_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        tmp_copy = backup_dir / f"db_backup_{ts}.sqlite3"
        gz_path = backup_dir / f"db_backup_{ts}.sqlite3.gz"

        # Online güvenli SQLite backup API kullanımı
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(tmp_copy))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        with open(tmp_copy, 'rb') as f_in, gzip.open(gz_path, 'wb', compresslevel=6) as f_out:
            shutil.copyfileobj(f_in, f_out)
        tmp_copy.unlink(missing_ok=True)

        # Geri yükleme testi (sıkıştırılmış dosya okunabilir mi?)
        with gzip.open(gz_path, 'rb') as test_gz:
            header = test_gz.read(16)
            if not header.startswith(b'SQLite format 3'):
                self.stderr.write(self.style.ERROR("Yedek geri yükleme doğrulaması başarısız!"))
                return

        # Eski yedekleri temizle
        keep = max(1, int(options.get('keep') or 14))
        backups = sorted(backup_dir.glob('db_backup_*.sqlite3.gz'), key=os.path.getmtime, reverse=True)
        for old in backups[keep:]:
            old.unlink(missing_ok=True)

        size_kb = gz_path.stat().st_size / 1024
        self.stdout.write(self.style.SUCCESS(f"Yedek başarıyla oluşturuldu ve doğrulandı: {gz_path} ({size_kb:.1f} KB)"))
