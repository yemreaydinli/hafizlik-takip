import io
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from accounts.models import User
from lessons.models import LessonRecord
from lessons.signals import sync_lesson
from students.models import Student


class ReportsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin_rep", email="admin@rep.com", password="StrongPassword123!", role=User.Role.ADMIN
        )
        cls.t1 = User.objects.create_user("hoca1_rep", password="StrongPassword123!", role=User.Role.TEACHER)
        cls.t2 = User.objects.create_user("hoca2_rep", password="StrongPassword123!", role=User.Role.TEACHER)
        cls.student_special = Student.objects.create(
            full_name="Şeyma & Çağrı <Öztürk>",
            start_date=date.today() - timedelta(days=40),
            target_completion_date=date.today() + timedelta(days=400),
            teacher=cls.t1,
        )
        cls.other_student = Student.objects.create(
            full_name="=SUM(1,2) Zararlı İsim",
            start_date=date.today() - timedelta(days=10),
            teacher=cls.t2,
        )
        lesson = LessonRecord.objects.create(
            student=cls.student_special,
            date=date.today(),
            attendance=LessonRecord.Attendance.PRESENT,
            ham_start_page=1,
            ham_end_page=3,
            quality=LessonRecord.Quality.EXCELLENT,
            notes="Not içinde <etiket> & özel sembol > test",
        )
        sync_lesson(lesson)

    def test_all_report_types_pdf_and_excel_succeed_even_with_xml_special_chars(self):
        self.client.force_login(self.admin)
        for rtype in ("daily", "weekly", "monthly", "attendance", "progress", "prediction"):
            for fmt, magic in (("pdf", b"%PDF"), ("excel", b"PK")):
                resp = self.client.get(reverse("reports:generate"), {"type": rtype, "format": fmt})
                self.assertEqual(resp.status_code, 200, f"{rtype} ({fmt}) başarısız oldu")
                self.assertTrue(resp.content.startswith(magic))

    def test_student_report_card_handles_turkish_and_xml_characters_safely(self):
        self.client.force_login(self.t1)
        resp = self.client.get(reverse("reports:student_card", args=[self.student_special.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.content.startswith(b"%PDF"))
        # WSGI uyumluluğu: HTTP başlığı tamamen Latin-1 ile kodlanabilmeli
        resp["Content-Disposition"].encode("latin-1")
        self.assertIn("filename*=UTF-8''", resp["Content-Disposition"])

    def test_teacher_cannot_download_other_teachers_student_card(self):
        self.client.force_login(self.t1)
        resp = self.client.get(reverse("reports:student_card", args=[self.other_student.pk]))
        self.assertEqual(resp.status_code, 404)

    def test_excel_formula_injection_is_neutralized(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("reports:generate"), {"type": "attendance", "format": "excel"})
        self.assertEqual(resp.status_code, 200)
        wb = load_workbook(io.BytesIO(resp.content))
        ws = wb.active
        values = [ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)]
        self.assertIn("'=SUM(1,2) Zararlı İsim", values)

    def test_invalid_date_query_returns_400_instead_of_500(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("reports:generate"), {"type": "daily", "start": "gecersiz-tarih"})
        self.assertEqual(resp.status_code, 400)
