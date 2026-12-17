from datetime import timedelta
from django.contrib import admin, messages
from django.db.models import Count
from django.utils import timezone
from django.utils.html import format_html
from .models import (
    Kullanici, SicilBelgesi, KullaniciProfili,
    Ilan, IlanFotograf, IlanSoru, Mesaj, Favori, Sikayet, ZiyaretGunlugu
)
from .emails import sicil_onay_maili_gonder


@admin.register(Kullanici)
class KullaniciAdmin(admin.ModelAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'eposta_dogrulandi', 'is_active', 'last_login', 'date_joined']
    list_filter = ['eposta_dogrulandi', 'is_active', 'is_staff']
    search_fields = ['username', 'email', 'first_name', 'last_name']


@admin.register(KullaniciProfili)
class KullaniciProfiliAdmin(admin.ModelAdmin):
    list_display = ['kullanici', 'bolum', 'telefon_numarasi', 'sigara_kullanimi', 'uyku_duzeni']
    search_fields = ['kullanici__username', 'bolum', 'telefon_numarasi']


@admin.register(SicilBelgesi)
class SicilBelgesiAdmin(admin.ModelAdmin):
    list_display = ['kullanici', 'yuklenme_tarihi', 'onay_durumu']
    list_editable = ['onay_durumu']
    list_filter = ['onay_durumu']
    search_fields = ['kullanici__username', 'kullanici__email']

    def save_model(self, request, obj, form, change):
        onceki_onay = False
        if change and obj.pk:
            onceki = SicilBelgesi.objects.filter(pk=obj.pk).values_list('onay_durumu', flat=True).first()
            onceki_onay = bool(onceki)
        super().save_model(request, obj, form, change)
        if obj.onay_durumu and not onceki_onay:
            sicil_onay_maili_gonder(request, obj)


class IlanFotografInline(admin.TabularInline):
    model = IlanFotograf
    extra = 1


@admin.register(Ilan)
class IlanAdmin(admin.ModelAdmin):
    list_display = ['baslik', 'kullanici', 'ilce', 'ilan_turu', 'fiyat', 'is_active', 'olusturulma_tarihi']
    list_editable = ['is_active']
    list_filter = ['ilan_turu', 'ilce', 'kampus_yakinligi', 'is_active']
    search_fields = ['baslik', 'aciklama', 'kullanici__username']
    inlines = [IlanFotografInline]


@admin.register(IlanSoru)
class IlanSoruAdmin(admin.ModelAdmin):
    list_display = ['ilan', 'soran', 'olusturulma_tarihi', 'cevap_metni']
    list_filter = ['olusturulma_tarihi']
    search_fields = ['ilan__baslik', 'soran__username', 'soru_metni']


@admin.register(Mesaj)
class MesajAdmin(admin.ModelAdmin):
    list_display = ['gonderen', 'alici', 'ilan', 'okundu', 'tarih']
    list_filter = ['okundu', 'tarih']
    search_fields = ['gonderen__username', 'alici__username', 'icerik']


@admin.register(Favori)
class FavoriAdmin(admin.ModelAdmin):
    list_display = ['kullanici', 'ilan', 'eklenme_tarihi']
    search_fields = ['kullanici__username', 'ilan__baslik']


@admin.action(description="Seçili şikayetlerin ilanlarını pasife al ve Çözüldü işaretle")
def ilani_pasife_al_ve_coz(modeladmin, request, queryset):
    for s in queryset.select_related('ilan'):
        if s.ilan:
            s.ilan.is_active = False
            s.ilan.save(update_fields=['is_active'])
    queryset.update(durum='Çözüldü')


@admin.register(Sikayet)
class SikayetAdmin(admin.ModelAdmin):
    list_display = ['neden', 'bildiren', 'ilan', 'sikayet_edilen_kullanici', 'durum', 'tarih']
    list_editable = ['durum']
    list_filter = ['durum', 'neden', 'tarih']
    search_fields = ['bildiren__username', 'ilan__baslik', 'aciklama']
    actions = [ilani_pasife_al_ve_coz]


@admin.register(ZiyaretGunlugu)
class ZiyaretGunluguAdmin(admin.ModelAdmin):
    list_display = ['tarih', 'kim_girdi', 'sayfa_basligi', 'sayfa', 'cihaz', 'tarayici', 'ip_ozet', 'yonlendiren']
    list_filter = ['cihaz', 'tarayici', 'sayfa_basligi', 'tarih']
    search_fields = ['kullanici__username', 'kullanici__email', 'sayfa', 'sayfa_basligi', 'ip_ozet', 'oturum_anahtari']
    date_hierarchy = 'tarih'
    readonly_fields = ['kullanici', 'oturum_anahtari', 'sayfa', 'sayfa_basligi', 'cihaz', 'tarayici', 'ip_ozet', 'yonlendiren', 'tarih']

    @admin.display(description="Ziyaretçi / Üye")
    def kim_girdi(self, obj):
        if obj.kullanici:
            ad = obj.kullanici.get_full_name()
            etiket = f"@{obj.kullanici.username}" + (f" ({ad})" if ad else "")
            return format_html('<span style="color:#0f5132;font-weight:700;">👤 {}</span>', etiket)
        return format_html('<span style="color:#64748b;">🌐 Misafir ({})</span>', (obj.oturum_anahtari or '')[:6])

    def has_add_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        simdi = timezone.now()
        son_24 = simdi - timedelta(hours=24)
        bugun_qs = ZiyaretGunlugu.objects.filter(tarih__gte=son_24)
        bugun_toplam = bugun_qs.count()
        bugun_tekil = bugun_qs.values('oturum_anahtari').distinct().count()
        bugun_uye = bugun_qs.filter(kullanici__isnull=False).values('kullanici').distinct().count()
        genel_toplam = ZiyaretGunlugu.objects.count()
        populer = bugun_qs.values('sayfa_basligi').annotate(adet=Count('id')).order_by('-adet').first()
        populer_metin = f" | En çok bakılan: {populer['sayfa_basligi']} ({populer['adet']})" if populer else ""
        messages.info(
            request,
            f"📊 Son 24 Saat: {bugun_toplam} sayfa görüntüleme • {bugun_tekil} tekil ziyaretçi • "
            f"{bugun_uye} aktif üye{populer_metin} | Toplam kayıt: {genel_toplam}"
        )
        return super().changelist_view(request, extra_context=extra_context)
