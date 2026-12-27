import re
from datetime import timedelta
from urllib.parse import urlsplit

from django import forms
from django.utils import timezone
from django.utils.text import slugify

from .models import Match
from .rules import BOOKING_LEAD, MAX_DURATION, MIN_DURATION


def first_start():
    # The cutoff must be strictly in the future. Pick the next whole minute.
    return (timezone.localtime() + BOOKING_LEAD).replace(second=0, microsecond=0) + timedelta(
        minutes=1
    )


def picker_time(value):
    return value.strftime("%Y-%m-%dT%H:%M")


class ScheduleForm(forms.Form):
    city = forms.CharField(max_length=60, initial="Hyderabad")
    area = forms.CharField(
        min_length=1, max_length=60, widget=forms.TextInput(attrs={"placeholder": "Madhapur"})
    )
    venue = forms.CharField(
        min_length=2,
        max_length=100,
        label="Turf name",
        widget=forms.TextInput(attrs={"placeholder": "Madhapur Turf"}),
    )
    starts_at = forms.DateTimeField(
        label="Start (IST)", widget=forms.DateTimeInput(attrs={"type": "datetime-local"})
    )
    ends_at = forms.DateTimeField(
        label="End (IST)", widget=forms.DateTimeInput(attrs={"type": "datetime-local"})
    )
    capacity = forms.IntegerField(min_value=2, max_value=30, initial=10, label="Total players")
    host_size = forms.IntegerField(
        min_value=1, max_value=29, initial=6, label="Already playing (include yourself)"
    )
    total_inr = forms.DecimalField(
        min_value=1,
        max_value=100000,
        max_digits=8,
        decimal_places=2,
        label="Total turf cost (₹)",
        widget=forms.NumberInput(attrs={"placeholder": "2000"}),
    )
    audience = forms.ChoiceField(
        label="Who can join?",
        choices=Match.Audience.choices,
        initial=Match.Audience.ALL,
        required=False,
    )
    women = forms.IntegerField(min_value=0, max_value=29, required=False, label="Women")
    men = forms.IntegerField(min_value=0, max_value=29, required=False, label="Men")
    request_id = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        earliest = first_start()
        self.fields["starts_at"].widget.attrs.update(
            {
                "min": picker_time(earliest),
                "aria-describedby": "start-hint",
                "data-lead": int(BOOKING_LEAD.total_seconds() // 60),
            }
        )
        self.fields["ends_at"].widget.attrs.update(
            {
                "min": picker_time(earliest + MIN_DURATION),
                "aria-describedby": "end-hint",
                "data-shortest": int(MIN_DURATION.total_seconds() // 60),
                "data-longest": int(MAX_DURATION.total_seconds() // 60),
            }
        )

    def clean_city(self):
        city = slugify(self.cleaned_data["city"])
        if not city:
            raise forms.ValidationError("Enter a city using English letters.")
        return city

    def clean(self):
        data = super().clean()
        data["audience"] = data.get("audience") or Match.Audience.ALL
        for name in ("women", "men"):
            if name in data:
                data[name] = data[name] or 0
        start, end = data.get("starts_at"), data.get("ends_at")
        if start and start < first_start():
            self.add_error("starts_at", "Start more than an hour from now.")
        if start and end and not MIN_DURATION <= end - start <= MAX_DURATION:
            self.add_error("ends_at", "Select a duration of 30 minutes to 4 hours.")
        if data.get("host_size", 0) >= data.get("capacity", 31):
            self.add_error("host_size", "Leave at least one spot open.")
        return data


class Filters(forms.Form):
    waitlist = forms.BooleanField(required=False)
    players = forms.ChoiceField(
        required=False,
        choices=[
            ("", "Any match"),
            *Match.Audience.choices,
            ("WITH_WOMEN", "Women playing"),
            ("WITH_MEN", "Men playing"),
            ("MIXED", "Women & men playing"),
        ],
    )
    city = forms.CharField(
        required=False, max_length=60, widget=forms.TextInput(attrs={"placeholder": "Any city"})
    )
    date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    seats = forms.TypedChoiceField(
        required=False,
        coerce=int,
        empty_value=1,
        choices=[(i, f"{i} player" + ("s" if i > 1 else "")) for i in range(1, 30)],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["date"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean_date(self):
        day = self.cleaned_data.get("date")
        if day and day < timezone.localdate():
            raise forms.ValidationError("Choose today or a later date (IST).")
        return day


def indian_mobile(phone):
    if not phone:
        return ""
    number = re.sub(r"[\s()-]", "", phone)
    match = re.fullmatch(r"(?:(?:\+?91)|0)?([6-9][0-9]{9})", number)
    if not match:
        raise forms.ValidationError(
            "Enter a 10-digit Indian mobile number, optionally starting with +91."
        )
    return "+91" + match[1]


class MeetupForm(forms.Form):
    upi_id = forms.RegexField(
        regex=r"\A[A-Za-z0-9][A-Za-z0-9._-]{1,78}@[a-zA-Z0-9]{2,20}\Z",
        required=False,
        max_length=100,
        label="Host UPI ID (optional)",
        widget=forms.TextInput(attrs={"placeholder": "name@bank", "autocomplete": "off"}),
        help_text="Check your UPI ID carefully. Confirmed guests can pay you after the roster locks.",
        error_messages={"invalid": "Enter a valid UPI ID such as name@bank."},
    )
    address = forms.CharField(
        label="Full turf address and entrance",
        min_length=8,
        max_length=300,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Street, building, gate number and nearest landmark",
            }
        ),
    )
    map_pin = forms.CharField(
        label="Google Maps pin (optional)",
        required=False,
        max_length=2048,
        widget=forms.TextInput(
            attrs={"placeholder": "Paste a Maps share link or latitude, longitude"}
        ),
        help_text="In Google Maps, select the turf entrance, then Share → Copy link. Without a pin, Maps searches the address.",
    )
    phone = forms.CharField(
        label="Host mobile (required)",
        max_length=24,
        widget=forms.TextInput(
            attrs={
                "type": "tel",
                "autocomplete": "off",
                "placeholder": "10-digit Indian mobile number",
            }
        ),
        help_text="Confirmed group leaders can call this number. WhatsApp is optional.",
    )
    whatsapp = forms.BooleanField(
        label="This number also accepts WhatsApp messages", required=False
    )

    authority_name = forms.CharField(
        max_length=100,
        label="Box authority name (required)",
        widget=forms.TextInput(attrs={"placeholder": "Turf manager or booking office"}),
    )
    authority_phone = forms.CharField(
        max_length=24,
        label="Box authority mobile (required)",
        widget=forms.TextInput(
            attrs={
                "type": "tel",
                "autocomplete": "off",
                "placeholder": "10-digit Indian mobile number",
            }
        ),
        help_text="Only share a number the turf has agreed to give to confirmed groups.",
    )

    def clean_phone(self):
        return indian_mobile(self.cleaned_data["phone"])

    def clean_authority_phone(self):
        return indian_mobile(self.cleaned_data["authority_phone"])

    def clean_map_pin(self):
        pin = self.cleaned_data["map_pin"]
        if not pin:
            return ""
        coords = re.fullmatch(
            r"(-?[0-9]{1,3}(?:\.[0-9]+)?)\s*,\s*(-?[0-9]{1,3}(?:\.[0-9]+)?)", pin
        )
        if coords and abs(float(coords[1])) <= 90 and abs(float(coords[2])) <= 180:
            return ",".join(coords.groups())
        try:
            url = urlsplit(pin)
            domain = url.netloc.lower()
            valid = (
                url.scheme == "https"
                and not re.search(r"[\s\\\x00-\x1f]", pin)
                and (
                    (
                        domain == "maps.app.goo.gl"
                        and re.fullmatch(r"/[A-Za-z0-9_-]+/?", url.path)
                    )
                    or (
                        domain == "goo.gl" and re.fullmatch(r"/maps/[A-Za-z0-9_-]+/?", url.path)
                    )
                    or (
                        domain
                        in (
                            "www.google.com",
                            "google.com",
                            "www.google.co.in",
                            "google.co.in",
                            "maps.google.com",
                            "maps.google.co.in",
                        )
                        and (
                            url.path.startswith("/maps/")
                            or (url.path == "/maps" and url.query)
                            or (
                                domain.startswith("maps.")
                                and url.path in ("", "/")
                                and url.query
                            )
                        )
                    )
                )
            )
        except ValueError:
            valid = False
        if not valid:
            raise forms.ValidationError(
                "Use an HTTPS Google Maps share link or valid latitude, longitude."
            )
        return pin


class ChatForm(forms.Form):
    text = forms.CharField(
        label="Your message",
        max_length=500,
        widget=forms.Textarea(
            attrs={"rows": 2, "placeholder": "Ask about the gate, parking or arrival time…"}
        ),
    )


class ContactForm(forms.Form):
    phone = forms.CharField(
        max_length=24,
        label="Your Indian mobile number",
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    clean_phone = MeetupForm.clean_phone
    whatsapp = forms.BooleanField(required=False, label="Let this host contact me on WhatsApp")


class ProofForm(forms.Form):
    proof = forms.FileField(
        label="Booking receipt (required)",
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        error_messages={"required": "Upload the turf booking receipt."},
    )
    payment_picture = forms.FileField(
        label="Payment picture (required)",
        error_messages={"required": "Upload a picture of your payment to the turf."},
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
    )
    share_payment = forms.BooleanField(
        required=False, label="Share the payment picture with confirmed group leaders"
    )

    def __init__(self, *args, existing=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_payment = bool(existing and existing["has_payment"])
        if existing:
            self.fields["proof"].required = False
            self.fields["proof"].label = "Replace booking receipt"
            self.initial["share_payment"] = existing["share_payment"]

        if self.has_payment:
            self.fields["payment_picture"].required = False
            self.fields["payment_picture"].label = "Replace payment picture"

    def clean(self):
        data = super().clean()
        if data.get("proof") and data["proof"] == data.get("payment_picture"):
            self.add_error(
                "payment_picture", "Choose two different images for the receipt and payment."
            )
        return data

    def clean_proof(self):
        return self.image(self.cleaned_data["proof"])

    def clean_payment_picture(self):
        return self.image(self.cleaned_data["payment_picture"])

    @staticmethod
    def image(upload):
        import io

        from PIL import Image, ImageOps

        if not upload:
            return None
        if upload.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Use an image up to 5 MB.")
        try:
            with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height > 16000000 or getattr(
                    image, "is_animated", False
                ):
                    raise forms.ValidationError(
                        "Choose a still image of at most 16 megapixels."
                    )
                image.thumbnail((1800, 1800))
                out = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(out, "JPEG", quality=85)
                return out.getvalue()
        except (
            Image.DecompressionBombError,
            OSError,
            ValueError,
            SyntaxError,
            OverflowError,
        ) as exc:
            raise forms.ValidationError("Choose a readable JPG, PNG or WebP image.") from exc


class ReviewForm(forms.Form):
    score = forms.TypedChoiceField(
        choices=[(v, str(v) + " out of 5") for v in range(5, 0, -1)],
        coerce=int,
        widget=forms.RadioSelect,
    )
    comment = forms.CharField(
        required=False,
        max_length=400,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "How was it playing together?"}),
    )
