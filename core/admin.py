from django.contrib import admin

from .models import BackupLog, SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    """
    Sistem giriş ayarları: Şifreli girişi buradan tek tıkla aktif veya pasif
    yapabilirsiniz. Şifreli giriş pasif edildiğinde uygulama şifre sormadan
    doğrudan yönetici hesabına otomatik giriş sağlar.
    """

    list_display = ("ayarlar_baslik", "password_login_enabled", "giris_modu_ozeti", "updated_at", "updated_by")
    list_editable = ("password_login_enabled",)
    readonly_fields = ("updated_at", "updated_by")
    fieldsets = (
        (
            "Giriş ve Kimlik Doğrulama",
            {
                "fields": ("password_login_enabled",),
                "description": (
                    "Şifreli giriş aktif iken sisteme erişim için kullanıcı adı ve şifre zorunludur. "
                    "Pasif yapıldığında (tek kullanıcılı kullanım için) şifre ekranı atlanır ve "
                    "doğrudan yönetici hesabına giriş sağlanır."
                ),
            },
        ),
        (
            "Son Değişiklik Bilgisi",
            {
                "fields": ("updated_at", "updated_by"),
            },
        ),
    )

    def changelist_view(self, request, extra_context=None):
        SiteSettings.load()
        return super().changelist_view(request, extra_context=extra_context)

    def has_add_permission(self, request):
        return not SiteSettings.objects.filter(pk=1).exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Ayar Grubu")
    def ayarlar_baslik(self, obj):
        return "Giriş ve Güvenlik Ayarları"

    @admin.display(description="Mevcut Çalışma Modu")
    def giris_modu_ozeti(self, obj):
        if obj.password_login_enabled:
            return "Şifre ile giriş zorunlu"
        return "Şifresiz (Yönetici hesabına otomatik giriş)"


@admin.register(BackupLog)
class BackupLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "created_by", "record_count", "size_bytes")
    readonly_fields = ("created_at", "created_by", "record_count", "size_bytes")
