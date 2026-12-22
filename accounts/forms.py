import datetime
import io

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.db.models import Q
from django.utils import timezone

from . import geo, sat_dates
from .models import SUBJECT_CHOICES, Profile

MAX_PHOTO_BYTES = 200 * 1024
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
GMAIL_DOMAINS = ('gmail.com', 'googlemail.com')


def clean_gmail(value):
    email = (value or '').strip().lower()
    if email.rsplit('@', 1)[-1] not in GMAIL_DOMAINS:
        raise forms.ValidationError('Use your Gmail address (name@gmail.com).')
    return email


class LocationMixin:
    """Country + region fields. Region choices follow the chosen country; validated on the server."""

    def _setup_location(self):
        self.fields['country'] = forms.ChoiceField(choices=geo.countries(), initial=geo.DEFAULT_COUNTRY,
                                                   widget=forms.Select(attrs={'class': 'form-select', 'data-region-target': 'id_region'}))
        country = (self.data.get(self.add_prefix('country')) if self.is_bound else None) \
            or self.initial.get('country') or geo.DEFAULT_COUNTRY
        self.fields['region'] = forms.ChoiceField(choices=[('', 'Choose a region')] + list(geo.regions(country)),
                                                  required=False, widget=forms.Select(attrs={'class': 'form-select'}))
        self.has_regions = bool(geo.regions(country))

    def clean_location(self, cleaned):
        country = cleaned.get('country') or ''
        region = cleaned.get('region') or ''
        if not geo.is_valid_country(country):
            self.add_error('country', 'Choose a country from the list.')
            return cleaned
        if geo.regions(country):
            if not region:
                self.add_error('region', 'Choose your region.')
            elif not geo.is_valid_region(country, region):
                self.add_error('region', 'This region does not belong to the chosen country.')
        else:
            cleaned['region'] = ''
        return cleaned


class RegisterForm(LocationMixin, UserCreationForm):
    full_name = forms.CharField(max_length=200, widget=forms.TextInput(attrs={'class': 'form-control', 'autocomplete': 'name'}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control', 'autocomplete': 'email',
                                                            'placeholder': 'name@gmail.com'}))
    subjects = forms.MultipleChoiceField(choices=SUBJECT_CHOICES, widget=forms.CheckboxSelectMultiple,
                                         initial=['math', 'english'])

    class Meta:
        model = User
        fields = ('full_name', 'email')  # the Gmail is the login; the username is set to it on save

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._setup_location()
        for name in ('password1', 'password2'):
            self.fields[name].widget.attrs['class'] = 'form-control'
        self.fields['password1'].help_text = 'At least 8 characters, not only digits.'

    def clean_email(self):
        email = clean_gmail(self.cleaned_data['email'])
        if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
            raise forms.ValidationError('An account with this Gmail already exists. Log in instead.')
        return email

    def _post_clean(self):
        self.instance.username = self.cleaned_data.get('email') or ''
        super()._post_clean()

    def clean(self):
        return self.clean_location(super().clean())

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.username = self.cleaned_data['email']
        if commit:
            user.save()
            profile = user.profile
            profile.full_name = self.cleaned_data['full_name'].strip()
            profile.country = self.cleaned_data['country']
            profile.region = self.cleaned_data.get('region') or ''
            profile.subjects = self.cleaned_data['subjects']
            profile.save()
        return user


class ProfileForm(LocationMixin, forms.ModelForm):
    subjects = forms.MultipleChoiceField(choices=SUBJECT_CHOICES, widget=forms.CheckboxSelectMultiple)
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={'class': 'form-control'}))
    # Official SAT dates only (accounts/sat_dates.py): a list, not a calendar.
    test_date = forms.TypedChoiceField(label='SAT date', required=False, coerce=datetime.date.fromisoformat,
                                       empty_value=None, widget=forms.Select(attrs={'class': 'form-select'}))

    class Meta:
        model = Profile
        fields = ('full_name', 'image', 'phone', 'telegram', 'country', 'region', 'school',
                  'target_score', 'test_date', 'bio', 'subjects')
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'image': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+998 90 123 45 67'}),
            'telegram': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '@username'}),
            'school': forms.TextInput(attrs={'class': 'form-control'}),
            'target_score': forms.NumberInput(attrs={'class': 'form-control', 'min': 400, 'max': 1600, 'step': 10}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._setup_location()
        self.fields['full_name'].required = True
        current = self.instance.test_date if self.instance and self.instance.pk else None
        self.fields['test_date'].choices = [('', 'Not decided yet')] + sat_dates.choices(timezone.localdate(), keep=current)
        if current:
            self.initial['test_date'] = current.isoformat()
        if self.instance and self.instance.pk:
            self.fields['email'].initial = self.instance.user.email
            self.initial['subjects'] = self.instance.subject_list

    def clean_target_score(self):
        v = self.cleaned_data.get('target_score')
        if v is not None and not 400 <= v <= 1600:
            raise forms.ValidationError('A SAT score is between 400 and 1600.')
        return v

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if not email:
            if self.instance.user.is_staff:
                return email
            raise forms.ValidationError('Your Gmail is how you log in, so it is required.')
        if not self.instance.user.is_staff:
            email = clean_gmail(email)
        taken = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exclude(pk=self.instance.user_id)
        if taken.exists():
            raise forms.ValidationError('Another account uses this Gmail.')
        return email

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if not image or not hasattr(image, 'content_type'):
            return image  # unchanged or cleared
        if image.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError('The photo is too large (max 8 MB).')
        try:
            return shrink_photo(image)
        except Exception:
            raise forms.ValidationError('This file is not an image we can read.')

    def clean(self):
        return self.clean_location(super().clean())

    def save(self, commit=True):
        profile = super().save(commit=False)
        if commit:
            profile.save()
            email = self.cleaned_data.get('email')
            user = profile.user
            if email is not None and email != user.email:
                if user.username == user.email:  # accounts made with a Gmail keep username == Gmail
                    user.username = email or user.username
                user.email = email
                user.save(update_fields=['email', 'username'])
        return profile


def shrink_photo(upload, max_bytes=MAX_PHOTO_BYTES):
    """Square-crop, resize and re-encode as JPEG until it fits in max_bytes."""
    from PIL import Image, ImageOps

    img = Image.open(upload)
    img = ImageOps.exif_transpose(img).convert('RGB')
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side))
    data = None
    for size in (512, 400, 320, 256, 200):
        frame = img.resize((min(size, side),) * 2, Image.LANCZOS)
        for quality in (85, 75, 65, 55):
            buf = io.BytesIO()
            frame.save(buf, 'JPEG', quality=quality, optimize=True)
            data = buf
            if buf.tell() <= max_bytes:
                break
        if data.tell() <= max_bytes:
            break
    data.seek(0)
    return InMemoryUploadedFile(data, 'image', 'photo.jpg', 'image/jpeg', data.getbuffer().nbytes, None)
