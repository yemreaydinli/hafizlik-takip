from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse
from django.db.models import Sum
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView

from lessons.models import LessonRecord, PerformanceHistory
from memorization.models import MemorizationPage
from notifications.models import Notification
from predictions.models import PredictionHistory
from students.models import Student
from accounts.views import AdminRequiredMixin
from .backup import build_backup, get_backup_status
from .middleware import get_default_admin_user
from .models import BackupLog, SiteSettings


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "dashboard/index.html"

    def _scope(self, qs, field="teacher"):
        if self.request.user.is_admin_role:
            return qs
        lookup = {field: self.request.user} if field == "teacher" else {f"student__{field}": self.request.user}
        return qs.filter(**lookup)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user
        today = timezone.localdate()

        students = Student.objects.all() if user.is_admin_role else Student.objects.filter(teacher=user)
        active_students = students.filter(status=Student.Status.ACTIVE).prefetch_related("predictions")

        today_lessons = LessonRecord.objects.filter(student__in=students, date=today).prefetch_related("revision_ranges")
        today_present = today_lessons.filter(attendance=LessonRecord.Attendance.PRESENT).count()
        today_absent = today_lessons.filter(attendance=LessonRecord.Attendance.ABSENT).count()

        month_start = today.replace(day=1)
        month_completed_pages = MemorizationPage.objects.filter(
            student__in=students,
            status=MemorizationPage.Status.COMPLETED,
            last_revised_date__gte=month_start,
        ).count()
        month_completed_juz = round(month_completed_pages / 20, 1)

        upcoming = []
        for s in active_students:
            latest_pred = s.predictions.first()
            if latest_pred and latest_pred.estimated_remaining_days is not None:
                upcoming.append((s, latest_pred))
        upcoming.sort(key=lambda x: x[1].estimated_remaining_days)
        upcoming = upcoming[:5]

        alerts = Notification.objects.select_related("student").filter(student__in=students, is_read=False)[:8]

        ctx.update({
            "total_students": students.count(),
            "active_students": active_students.count(),
            "today_present": today_present,
            "today_absent": today_absent,
            "today_ham_pages": sum(l.ham_page_count for l in today_lessons),
            "today_revision_pages": sum(l.revision_page_count for l in today_lessons),
            "month_completed_pages": month_completed_pages,
            "month_completed_juz": month_completed_juz,
            "upcoming_completions": upcoming,
            "alerts": alerts,
        })
        return ctx


class BackupView(AdminRequiredMixin, TemplateView):
    """Yedek durumunu gösterir (GET) ve yedeği indirtir (POST). Yalnızca yönetici."""
    template_name = "core/backup.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["status"] = get_backup_status()
        ctx["recent_backups"] = BackupLog.objects.select_related("created_by")[:10]
        return ctx

    def post(self, request, *args, **kwargs):
        data, count = build_backup()
        BackupLog.objects.create(created_by=request.user, size_bytes=len(data), record_count=count)
        filename = f"hafizlik-yedek-{timezone.localtime():%Y-%m-%d-%H%M}.json"
        response = HttpResponse(data, content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        response["Cache-Control"] = "no-store"
        return response


class SiteSettingsView(AdminRequiredMixin, TemplateView):
    """Yönetici için şifreli giriş aktif/pasif ayar sayfası."""
    template_name = "core/settings.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["site_settings"] = SiteSettings.load()
        ctx["default_admin"] = get_default_admin_user()
        return ctx

    def post(self, request, *args, **kwargs):
        site_settings = SiteSettings.load()
        mode = request.POST.get("password_login_enabled")
        if mode in ("1", "true", "on", "active"):
            enabled = True
        elif mode in ("0", "false", "off", "passive"):
            enabled = False
        else:
            enabled = not site_settings.password_login_enabled

        site_settings.password_login_enabled = enabled
        site_settings.updated_by = request.user
        site_settings.save()

        if enabled:
            messages.success(
                request,
                "Şifreli giriş aktif edildi. Çıkış yaptığınızda ve yeni oturumlarda şifre istenecektir.",
            )
        else:
            messages.success(
                request,
                "Şifreli giriş pasif edildi. Artık şifre sorulmadan doğrudan yönetici hesabına giriş sağlanacak.",
            )
        return redirect("core:settings")
