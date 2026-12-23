from django.apps import AppConfig


def _sqlite_wal_aktif_et(sender, connection, **kwargs):
    """SQLite için kilitsiz bağlantı ayarlarını uygular (journal_mode=WAL diskte kalıcıdır, her bağlantıda tekrar yazılmaz)."""
    if connection.vendor == 'sqlite':
        try:
            with connection.cursor() as cursor:
                cursor.execute('PRAGMA busy_timeout=20000;')
                cursor.execute('PRAGMA synchronous=NORMAL;')
                cursor.execute('PRAGMA temp_store=MEMORY;')
                cursor.execute('PRAGMA cache_size=-32000;')
                cursor.execute('PRAGMA mmap_size=134217728;')
        except Exception:
            pass


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        from django.contrib.auth.signals import user_logged_in
        from django.db.backends.signals import connection_created
        from .middleware import tek_cihaz_oturum_kaydet

        user_logged_in.connect(
            tek_cihaz_oturum_kaydet,
            dispatch_uid='kampusevim_tek_cihaz_oturum',
        )
        connection_created.connect(
            _sqlite_wal_aktif_et,
            dispatch_uid='kampusevim_sqlite_wal',
        )
