from django.conf import settings


def analitik_ayarlari(request):
    """Şablonlara Google Analytics 4 ölçüm kimliğini güvenli biçimde aktarır."""
    return {
        'GA_MEASUREMENT_ID': getattr(settings, 'GA_MEASUREMENT_ID', ''),
    }
