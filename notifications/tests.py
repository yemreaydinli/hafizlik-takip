from datetime import date

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from students.models import Student

from .models import Notification


class MarkReadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("yonetici", password="x", role=User.Role.ADMIN)
        cls.t1 = User.objects.create_user("hoca1", password="x", role=User.Role.TEACHER)
        cls.t2 = User.objects.create_user("hoca2", password="x", role=User.Role.TEACHER)
        cls.s1 = Student.objects.create(full_name="Öğrenci 1", start_date=date.today(), teacher=cls.t1)
        cls.s2 = Student.objects.create(full_name="Öğrenci 2", start_date=date.today(), teacher=cls.t2)

    def _make(self, student, teacher, n=2):
        return [
            Notification.objects.create(student=student, teacher=teacher, type=Notification.Type.PAUSE, message=f"m{i}")
            for i in range(n)
        ]

    def test_mark_all_only_affects_own_notifications(self):
        self._make(self.s1, self.t1, 3)
        self._make(self.s2, self.t2, 2)
        self.client.force_login(self.t1)
        resp = self.client.post(reverse("notifications:mark_all_read"))
        self.assertRedirects(resp, reverse("notifications:list"))
        self.assertEqual(Notification.objects.filter(teacher=self.t1, is_read=False).count(), 0)
        self.assertEqual(Notification.objects.filter(teacher=self.t2, is_read=False).count(), 2)

    def test_admin_marks_everything(self):
        self._make(self.s1, self.t1)
        self._make(self.s2, self.t2)
        self.client.force_login(self.admin)
        self.client.post(reverse("notifications:mark_all_read"))
        self.assertFalse(Notification.objects.filter(is_read=False).exists())

    def test_mark_all_requires_post_and_login(self):
        self._make(self.s1, self.t1)
        self.client.force_login(self.t1)
        self.assertEqual(self.client.get(reverse("notifications:mark_all_read")).status_code, 405)
        self.assertEqual(Notification.objects.filter(is_read=False).count(), 2)
        self.client.logout()
        resp = self.client.post(reverse("notifications:mark_all_read"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/hesap/giris/", resp["Location"])

    def test_mark_single_rejects_get_anonymous_and_foreign(self):
        n = self._make(self.s2, self.t2, 1)[0]
        url = reverse("notifications:mark_read", args=[n.pk])
        self.assertEqual(self.client.post(url).status_code, 302)  # anonim -> login
        self.client.force_login(self.t1)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 404)  # başkasının bildirimi
        n.refresh_from_db()
        self.assertFalse(n.is_read)
        self.client.force_login(self.t2)
        self.client.post(url)
        n.refresh_from_db()
        self.assertTrue(n.is_read)

    def test_button_shown_only_when_unread_exist(self):
        self.client.force_login(self.t1)
        self.assertNotContains(self.client.get(reverse("notifications:list")), "Tümünü okundu yap")
        self._make(self.s1, self.t1, 2)
        self.assertContains(self.client.get(reverse("notifications:list")), "Tümünü okundu yap (2)")


class AlertGenerationEngineTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user("alert_hoca", password="x", role=User.Role.TEACHER)
        self.student = Student.objects.create(
            full_name="Uyarı Test Öğrenci",
            start_date=date.today(),
            teacher=self.teacher,
            status=Student.Status.ACTIVE,
        )

    def test_pause_and_consecutive_absence_alerts_generated_and_deduplicated(self):
        from datetime import timedelta
        from lessons.models import LessonRecord
        from .services import generate_alerts_for_student

        self.student.start_date = date.today() - timedelta(days=10)
        self.student.save()
        for offset in (1, 2, 3):
            LessonRecord.objects.create(
                student=self.student,
                date=date.today() - timedelta(days=offset),
                attendance=LessonRecord.Attendance.ABSENT,
            )

        generate_alerts_for_student(self.student)
        types = set(Notification.objects.filter(student=self.student).values_list("type", flat=True))
        self.assertIn(Notification.Type.PAUSE, types)
        self.assertIn(Notification.Type.ABSENCE, types)

        # Aynı gün tekrar çalıştırıldığında mükerrer bildirim üretmemeli
        count_before = Notification.objects.filter(student=self.student).count()
        generate_alerts_for_student(self.student)
        self.assertEqual(Notification.objects.filter(student=self.student).count(), count_before)

    def test_paused_student_does_not_receive_alerts(self):
        from datetime import timedelta
        from .services import generate_alerts_for_student

        self.student.start_date = date.today() - timedelta(days=20)
        self.student.status = Student.Status.PAUSED
        self.student.save()
        generate_alerts_for_student(self.student)
        self.assertEqual(Notification.objects.filter(student=self.student).count(), 0)
