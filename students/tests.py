from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import Student


class StudentModuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin_std", email="admin@std.com", password="StrongPassword123!", role=User.Role.ADMIN
        )
        cls.t1 = User.objects.create_user("hoca1_std", password="StrongPassword123!", role=User.Role.TEACHER)
        cls.t2 = User.objects.create_user("hoca2_std", password="StrongPassword123!", role=User.Role.TEACHER)
        cls.s1 = Student.objects.create(
            full_name="Ahmet Yılmaz", start_date=date.today() - timedelta(days=30), teacher=cls.t1
        )
        cls.s2 = Student.objects.create(
            full_name="Zeynep Kaya", start_date=date.today() - timedelta(days=20), teacher=cls.t2,
            status=Student.Status.PAUSED,
        )

    def test_teacher_isolation_on_detail_update_delete(self):
        self.client.force_login(self.t1)
        self.assertEqual(self.client.get(reverse("students:detail", args=[self.s1.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("students:detail", args=[self.s2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("students:delete", args=[self.s2.pk])).status_code, 404)

    def test_single_user_admin_can_assign_student_to_self(self):
        """Tek kullanıcılı modda (öğretici hesabı yokken) yönetici öğrenciyi kendi üzerine kaydedebilmeli."""
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("students:create"),
            {
                "full_name": "Tek Kullanıcı Öğrencisi",
                "start_date": date.today().isoformat(),
                "status": Student.Status.ACTIVE,
                "teacher": self.admin.pk,
                "target_completion_date": (date.today() + timedelta(days=365)).isoformat(),
                "notes": "",
            },
        )
        self.assertEqual(resp.status_code, 302)
        created = Student.objects.get(full_name="Tek Kullanıcı Öğrencisi")
        self.assertEqual(created.teacher, self.admin)

    def test_target_date_before_start_date_rejected(self):
        self.client.force_login(self.t1)
        today = date.today()
        resp = self.client.post(
            reverse("students:create"),
            {
                "full_name": "Hatalı Hedef Öğrenci",
                "start_date": today.isoformat(),
                "status": Student.Status.ACTIVE,
                "target_completion_date": (today - timedelta(days=5)).isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Student.objects.filter(full_name="Hatalı Hedef Öğrenci").exists())

    def test_student_list_search_and_status_filter(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("students:list"), {"q": "Zeynep", "status": "paused"})
        self.assertContains(resp, "Zeynep Kaya")
        self.assertNotContains(resp, "Ahmet Yılmaz")

    def test_student_detail_progress_bar_uses_unlocalized_css_width_and_prediction_link(self):
        """Regresyon: Türkçe yerel ayarda ondalıklı yüzde (örn. 1,7) CSS width içinde 1.7% olmalı."""
        from memorization.models import MemorizationPage
        from memorization.services import bulk_apply_range

        bulk_apply_range(self.s1, 1, 10, MemorizationPage.Status.COMPLETED)  # 10/604 = %1.7
        self.client.force_login(self.t1)
        resp = self.client.get(reverse("students:detail", args=[self.s1.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'style="width: 1.7%"')
        self.assertContains(resp, reverse("predictions:detail", args=[self.s1.pk]))

    def test_student_list_pagination_preserves_filter_query_params(self):
        for i in range(22):
            Student.objects.create(
                full_name=f"Filtre Öğrenci {i}",
                start_date=date.today(),
                teacher=self.t1,
                status=Student.Status.ACTIVE,
            )
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("students:list"), {"q": "Filtre", "status": "active"})
        self.assertContains(resp, "page=2&amp;q=Filtre&amp;status=active")
