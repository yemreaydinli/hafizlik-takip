from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from .models import User


class StyledAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({
            "class": "input",
            "autocomplete": "username",
            "placeholder": "Kullanıcı adı",
        })
        self.fields["password"].widget.attrs.update({
            "class": "input",
            "autocomplete": "current-password",
            "placeholder": "Şifre",
        })


class TeacherCreateForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        placeholders = {
            "username": "ör. ahmethoca",
            "first_name": "Ad",
            "last_name": "Soyad",
            "email": "ornek@kurum.com",
            "phone": "05xx xxx xx xx",
            "password1": "En az 8 karakterli şifre",
            "password2": "Şifreyi tekrar girin",
        }
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "input")
            if name in placeholders:
                field.widget.attrs.setdefault("placeholder", placeholders[name])

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.TEACHER
        if commit:
            user.save()
        return user


class TeacherUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone", "is_active")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "input", "placeholder": "Ad"}),
            "last_name": forms.TextInput(attrs={"class": "input", "placeholder": "Soyad"}),
            "email": forms.EmailInput(attrs={"class": "input", "placeholder": "ornek@kurum.com"}),
            "phone": forms.TextInput(attrs={"class": "input", "placeholder": "05xx xxx xx xx"}),
            "is_active": forms.CheckboxInput(),
        }
