from django import forms
from django.db.models import Q
from django.utils import timezone
from core.widgets import ISODateInput
from .models import Student
from accounts.models import User

TAILWIND_INPUT = "input"  # sınıf adı geçmişten kaldı; artık static/css/app.css içindeki .input kullanılır


class StudentForm(forms.ModelForm):
    teacher = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=True,
        label="Öğretici",
        widget=forms.Select(attrs={"class": TAILWIND_INPUT}),
        help_text="Bu öğrenciden sorumlu olacak hafız yetiştiricisini (veya tek kullanıcılı kullanımda yöneticiyi) seçin.",
    )

    class Meta:
        model = Student
        fields = ["full_name", "birth_date", "phone", "start_date", "status", "target_completion_date", "notes"]
        widgets = {
            "full_name": forms.TextInput(attrs={"class": TAILWIND_INPUT, "placeholder": "Ad Soyad"}),
            "birth_date": ISODateInput(attrs={"class": TAILWIND_INPUT}),
            "phone": forms.TextInput(attrs={"class": TAILWIND_INPUT, "placeholder": "05xx xxx xx xx"}),
            "start_date": ISODateInput(attrs={"class": TAILWIND_INPUT}),
            "status": forms.Select(attrs={"class": TAILWIND_INPUT}),
            "target_completion_date": ISODateInput(attrs={"class": TAILWIND_INPUT}),
            "notes": forms.Textarea(attrs={"class": TAILWIND_INPUT, "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if not (self.instance and self.instance.pk) and not self.is_bound:
            self.fields["start_date"].initial = timezone.localdate()
        # Sadece yöneticiler öğretici atayabilir; öğreticiler bu alanı görmez.
        if not self.user or not self.user.is_admin_role:
            self.fields.pop("teacher", None)
        else:
            teacher_filter = Q(is_active=True) & (
                Q(role__in=[User.Role.TEACHER, User.Role.ADMIN]) | Q(is_superuser=True)
            )
            if self.instance and self.instance.pk and self.instance.teacher_id:
                teacher_filter |= Q(pk=self.instance.teacher_id)
            qs = User.objects.filter(teacher_filter).order_by("-role", "first_name", "last_name", "username")
            self.fields["teacher"].queryset = qs
            if self.instance and self.instance.pk:
                self.fields["teacher"].initial = self.instance.teacher_id
            elif qs.count() == 1:
                self.fields["teacher"].initial = qs.first().pk

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        target_date = cleaned_data.get("target_completion_date")
        if start_date and target_date and target_date <= start_date:
            self.add_error(
                "target_completion_date",
                "Hedef bitiş tarihi, hafızlığa başlama tarihinden sonra olmalıdır.",
            )
        return cleaned_data
