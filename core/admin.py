from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import path, reverse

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

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "toggle-login-mode/",
                self.admin_site.admin_view(self.toggle_login_mode_view),
                name="core_sitesettings_toggle",
            ),
        ]
        return custom_urls + urls

    def toggle_login_mode_view(self, request):
        if request.method == "POST":
            site_settings = SiteSettings.load()
            mode = request.POST.get("password_login_enabled")
            if mode in ("1", "true", "on", "active"):
                site_settings.password_login_enabled = True
            elif mode in ("0", "false", "off", "passive"):
                site_settings.password_login_enabled = False
            else:
                site_settings.password_login_enabled = not site_settings.password_login_enabled
            site_settings.updated_by = request.user
            site_settings.save()
            if site_settings.password_login_enabled:
                messages.success(
                    request,
                    "Şifreli giriş AKTİF edildi. Yeni oturumlarda kullanıcı adı ve şifre istenecektir.",
                )
            else:
                messages.success(
                    request,
                    "Şifreli giriş PASİF edildi. Şifre sorulmadan doğrudan yönetici hesabına giriş sağlanacak.",
                )
        next_url = request.POST.get("next") or reverse("admin:index")
        if not next_url.startswith("/admin/"):
            next_url = reverse("admin:index")
        return redirect(next_url)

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
