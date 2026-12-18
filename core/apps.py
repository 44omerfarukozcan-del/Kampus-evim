from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        from django.contrib.auth.signals import user_logged_in
        from .middleware import tek_cihaz_oturum_kaydet

        user_logged_in.connect(
            tek_cihaz_oturum_kaydet,
            dispatch_uid='kampusevim_tek_cihaz_oturum',
        )
