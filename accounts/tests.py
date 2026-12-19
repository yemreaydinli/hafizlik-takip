from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin_acc", email="admin@test.com", password="StrongPassword123!", role=User.Role.ADMIN
        )
        cls.teacher = User.objects.create_user(
            username="hoca_acc", password="StrongPassword123!", role=User.Role.TEACHER, first_name="Ali", last_name="Hoca"
        )

    def test_role_properties(self):
        self.assertTrue(self.admin.is_admin_role)
        self.assertFalse(self.teacher.is_admin_role)
        self.assertTrue(self.teacher.is_teacher_role)

    def test_teacher_cannot_access_teacher_management(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("accounts:teacher_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:teacher_create")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("accounts:teacher_delete", args=[self.teacher.pk])).status_code,
            403,
        )

    def test_admin_can_create_and_update_teacher(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("accounts:teacher_create"),
            {
                "username": "yenihoca",
                "first_name": "Mehmet",
                "last_name": "Yılmaz",
                "email": "mehmet@test.com",
                "phone": "05551112233",
                "password1": "GucluSifre123!",
                "password2": "GucluSifre123!",
            },
        )
        self.assertRedirects(resp, reverse("accounts:teacher_list"))
        created = User.objects.get(username="yenihoca")
        self.assertEqual(created.role, User.Role.TEACHER)

        upd = self.client.post(
            reverse("accounts:teacher_update", args=[created.pk]),
            {
                "first_name": "Mehmet Ali",
                "last_name": "Yılmaz",
                "email": "mehmet@test.com",
                "phone": "05559998877",
                "is_active": "on",
            },
        )
        self.assertRedirects(upd, reverse("accounts:teacher_list"))
        created.refresh_from_db()
        self.assertEqual(created.first_name, "Mehmet Ali")

    def test_teacher_update_and_delete_cannot_target_admin_account(self):
        """Regresyon: Öğretici silme/düzenleme uçlarından yönetici hesabı silinememeli."""
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse("accounts:teacher_update", args=[self.admin.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("accounts:teacher_delete", args=[self.admin.pk])).status_code,
            404,
        )
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())
