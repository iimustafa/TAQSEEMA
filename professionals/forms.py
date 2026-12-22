from django import forms
from django.db.models import Q
from django.utils import timezone

from matches.models import Match
from tournaments.models import Tournament

from .models import (
    SERVICE_TYPES, Album, Kind, PortfolioCategory, PortfolioItem, ProfessionalProfile, ProRequest, Qualification,
    ServiceType, Specialty, WorkEntry,
)

GROUPS = {Kind.PHOTOGRAPHER: ["photo"], Kind.COMMENTATOR: ["style"], Kind.REFEREE: ["role", "referee"]}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        if self.required and not files:
            raise forms.ValidationError("اختر صورة وحدة على الأقل.")
        return [super(MultipleImageField, self).clean(f, initial) for f in files]


class ProfileForm(forms.ModelForm):
    class Meta:
        model = ProfessionalProfile
        fields = ("display_name", "avatar", "city", "service_cities", "years_experience", "bio", "specialties", "languages",
                  "competitions", "availability", "availability_note", "price_from", "price_note", "contact_info",
                  "is_published", "show_assessments")
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 4}),
            "specialties": forms.CheckboxSelectMultiple,
            "avatar": forms.FileInput(attrs={"accept": "image/*"}),
        }

    def __init__(self, *args, kind, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        self.fields["specialties"].queryset = Specialty.objects.filter(is_active=True, group__in=GROUPS[kind])
        self.fields["specialties"].label = {Kind.PHOTOGRAPHER: "تخصصات التصوير", Kind.COMMENTATOR: "أسلوبك في التعليق",
                                            Kind.REFEREE: "أدوارك وتخصصاتك في التحكيم"}[kind]
        self.fields["city"].choices = [("", "اختر المدينة")] + [c for c in self.fields["city"].choices if c[0]]
        if kind != Kind.COMMENTATOR:
            del self.fields["languages"]
        if kind == Kind.PHOTOGRAPHER:
            del self.fields["show_assessments"]
        self.fields["display_name"].help_text = "الاسم اللي يطلع للناس في ملفك."
        if kind == Kind.REFEREE:
            from .licensing import fields as license_fields

            options = license_fields()
            done = list(self.instance.licenses.filter(status="approved").values_list("test_id", flat=True)) if self.instance.pk else []
            options = options.exclude(pk__in=done)
            if options.exists():
                self.fields["license_test"] = forms.ModelChoiceField(
                    queryset=options, widget=forms.RadioSelect, empty_label=None, required=not done,
                    label="مجال التحكيم اللي تبغى شهادته" if not done else "تبغى شهادة في مجال ثاني؟",
                    help_text="بعد ما تحفظ يطلع لك اختبار هالمجال. إذا اجتزته تصدر شهادتك باسمك على طول.",
                )
                self.fields["license_test"].label_from_instance = lambda t: str(t.role)

    def clean_avatar(self):
        image = self.cleaned_data.get("avatar")
        if image and hasattr(image, "size") and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("الصورة أكبر من ٥ ميقا.")
        return image


class WorkForm(forms.ModelForm):
    class Meta:
        model = WorkEntry
        fields = ("title", "year", "description")


class QualificationForm(forms.ModelForm):
    class Meta:
        model = Qualification
        fields = ("title", "issuer", "year", "document")
        widgets = {"document": forms.FileInput(attrs={"accept": ".pdf,image/*"})}

    def clean_document(self):
        doc = self.cleaned_data["document"]
        if doc.size > 8 * 1024 * 1024:
            raise forms.ValidationError("المستند أكبر من ٨ ميقا.")
        head = doc.read(8)
        doc.seek(0)
        if not (head.startswith(b"%PDF") or head.startswith(b"\xff\xd8") or head.startswith(b"\x89PNG")):
            raise forms.ValidationError("ارفع المستند PDF أو صورة JPG/PNG.")
        return doc


class _EventLinks(forms.ModelForm):
    """Match / tournament pickers limited to the photographer's own events in Taqseema."""

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["match"].queryset = Match.objects.filter(Q(organizer=user) | Q(participants__player=user)).distinct().order_by("-start")
        self.fields["tournament"].queryset = Tournament.objects.filter(
            Q(organizer=user) | Q(entries__team__memberships__player=user)).distinct().order_by("-starts_on")
        self.fields["category"].queryset = PortfolioCategory.objects.filter(is_active=True)
        self.fields["match"].help_text = "الربط يطلع «عمل موثّق في تقسيمة» بس لو كنت مصوّر المباراة عن طريق طلب توظيف مكتمل."


class AlbumForm(_EventLinks):
    class Meta:
        model = Album
        fields = ("title", "description", "category", "event_name", "event_date", "match", "tournament", "is_public")
        widgets = {"event_date": forms.DateInput(attrs={"type": "date"})}


class UploadForm(forms.Form):
    photos = MultipleImageField(label="الصور", widget=MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "multiple": True}))
    album = forms.ModelChoiceField(Album.objects.none(), required=False, label="الألبوم", empty_label="بدون ألبوم")
    category = forms.ModelChoiceField(PortfolioCategory.objects.none(), required=False, label="التصنيف", empty_label="بدون تصنيف")

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["album"].queryset = profile.albums.filter(is_archived=False)
        self.fields["category"].queryset = PortfolioCategory.objects.filter(is_active=True)


class ItemForm(_EventLinks):
    class Meta:
        model = PortfolioItem
        fields = ("title", "description", "album", "category", "event_name", "match", "tournament", "is_public")

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, user=profile.user, **kwargs)
        self.fields["album"].queryset = profile.albums.filter(is_archived=False)


class HireForm(forms.ModelForm):
    class Meta:
        model = ProRequest
        fields = ("service_type", "starts_at", "ends_at", "venue", "match", "tournament", "description", "agreed_price",
                  "requester_contact")
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "مثلاً: تصوير نهائي البطولة، ساعتين، أبغى ٥٠ صورة معدّلة."}),
        }

    def __init__(self, *args, profile, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service_type"].choices = [(v, ServiceType(v).label) for v in SERVICE_TYPES[profile.kind]]
        self.fields["match"].queryset = Match.objects.filter(organizer=user, status=Match.Status.OPEN, start__gt=timezone.now())
        self.fields["tournament"].queryset = Tournament.objects.filter(organizer=user)
        self.fields["match"].empty_label = "بدون ربط"
        self.fields["tournament"].empty_label = "بدون ربط"
        for name in ("starts_at", "ends_at"):
            self.fields[name].input_formats = ["%Y-%m-%dT%H:%M"]
