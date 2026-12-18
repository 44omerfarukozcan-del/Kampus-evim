import logging
import threading
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)


def _site_url_olustur(request, path):
    """İstekten tam URL üretir; request yoksa canlı alan adına düşer."""
    if request is not None:
        return request.build_absolute_uri(path)
    base_url = getattr(settings, 'SITE_URL', 'https://xn--kampsevim-t9a.com').rstrip('/')
    return f"{base_url}{path}"


def _smtp_arka_planda_gonder(eposta, alici_email, konu):
    try:
        eposta.send(fail_silently=False)
    except Exception:
        logger.exception("Arka plan bildirim e-postası gönderilemedi (alıcı=%s, konu=%s)", alici_email, konu)


def _html_mail_gonder(konu, sablon_yolu, baglam, alici_email, asenkron=True):
    """
    HTML + düz metin alternatifli bildirim e-postası gönderir.
    Canlı SMTP'de arka plan thread'i ile sayfayı 0 ms bekletir; test backend'lerinde senkron çalışır.
    """
    if not alici_email:
        return False

    try:
        html_icerik = render_to_string(sablon_yolu, baglam)
        duz_metin = strip_tags(html_icerik)
        gonderen = getattr(settings, 'DEFAULT_FROM_EMAIL', None) or getattr(settings, 'EMAIL_HOST_USER', None)

        eposta = EmailMultiAlternatives(
            subject=konu,
            body=duz_metin,
            from_email=gonderen,
            to=[alici_email],
        )
        eposta.attach_alternative(html_icerik, 'text/html')

        backend = getattr(settings, 'EMAIL_BACKEND', '')
        smtp_mi = backend.endswith('smtp.EmailBackend')
        sifre_var = bool(getattr(settings, 'EMAIL_HOST_PASSWORD', '').strip())

        if asenkron and smtp_mi:
            if not sifre_var:
                return False
            t = threading.Thread(
                target=_smtp_arka_planda_gonder,
                args=(eposta, alici_email, konu),
                daemon=True,
            )
            t.start()
            return True

        eposta.send(fail_silently=False)
        return True
    except Exception:
        logger.exception("Bildirim e-postası gönderilemedi (alıcı=%s, konu=%s)", alici_email, konu)
        return False


def yeni_mesaj_maili_gonder(request, mesaj):
    """Bir kullanıcıya yeni özel mesaj (DM) geldiğinde Sahibinden tarzı bildirim e-postası gönderir."""
    alici = mesaj.alici
    gonderen = mesaj.gonderen
    if not alici or not alici.email or alici == gonderen:
        return False

    sohbet_url = _site_url_olustur(request, reverse('sohbet_detay', args=[gonderen.id]))
    site_url = _site_url_olustur(request, reverse('ana_sayfa'))
    gizlilik_url = _site_url_olustur(request, reverse('gizlilik_politikasi'))
    ilan_url = _site_url_olustur(request, reverse('ilan_detay', args=[mesaj.ilan.id])) if mesaj.ilan else None

    baglam = {
        'alici': alici,
        'gonderen': gonderen,
        'mesaj': mesaj,
        'ilan': mesaj.ilan,
        'tarih': timezone.localtime(mesaj.tarih),
        'sohbet_url': sohbet_url,
        'ilan_url': ilan_url,
        'site_url': site_url,
        'gizlilik_url': gizlilik_url,
    }
    konu = f"KampüsEvim | @{gonderen.username} size yeni bir mesaj gönderdi"
    return _html_mail_gonder(konu, 'core/emails/yeni_mesaj_mail.html', baglam, alici.email)


def yeni_soru_maili_gonder(request, soru):
    """Bir ilana yeni soru geldiğinde ilan sahibine Sahibinden tarzı bildirim e-postası gönderir."""
    ilan = soru.ilan
    ilan_sahibi = ilan.kullanici
    soran = soru.soran
    if not ilan_sahibi or not ilan_sahibi.email or ilan_sahibi == soran:
        return False

    ilan_url = _site_url_olustur(request, reverse('ilan_detay', args=[ilan.id]))
    site_url = _site_url_olustur(request, reverse('ana_sayfa'))
    gizlilik_url = _site_url_olustur(request, reverse('gizlilik_politikasi'))

    baglam = {
        'ilan_sahibi': ilan_sahibi,
        'soran': soran,
        'ilan': ilan,
        'soru': soru,
        'tarih': timezone.localtime(soru.olusturulma_tarihi),
        'ilan_url': ilan_url,
        'site_url': site_url,
        'gizlilik_url': gizlilik_url,
    }
    konu = f'KampüsEvim | İlanınıza yeni soru geldi: "{ilan.baslik}"'
    return _html_mail_gonder(konu, 'core/emails/yeni_soru_mail.html', baglam, ilan_sahibi.email)


def soru_cevap_maili_gonder(request, soru):
    """İlan sahibi bir soruyu cevapladığında soruyu soran kullanıcıya bildirim e-postası gönderir."""
    ilan = soru.ilan
    soran = soru.soran
    ilan_sahibi = ilan.kullanici
    if not soran or not soran.email or soran == ilan_sahibi:
        return False

    ilan_url = _site_url_olustur(request, reverse('ilan_detay', args=[ilan.id]))
    site_url = _site_url_olustur(request, reverse('ana_sayfa'))
    gizlilik_url = _site_url_olustur(request, reverse('gizlilik_politikasi'))

    baglam = {
        'soran': soran,
        'ilan_sahibi': ilan_sahibi,
        'ilan': ilan,
        'soru': soru,
        'tarih': timezone.localtime(timezone.now()),
        'ilan_url': ilan_url,
        'site_url': site_url,
        'gizlilik_url': gizlilik_url,
    }
    konu = f'KampüsEvim | Sorunuz cevaplandı: "{ilan.baslik}"'
    return _html_mail_gonder(konu, 'core/emails/soru_cevap_mail.html', baglam, soran.email)


def sicil_onay_maili_gonder(request, sicil_belgesi):
    """Adli sicil belgesi yönetici tarafından onaylandığında öğrenciye bildirim e-postası gönderir."""
    kullanici = sicil_belgesi.kullanici
    if not kullanici or not kullanici.email:
        return False

    ilan_ekle_url = _site_url_olustur(request, reverse('ilan_ekle'))
    site_url = _site_url_olustur(request, reverse('ana_sayfa'))

    baglam = {
        'kullanici': kullanici,
        'ilan_ekle_url': ilan_ekle_url,
        'site_url': site_url,
    }
    konu = "KampüsEvim | Adli Sicil Belgeniz Onaylandı! Artık İlan Verebilirsiniz"
    return _html_mail_gonder(konu, 'core/emails/sicil_onay_mail.html', baglam, kullanici.email)


def dogrulama_kodu_maili_gonder(request, kullanici, kod):
    """Kayıt sırasında 6 haneli doğrulama kodunu şık HTML şablonla gönderir."""
    if not kullanici or not kullanici.email:
        return False

    site_url = _site_url_olustur(request, reverse('ana_sayfa'))
    baglam = {
        'kullanici': kullanici,
        'kod': kod,
        'site_url': site_url,
    }
    konu = "KampüsEvim | E-Posta Doğrulama Kodunuz"
    return _html_mail_gonder(konu, 'core/emails/dogrulama_kodu_mail.html', baglam, kullanici.email)


def basvuru_durumu_maili_gonder(request, kullanici, baslik, aciklama):
    """Başvuru durumu, belge inceleme, itiraz sonucu veya yönetici 2FA kodu için bildirim maili gönderir."""
    if not kullanici or not kullanici.email:
        return False
    durum_url = _site_url_olustur(request, reverse('basvuru_durumu'))
    site_url = _site_url_olustur(request, reverse('ana_sayfa'))
    baglam = {
        'kullanici': kullanici,
        'baslik': baslik,
        'aciklama': aciklama,
        'durum_url': durum_url,
        'site_url': site_url,
    }
    konu = f"KampüsEvim | {baslik}"
    return _html_mail_gonder(konu, 'core/emails/basvuru_durum_mail.html', baglam, kullanici.email)
