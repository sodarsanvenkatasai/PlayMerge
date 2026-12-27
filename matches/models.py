from django.conf import settings
from django.db import models
from django.db.models import F, Q

USER = settings.AUTH_USER_MODEL
PROTECT = models.PROTECT


class Match(models.Model):
    class Audience(models.TextChoices):
        ALL = "ALL", "Open to all"
        WOMEN = "WOMEN", "Women only"
        MEN = "MEN", "Men only"

    audience = models.CharField(max_length=5, choices=Audience.choices, default=Audience.ALL)

    class State(models.TextChoices):
        OPEN = "OPEN"
        LOCKED = "LOCKED"
        COMPLETED = "COMPLETED"
        CANCELLED = "CANCELLED"

    host = models.ForeignKey(USER, on_delete=PROTECT)
    request_id = models.UUIDField()
    publish_payload = models.JSONField()
    city = models.SlugField(max_length=60)
    area = models.CharField(max_length=60)
    venue = models.CharField(max_length=100)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    cutoff_at = models.DateTimeField()
    capacity = models.PositiveSmallIntegerField()
    host_size = models.PositiveSmallIntegerField()
    confirmed = models.PositiveSmallIntegerField()
    total_paise = models.PositiveIntegerField()
    version = models.PositiveBigIntegerField(default=1)
    state = models.CharField(max_length=12, choices=State.choices, default=State.OPEN)
    hidden = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["city", "state", "starts_at"]),
            models.Index(fields=["state", "cutoff_at"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["host", "request_id"], name="publication_once"),
            models.CheckConstraint(
                condition=Q(host_size__gte=1, host_size__lt=F("capacity"), capacity__lte=30),
                name="sensible_capacity",
            ),
            models.CheckConstraint(
                condition=(
                    Q(state="CANCELLED", confirmed=0)
                    | Q(
                        state__in=["OPEN", "LOCKED", "COMPLETED"],
                        confirmed__gte=F("host_size"),
                        confirmed__lte=F("capacity"),
                    )
                ),
                name="match_counts",
            ),
            models.CheckConstraint(
                condition=Q(total_paise__range=(100, 10000000)), name="valid_total"
            ),
            models.CheckConstraint(
                condition=Q(cutoff_at__lt=F("starts_at"), starts_at__lt=F("ends_at")),
                name="valid_dates",
            ),
        ]

    def __str__(self):
        return f"{self.venue} (#{self.pk})"

    @property
    def vacancies(self):
        return self.capacity - self.confirmed if self.state == "OPEN" else 0

    @property
    def cap_paise(self):
        return (self.total_paise + self.host_size - 1) // self.host_size

    @property
    def full_share_paise(self):
        return average(self.total_paise, self.capacity)

    @property
    def estimate_paise(self):
        return average(self.total_paise, self.confirmed) if self.confirmed else 0


def average(total, n):
    return (2 * total + n) // (2 * n)


class Booking(models.Model):
    women = models.PositiveSmallIntegerField(default=0)
    men = models.PositiveSmallIntegerField(default=0)
    contact_phone = models.CharField(max_length=13, blank=True)
    contact_whatsapp = models.BooleanField(default=False)
    match = models.ForeignKey(Match, on_delete=PROTECT, related_name="bookings")
    leader = models.ForeignKey(USER, on_delete=PROTECT)
    size = models.PositiveSmallIntegerField()
    is_host = models.BooleanField(default=False)
    status = models.CharField(max_length=12, default="CONFIRMED")
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True)
    accepted_cap_paise = models.PositiveIntegerField()

    class Meta:
        indexes = [
            models.Index(fields=["match", "status", "id"]),
            models.Index(fields=["leader", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["match", "leader"],
                condition=Q(status="CONFIRMED"),
                name="one_live_party",
            ),
            models.UniqueConstraint(
                fields=["match"], condition=Q(is_host=True), name="one_host_party"
            ),
            models.CheckConstraint(condition=Q(size__range=(1, 30)), name="party_size_range"),
            models.CheckConstraint(
                condition=Q(size__gte=F("women") + F("men")), name="reported_within_size"
            ),
        ]


class Interest(models.Model):
    auto_cap = models.PositiveIntegerField(null=True)
    match = models.ForeignKey(Match, on_delete=PROTECT, related_name="interests")
    leader = models.ForeignKey(USER, on_delete=PROTECT)
    size = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=12, default="ACTIVE")
    created_at = models.DateTimeField(auto_now_add=True)
    invited_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [
            models.Index(fields=["match", "status", "id"]),
            models.Index(fields=["leader", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["match", "leader"],
                condition=Q(status__in=["ACTIVE", "INVITED"]),
                name="one_interest",
            ),
            models.CheckConstraint(condition=Q(size__range=(1, 29)), name="interest_size"),
        ]


class Due(models.Model):
    reference = models.CharField(max_length=40, blank=True)
    evidence = models.BinaryField(null=True)
    review = models.CharField(max_length=20, blank=True)
    note = models.CharField(max_length=240, blank=True)
    refund = models.CharField(max_length=20, blank=True)
    refund_ref = models.CharField(max_length=60, blank=True)
    revision = models.PositiveIntegerField(default=0)
    gateway_link = models.CharField(max_length=60, blank=True)
    gateway_url = models.URLField(blank=True)
    gateway_payment = models.CharField(max_length=60, blank=True)
    gateway_ref = models.CharField(max_length=40, blank=True)
    checked_at = models.DateTimeField(null=True)

    @property
    def needs_chat(self):
        return (
            self.review == "DISPUTED"
            or self.refund in {"DUE", "SENT", "PROCESSING", "FAILED"}
            or (self.booking.match.state != "CANCELLED" and not self.paid)
            or (
                self.booking.match.state == "CANCELLED"
                and self.review in {"SUBMITTED", "REJECTED"}
            )
        )

    @property
    def collectible(self):
        return not self.paid and self.booking.match.state != "CANCELLED" and not self.refund

    booking = models.OneToOneField(Booking, on_delete=PROTECT)
    amount_paise = models.PositiveIntegerField()
    paid = models.BooleanField(default=False)
    paid_at = models.DateTimeField(null=True)
    paid_by = models.ForeignKey(USER, on_delete=PROTECT, null=True)


class Command(models.Model):
    match = models.ForeignKey(Match, on_delete=PROTECT)
    actor = models.ForeignKey(USER, on_delete=PROTECT)
    request_id = models.UUIDField()
    action = models.CharField(max_length=20)
    payload = models.JSONField()
    response = models.JSONField()
    http_status = models.PositiveSmallIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["match", "actor", "request_id"], name="command_once"
            )
        ]


class Event(models.Model):
    match = models.ForeignKey(Match, on_delete=PROTECT, related_name="events")
    version = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=24)
    actor = models.ForeignKey(USER, on_delete=PROTECT, null=True)
    details = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["match", "version"], name="one_event_per_version")
        ]


class Meetup(models.Model):
    upi_id = models.CharField(max_length=100, blank=True)
    match = models.OneToOneField(Match, on_delete=models.CASCADE, related_name="meetup")
    address = models.CharField(max_length=300)
    map_pin = models.CharField(max_length=2048, blank=True)
    phone = models.CharField(max_length=13)
    authority_name = models.CharField(max_length=100, blank=True)
    authority_phone = models.CharField(max_length=13, blank=True)
    whatsapp = models.BooleanField(default=False)


class ChatMessage(models.Model):
    payment_only = models.BooleanField(default=False)
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="chat")
    sender = models.ForeignKey(USER, on_delete=PROTECT)
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["booking", "id"])]


class Proof(models.Model):
    match = models.OneToOneField(Match, on_delete=models.CASCADE, related_name="proof")
    jpeg = models.BinaryField()
    payment_jpeg = models.BinaryField(null=True)
    share_payment = models.BooleanField(default=False)
    uploaded_at = models.DateTimeField(auto_now=True)


class Review(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE)
    author = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="reviews_given")
    player = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="reviews_received")
    score = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=400, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["match", "author", "player"], name="one_match_review"
            ),
            models.CheckConstraint(
                condition=Q(score__range=(1, 5)) & ~Q(author=F("player")), name="valid_review"
            ),
        ]


class Preferences(models.Model):
    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="game_preferences")
    whatsapp_number = models.CharField(max_length=13, blank=True)
    # Unverified local signup details cannot authorize password recovery.
    pending_email = models.EmailField(blank=True)


class Alert(models.Model):
    user = models.ForeignKey(USER, on_delete=models.CASCADE, related_name="game_alerts")
    match = models.ForeignKey(Match, on_delete=models.CASCADE)
    title = models.CharField(max_length=96)
    created_at = models.DateTimeField(auto_now_add=True)
    seen = models.BooleanField(default=False)
    delivery = models.CharField(max_length=16, default="in_app")
    provider_id = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "seen", "id"]),
            models.Index(fields=["delivery", "id"]),
        ]


class RecoveryEmail(models.Model):
    user = models.OneToOneField(USER, on_delete=models.CASCADE, related_name="recovery_email")
    address = models.EmailField(unique=True)
    verified_at = models.DateTimeField(auto_now=True)


class EmailChallenge(models.Model):
    # An unregistered reset request receives the same UI but no usable code.
    id = models.UUIDField(primary_key=True, editable=False)
    user = models.ForeignKey(USER, on_delete=models.CASCADE, null=True)
    purpose = models.CharField(max_length=10)
    address_key = models.CharField(max_length=64, db_index=True)
    digest = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(db_index=True)
    approved_at = models.DateTimeField(null=True)
