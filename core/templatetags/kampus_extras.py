from django import template

register = template.Library()


@register.filter
def tl_format(deger):
    """Sayısal kira değerini Türkçe binlik ayraçlı (Örn: 6.500) biçime çevirir."""
    try:
        sayi = int(round(float(deger)))
        return f"{sayi:,}".replace(",", ".")
    except (ValueError, TypeError):
        return deger
