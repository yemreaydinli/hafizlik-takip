import json
from datetime import date, timedelta

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.backup import get_backup_status
from core.models import BackupLog, SiteSettings
from students.models import Student


class BackupTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("yonetici", password="x", role=User.Role.ADMIN)
        cls.teacher = User.objects.create_user("hoca", password="x", role=User.Role.TEACHER)

    def add_student(self):
        return Student.objects.create(full_name="Test Öğrenci", start_date=date.today(), teacher=self.teacher)

    def make_old_backup(self, days):
        log = BackupLog.objects.create(created_by=self.admin)
        BackupLog.objects.filter(pk=log.pk).update(created_at=timezone.now() - timedelta(days=days))


class BackupStatusTests(BackupTestBase):
    def test_no_warning_when_no_data(self):
        self.assertFalse(get_backup_status()["warn"])

    def test_warning_when_data_exists_and_never_backed_up(self):
        self.add_student()
        s = get_backup_status()
        self.assertTrue(s["warn"])
        self.assertIsNone(s["last"])

    def test_no_warning_with_recent_backup(self):
        self.add_student()
        self.make_old_backup(2)
        self.assertFalse(get_backup_status()["warn"])

    @override_settings(BACKUP_WARNING_DAYS=7)
    def test_warning_when_backup_too_old(self):
        self.add_student()
        self.make_old_backup(8)
        s = get_backup_status()
        self.assertTrue(s["warn"])
        self.assertEqual(s["days_since"], 8)

    @override_settings(BACKUP_WARNING_DAYS=3)
    def test_threshold_is_configurable(self):
        self.add_student()
        self.make_old_backup(4)
        self.assertTrue(get_backup_status()["warn"])


class BackupViewTests(BackupTestBase):
    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse("core:backup"))
        self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse("core:backup"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(BackupLog.objects.count(), 0)

    def test_teacher_forbidden(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("core:backup")).status_code, 403)
        self.assertEqual(self.client.post(reverse("core:backup")).status_code, 403)
        self.assertEqual(BackupLog.objects.count(), 0)

    def test_get_does_not_create_backup(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("core:backup")).status_code, 200)
        self.assertEqual(BackupLog.objects.count(), 0)

    def test_post_downloads_valid_json_and_logs(self):
        self.add_student()
        self.client.force_login(self.admin)
        r = self.client.post(reverse("core:backup"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        self.assertIn("hafizlik-yedek-", r["Content-Disposition"])
        data = json.loads(r.content)
        models_in_backup = {row["model"] for row in data}
        self.assertIn("students.student", models_in_backup)
        self.assertIn("accounts.user", models_in_backup)
        self.assertNotIn("sessions.session", models_in_backup)
        self.assertNotIn("core.backuplog", models_in_backup)
        log = BackupLog.objects.get()
        self.assertEqual(log.created_by, self.admin)
        self.assertEqual(log.record_count, len(data))

    def test_backup_can_be_restored(self):
        student = self.add_student()
        self.client.force_login(self.admin)
        data = self.client.post(reverse("core:backup")).content
        Student.objects.all().delete()
        self.assertEqual(Student.objects.count(), 0)
        import tempfile, os
        with tempfile.NamedTemporaryFile("wb", suffix=".json", delete=False) as f:
            f.write(data)
            path = f.name
        try:
            call_command("loaddata", path, verbosity=0)
        finally:
            os.unlink(path)
        restored = Student.objects.get()
        self.assertEqual(restored.pk, student.pk)
        self.assertEqual(restored.full_name, "Test Öğrenci")


class BackupBannerTests(BackupTestBase):
    def test_banner_shown_to_admin_when_overdue(self):
        self.add_student()
        self.client.force_login(self.admin)
        r = self.client.get(reverse("core:dashboard"))
        self.assertContains(r, "YEDEK ALINMADI")

    def test_banner_hidden_from_teacher(self):
        self.add_student()
        self.client.force_login(self.teacher)
        r = self.client.get(reverse("core:dashboard"))
        self.assertNotContains(r, "YEDEK ALINMADI")

    def test_banner_gone_after_backup(self):
        self.add_student()
        self.client.force_login(self.admin)
        self.client.post(reverse("core:backup"))
        r = self.client.get(reverse("core:dashboard"))
        self.assertNotContains(r, "YEDEK ALINMADI")


class PasswordLoginToggleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            username="superadmin", email="admin@example.com", password="StrongPassword123!", role=User.Role.ADMIN
        )
        cls.teacher = User.objects.create_user(
            username="ogretici1", password="StrongPassword123!", role=User.Role.TEACHER
        )

    def test_default_password_login_is_enabled(self):
        self.assertTrue(SiteSettings.is_password_login_enabled())
        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])
        login_resp = self.client.get(reverse("accounts:login"))
        self.assertEqual(login_resp.status_code, 200)

    def test_passive_mode_auto_logs_in_admin_on_dashboard(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()

        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.user, self.superuser)

    def test_passive_mode_login_page_redirects_straight_to_dashboard(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()

        resp = self.client.get(reverse("accounts:login"))
        self.assertRedirects(resp, reverse("core:dashboard"))

    def test_passive_mode_django_admin_auto_logs_in_superuser(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()

        resp = self.client.get("/admin/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.user, self.superuser)

    def test_switching_back_to_active_requires_password_for_new_sessions(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()

        # Yeni oturum otomatik giriş yapar
        self.assertEqual(self.client.get(reverse("core:dashboard")).status_code, 200)

        # Yönetici şifreli girişi tekrar aktif eder
        self.client.post(reverse("core:settings"), {"password_login_enabled": "1"})
        self.assertTrue(SiteSettings.is_password_login_enabled())

        # Çıkış yapıldıktan veya yeni bir tarayıcıdan gelindiğinde şifre ister
        self.client.logout()
        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_settings_view_permissions_and_toggle(self):
        # Öğretici erişemez
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("core:settings")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("core:settings"), {"password_login_enabled": "0"}).status_code,
            403,
        )
        self.assertTrue(SiteSettings.is_password_login_enabled())

        # Yönetici pasif ve aktif yapabilir
        self.client.force_login(self.superuser)
        resp = self.client.post(reverse("core:settings"), {"password_login_enabled": "0"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SiteSettings.is_password_login_enabled())
        self.assertEqual(SiteSettings.load().updated_by, self.superuser)

    def test_django_admin_sitesettings_singleton_and_save(self):
        self.client.force_login(self.superuser)
        changelist_url = reverse("admin:core_sitesettings_changelist")
        resp = self.client.get(changelist_url)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(SiteSettings.objects.filter(pk=1).exists())

        change_url = reverse("admin:core_sitesettings_change", args=[1])
        post_resp = self.client.post(change_url, {"password_login_enabled": ""})
        self.assertEqual(post_resp.status_code, 302)
        s = SiteSettings.load()
        self.assertFalse(s.password_login_enabled)
        self.assertEqual(s.updated_by, self.superuser)

        # Tekil ayar silinemez
        s.delete()
        self.assertTrue(SiteSettings.objects.filter(pk=1).exists())

    def test_passive_mode_without_active_admin_falls_back_to_login(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()
        User.objects.filter(pk=self.superuser.pk).update(is_active=False)

        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_logout_in_passive_mode_relogs_in_with_message(self):
        s = SiteSettings.load()
        s.password_login_enabled = False
        s.save()

        self.client.get(reverse("core:dashboard"))
        resp = self.client.post(reverse("accounts:logout"), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.user, self.superuser)
        self.assertContains(resp, "Şifreli giriş pasif olduğu için")
