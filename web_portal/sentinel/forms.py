"""Validated Django forms for Authentication, Applications, Incidents, and Profiles."""

from django import forms
from django.contrib.auth.forms import UserCreationForm

from sentinel.models import Application, Incident, User


class UserRegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=User.Role.choices, initial=User.Role.MONITORING_USER)
    department = forms.CharField(max_length=100, required=False, initial="Site Reliability Engineering")

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "role", "department", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class ApplicationForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ("name", "environment", "service_tier", "endpoint_url", "status")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            css = "form-select" if name == "status" else "form-control"
            field.widget.attrs["class"] = css


class LogUploadForm(forms.Form):
    application = forms.ModelChoiceField(queryset=Application.objects.all(), widget=forms.Select(attrs={"class": "form-select"}))
    log_file = forms.FileField(required=False, widget=forms.ClearableFileInput(attrs={"class": "form-control"}))
    raw_logs = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control font-monospace",
                "rows": 5,
                "placeholder": "Paste raw log lines here or upload a .log/.txt/.json file...",
            }
        ),
    )

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("log_file") and not (cleaned.get("raw_logs") or "").strip():
            raise forms.ValidationError("Please upload a log file or paste raw log lines.")
        return cleaned


class IncidentUpdateForm(forms.ModelForm):
    class Meta:
        model = Incident
        fields = ("severity", "status", "assigned_to")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select"


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "department", "phone", "receive_email_alerts")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs["class"] = "form-check-input" if name == "receive_email_alerts" else "form-control"
