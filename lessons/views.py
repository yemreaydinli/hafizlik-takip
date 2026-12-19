import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import ListView

from core.quran import TOTAL_JUZ, juz_page_count, juz_page_range, absolute_to_local_page
from students.models import Student
from memorization.models import MemorizationPage
from memorization.services import get_juz_map, get_juz_next_ham_pages, get_progress_summary, is_juz_ham_covered
from .forms import LessonRecordForm, RevisionRecordFormSet
from .models import LessonRecord
from .signals import sync_lesson


def _scoped_students(user):
    if user.is_admin_role:
        return Student.objects.all()
    return Student.objects.filter(teacher=user)


def _juz_page_counts_json():
    """Şablonda cüz seçildiğinde 'cüz içi sayfa' alanının üst sınırını göstermek için."""
    return json.dumps({str(j): juz_page_count(j) for j in range(1, TOTAL_JUZ + 1)})


def _juz_next_ham_pages_json(student):
    """
    Şablonda hoca bir cüz seçtiğinde, o öğrencinin bu cüzde daha önce nereye kadar
    ham (yeni ezber) aldığına bakarak bir sonraki sayfayı otomatik önermek için.
    Sadece bir öneridir; hoca formda dilediği gibi değiştirebilir.
    """
    return json.dumps({str(j): v for j, v in get_juz_next_ham_pages(student).items()})


def _lesson_form_extra_context(student):
    """Ders formu için öğrenci ilerlemesi, cüz haritası ve cüz bazlı eksik yerel ham sayfalarını hazırlar."""
    juz_map = get_juz_map(student)
    suggestions = get_juz_next_ham_pages(student)
    covered_abs = set(
        MemorizationPage.objects.filter(student=student)
        .exclude(status=MemorizationPage.Status.NOT_STUDIED)
        .values_list("page_number", flat=True)
    )
    missing_local_by_juz = {}
    recommended_ham = None
    for j in range(1, TOTAL_JUZ + 1):
        start, end = juz_page_range(j)
        missing = [
            absolute_to_local_page(p)
            for p in range(start, end + 1)
            if p not in covered_abs
        ]
        missing_local_by_juz[str(j)] = missing
        info = suggestions.get(j)
        if recommended_ham is None and info and info["suggested_page"] is not None and info["last_local_page"]:
            recommended_ham = {"juz": j, "page": info["suggested_page"], "last": info["last_local_page"]}

    if recommended_ham is None:
        for j in range(1, TOTAL_JUZ + 1):
            info = suggestions.get(j)
            if info and info["suggested_page"] is not None:
                recommended_ham = {"juz": j, "page": info["suggested_page"], "last": None}
                break

    return {
        "juz_map": juz_map,
        "progress": get_progress_summary(student),
        "juz_page_counts_json": _juz_page_counts_json(),
        "juz_next_ham_pages_json": json.dumps({str(j): v for j, v in suggestions.items()}),
        "juz_missing_local_json": json.dumps(missing_local_by_juz),
        "juz_tur_counts_json": json.dumps({str(item["juz_number"]): item["tur_count"] for item in juz_map}),
        "recommended_ham": recommended_ham,
    }


def _validate_ham_coverage_for_revisions(student, form, formset):
    """
    Formset kaydedilmeden ÖNCE, seçilen her has (tekrar) cüzünün ham'ı gerçekten
    tamamlanmış mı diye kontrol eder ve eksikse formset'e hata ekler.

    NEDEN: Has girişi tek bir cüz seçilerek yapılıyor (bkz. lessons/forms.py:
    RevisionRecordForm) ve bu, cüzün TAMAMEN ham'ı yapılmış olduğunu varsayar.
    Bu varsayımın kendisi doğru (has gerçekten tek seferde, tam cüz olarak
    veriliyor) -- burada değiştirilen bu değil. Ama hoca yanlışlıkla (örn.
    açılır listeden yanlış cüzü seçerek) henüz ham'ı hiç/tam yapılmamış bir
    cüzü "tekrar edildi" olarak işaretlerse, sistem sessizce o sayfaları
    "pişmiş" sayar (bkz. memorization/services.py:is_juz_ham_covered
    docstring'i). "Ham yapılmış" bilgisi MemorizationPage.status üzerinden
    okunduğu için (bkz. is_juz_ham_covered), Başlangıç Durumu Aktarımı ile
    önceden toplu işaretlenmiş öğrenciler için de doğru çalışır -- ayrı bir
    "bu dersi hariç tut" mantığına gerek kalmaz. Bu fonksiyon SADECE
    kaydetmeden önce bu tutarsızlığı yakalar; "tek cüz has verme" arayüzüne
    dokunmaz.

    Dönüş: True (kaydedilebilir) / False (formset'e hata eklendi, kaydetme).
    """
    current_ham_range = (form.cleaned_data.get("ham_start_page"), form.cleaned_data.get("ham_end_page"))
    is_valid = True
    is_absent = form.cleaned_data.get("attendance") == LessonRecord.Attendance.ABSENT
    seen_juz = set()
    for revision_form in formset.forms:
        if not revision_form.cleaned_data or revision_form.cleaned_data.get("DELETE"):
            continue
        juz_value = revision_form.cleaned_data.get("juz_number")
        if not juz_value:
            continue
        if is_absent:
            revision_form.add_error(
                "juz_number",
                "Öğrenci derse gelmedi olarak işaretlendiğinde tekrar (has) kaydı girilemez.",
            )
            is_valid = False
            continue
        juz_number = int(juz_value)
        if juz_number in seen_juz:
            revision_form.add_error(
                "juz_number",
                f"{juz_number}. Cüz bu derste birden fazla kez seçildi.",
            )
            is_valid = False
            continue
        seen_juz.add(juz_number)
        if not is_juz_ham_covered(student, juz_number, extra_ranges=[current_ham_range]):
            revision_form.add_error(
                "juz_number",
                f"{juz_number}. Cüz için ham (yeni ezber) henüz tamamlanmamış. "
                "Has (tekrar) girmeden önce bu cüzün tüm sayfalarının ham'ı tamamlanmış olmalı.",
            )
            is_valid = False
    return is_valid


class LessonListView(LoginRequiredMixin, ListView):
    model = LessonRecord
    template_name = "lessons/list.html"
    context_object_name = "lessons"
    paginate_by = 25

    def get_queryset(self):
        qs = LessonRecord.objects.select_related("student").prefetch_related("revision_ranges").filter(
            student__in=_scoped_students(self.request.user)
        )
        student_id = self.request.GET.get("student")
        attendance = self.request.GET.get("attendance")
        if student_id:
            qs = qs.filter(student_id=student_id)
        if attendance:
            qs = qs.filter(attendance=attendance)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["filter_students"] = _scoped_students(self.request.user).order_by("full_name")
        ctx["current_student"] = self.request.GET.get("student", "")
        ctx["current_attendance"] = self.request.GET.get("attendance", "")
        ctx["attendance_choices"] = LessonRecord.Attendance.choices
        return ctx


@login_required
def lesson_create(request, student_pk):
    student = get_object_or_404(_scoped_students(request.user), pk=student_pk)

    # Bu öğrenci için bugüne ait bir kayıt zaten varsa, tekrar oluşturmak yerine düzenlemeye yönlendir.
    today = timezone.localdate()
    existing_today = LessonRecord.objects.filter(student=student, date=today).first()
    if existing_today and request.method == "GET" and request.GET.get("today") == "1":
        messages.info(request, "Bu öğrenci için bugüne ait bir ders kaydı zaten var, üzerinde düzenleme yapabilirsiniz.")
        return redirect(reverse("lessons:update", kwargs={"pk": existing_today.pk}))

    instance = LessonRecord(student=student, created_by=request.user)

    if request.method == "POST":
        form = LessonRecordForm(request.POST, instance=instance)
        # ÖNEMLİ: formset, LessonRecord henüz kaydedilmeden (kaydedilmemiş bir
        # instance ile) oluşturuluyor. inlineformset_factory bunu destekler:
        # formset.is_valid() sırasında henüz DB'ye yazma yapılmaz. Böylece hem
        # form hem formset geçerli olduğundan EMİN OLMADAN hiçbir şey
        # kaydedilmez -- form.is_valid() doğruysa bile formset geçersizse artık
        # yarım (tekrar bilgisi eksik) bir LessonRecord veritabanında kalmaz.
        formset = RevisionRecordFormSet(request.POST, instance=instance)
        if form.is_valid() and formset.is_valid() and _validate_ham_coverage_for_revisions(student, form, formset):
            with transaction.atomic():
                lesson = form.save()
                formset.instance = lesson
                formset.save()
                sync_lesson(lesson)
            messages.success(request, "Günlük ders kaydı eklendi.")
            return redirect(reverse("students:detail", kwargs={"pk": student.pk}))
    else:
        initial_date = today if request.GET.get("today") == "1" else None
        form = LessonRecordForm(instance=instance, initial={"date": initial_date})
        formset = RevisionRecordFormSet(instance=instance)

    return render(request, "lessons/form.html", {
        "form": form,
        "formset": formset,
        "student": student,
        **_lesson_form_extra_context(student),
    })


@login_required
def daily_entry(request):
    """'Bugünkü Ders Gir' hızlı giriş ekranı: öğrencileri bugünkü ders durumlarıyla listeler,
    tek dokunuşla ilgili öğrencinin bugünkü ders formuna yönlendirir."""
    today = timezone.localdate()
    students = list(
        _scoped_students(request.user)
        .select_related("teacher")
        .filter(status=Student.Status.ACTIVE)
        .order_by("full_name")
    )

    if request.method == "POST":
        student_pk = request.POST.get("student")
        try:
            pk_int = int(student_pk) if student_pk else None
        except (TypeError, ValueError):
            pk_int = None
        target_student = next((s for s in students if s.pk == pk_int), None)
        if target_student:
            return redirect(f"{reverse('lessons:create', kwargs={'student_pk': target_student.pk})}?today=1")
        messages.error(request, "Lütfen geçerli bir öğrenci seçin.")

    today_lessons = {
        l.student_id: l
        for l in LessonRecord.objects.filter(student__in=students, date=today).prefetch_related("revision_ranges")
    }
    student_entries = []
    done_count = 0
    for s in students:
        tl = today_lessons.get(s.pk)
        if tl:
            done_count += 1
        student_entries.append({
            "student": s,
            "today_lesson": tl,
        })

    return render(request, "lessons/daily_entry.html", {
        "students": students,
        "student_entries": student_entries,
        "done_count": done_count,
        "pending_count": len(students) - done_count,
        "today": today,
    })


@login_required
def lesson_update(request, pk):
    lesson = get_object_or_404(
        LessonRecord.objects.select_related("student"), pk=pk, student__in=_scoped_students(request.user)
    )
    if request.method == "POST":
        form = LessonRecordForm(request.POST, instance=lesson)
        formset = RevisionRecordFormSet(request.POST, instance=lesson)
        if form.is_valid() and formset.is_valid() and _validate_ham_coverage_for_revisions(
            lesson.student, form, formset
        ):
            with transaction.atomic():
                form.save()
                formset.save()
                sync_lesson(lesson)
            messages.success(request, "Ders kaydı güncellendi.")
            return redirect(reverse("students:detail", kwargs={"pk": lesson.student.pk}))
    else:
        form = LessonRecordForm(instance=lesson)
        formset = RevisionRecordFormSet(instance=lesson)

    return render(request, "lessons/form.html", {
        "form": form,
        "formset": formset,
        "student": lesson.student,
        "lesson": lesson,
        **_lesson_form_extra_context(lesson.student),
    })


@login_required
def lesson_delete(request, pk):
    lesson = get_object_or_404(LessonRecord, pk=pk, student__in=_scoped_students(request.user))
    student_pk = lesson.student.pk
    if request.method == "POST":
        lesson.delete()
        messages.success(request, "Ders kaydı silindi.")
        return redirect(reverse("students:detail", kwargs={"pk": student_pk}))
    return render(request, "lessons/confirm_delete.html", {"lesson": lesson})
