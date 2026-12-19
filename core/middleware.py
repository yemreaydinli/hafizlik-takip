from django.contrib.auth import get_user_model, login
from django.db.models import Q

from .models import SiteSettings


def get_default_admin_user():
    """
    Şifresiz (otomatik) giriş modunda oturum açılacak aktif yönetici hesabını döner.
    Hem uygulama içi ekranlara hem de Django Admin (/admin/) paneline sorunsuz
    erişebilmesi için önce is_superuser ve is_staff yetkili yönetici tercih edilir.
    """
    User = get_user_model()
    return (
        User.objects.filter(is_active=True)
        .filter(Q(is_superuser=True) | Q(role=User.Role.ADMIN))
        .order_by("-is_superuser", "-is_staff", "pk")
        .first()
    )


class AutoAdminLoginMiddleware:
    """
    SiteSettings.password_login_enabled = False (Pasif) olduğunda,
    henüz giriş yapmamış kullanıcıları şifre sormadan doğrudan aktif
    yönetici (admin) hesabına giriş yaptırır.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated and not SiteSettings.is_password_login_enabled():
            admin_user = get_default_admin_user()
            if admin_user is not None:
                login(request, admin_user, backend="django.contrib.auth.backends.ModelBackend")
        return self.get_response(request)
