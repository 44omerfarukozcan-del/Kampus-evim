from django.conf import settings


def analitik_ayarlari(request):
    """Şablonlara Google Analytics 4 ölçüm kimliğini ve Google Search Console doğrulamasını aktarır."""
    return {
        'GA_MEASUREMENT_ID': getattr(settings, 'GA_MEASUREMENT_ID', ''),
        'GOOGLE_SITE_VERIFICATION': getattr(settings, 'GOOGLE_SITE_VERIFICATION', ''),
    }
