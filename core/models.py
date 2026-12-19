from django.conf import settings
from django.db import models


class BackupLog(models.Model):
    """Yöneticinin indirdiği yedeklerin kaydı (yedek dosyasının kendisi sunucuda saklanmaz)."""

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Yedek zamanı")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="Yedeği alan",
    )
    size_bytes = models.PositiveIntegerField(default=0, verbose_name="Dosya boyutu (bayt)")
    record_count = models.PositiveIntegerField(default=0, verbose_name="Kayıt sayısı")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Yedek kaydı"
        verbose_name_plural = "Yedek kayıtları"

    def __str__(self):
        return f"Yedek {self.created_at:%d.%m.%Y %H:%M}"


class SiteSettings(models.Model):
    """Sistem genel ayarları (tek satırlık / singleton yapılandırma)."""

    password_login_enabled = models.BooleanField(
        default=True,
        verbose_name="Şifreli giriş aktif",
        help_text=(
            "Aktif olduğunda sisteme giriş için kullanıcı adı ve şifre istenir. "
            "Pasif yapıldığında şifre sorulmadan doğrudan yönetici (admin) hesabına otomatik giriş sağlanır."
        ),
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Son güncelleme")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name="Güncelleyen",
    )

    class Meta:
        verbose_name = "Giriş ve sistem ayarı"
        verbose_name_plural = "Giriş ve sistem ayarları"

    def __str__(self):
        durum = "Aktif (Şifre zorunlu)" if self.password_login_enabled else "Pasif (Otomatik yönetici girişi)"
        return f"Giriş Ayarları — Şifreli Giriş: {durum}"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Tekil sistem ayarı silinemez.
        return (0, {})

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @classmethod
    def is_password_login_enabled(cls):
        value = cls.objects.filter(pk=1).values_list("password_login_enabled", flat=True).first()
        return True if value is None else bool(value)
