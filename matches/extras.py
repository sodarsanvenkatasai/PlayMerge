"""Participant-only match facilities."""

from urllib.parse import quote, urlencode
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .accounts import qr
from .alerts import notify
from .forms import ContactForm, ReviewForm
from .models import Match, Proof, Review
from .services import record, roster

ACTIVE = ("OPEN", "LOCKED")


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def contact(request, pk):
    games = Match.objects.select_for_update() if request.method == "POST" else Match.objects
    game = get_object_or_404(games, pk=pk, state__in=ACTIVE, ends_at__gt=timezone.now())
    guest = get_object_or_404(roster(game), leader=request.user, is_host=False)
    form = ContactForm(
        request.POST if request.method == "POST" else None,
        initial={"phone": guest.contact_phone, "whatsapp": guest.contact_whatsapp},
    )
    remove = request.POST.get("action") == "remove"
    if request.method == "POST" and (remove or form.is_valid()):
        guest.contact_phone = "" if remove else form.cleaned_data["phone"]
        guest.contact_whatsapp = False if remove else form.cleaned_data["whatsapp"]
        guest.save(update_fields=["contact_phone", "contact_whatsapp"])
        record(game, request.user, "contact", {})
        notify(game, [game.host_id], "A group updated its contact preference")
        messages.success(
            request, "Sharing stopped." if remove else "Phone shared with this host only."
        )
        return redirect("detail", pk=pk)
    return render(
        request, "matches/contact.html", {"match": game, "guest": guest, "form": form}
    )


@login_required
@never_cache
@require_GET
def proof_image(request, pk, payment=False):
    game = get_object_or_404(Match, pk=pk, state__in=ACTIVE, ends_at__gt=timezone.now())
    get_object_or_404(roster(game), leader=request.user)
    images = Proof.objects.filter(match=game)
    field = "payment_jpeg" if payment else "jpeg"
    if payment:
        images = images.filter(payment_jpeg__isnull=False)
        if request.user.pk != game.host_id:
            images = images.filter(share_payment=True)
    picture = get_object_or_404(images.only(field))
    response = HttpResponse(bytes(getattr(picture, field)), content_type="image/jpeg")
    filename = "payment-picture" if payment else "booking-proof"
    response["Content-Disposition"] = f'inline; filename="{filename}.jpg"'
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def payment(game, dues):
    meetup = getattr(game, "meetup", None)
    if not meetup or not meetup.upi_id:
        return None
    due = next(
        (
            row
            for row in dues
            if row.collectible
            and not row.booking.is_host
            and not row.gateway_ref
            and not row.review
        ),
        None,
    )
    if not due:
        return None
    whole, frac = divmod(due.amount_paise, 100)
    ref = "PM" + uuid4().hex[:22]
    params = {
        "pa": meetup.upi_id,
        "pn": game.host.username,
        "tr": ref,
        "tn": f"PlayMerge game {game.pk} group {due.booking_id}",
        "am": f"{whole}.{frac:02d}",
        "cu": "INR",
    }
    uri = "upi://pay?" + urlencode(params, quote_via=quote)
    return {"id": meetup.upi_id, "uri": uri, "qr": qr(uri), "due": due}


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def reviews(request, pk):
    game = get_object_or_404(Match, pk=pk, state="COMPLETED")
    get_object_or_404(roster(game), leader=request.user)
    others = roster(game).exclude(leader=request.user).select_related("leader")
    if request.method == "POST":
        target = request.POST.get("player", "")
        if not (target.isascii() and target.isdigit() and len(target) <= 18):
            return HttpResponse("Select a player.", status=400)
        guest = get_object_or_404(others, leader_id=int(target))
        form = ReviewForm(request.POST)
        if form.is_valid():
            Review.objects.update_or_create(
                match=game, author=request.user, player=guest.leader, defaults=form.cleaned_data
            )
            messages.success(request, "Your review was saved.")
            return redirect("reviews", pk=pk)
        messages.error(request, "Choose 1–5 stars and keep the review under 400 characters.")
    saved = {r.player_id: r for r in Review.objects.filter(match=game, author=request.user)}
    stats = {
        r["player_id"]: r
        for r in Review.objects.filter(player_id__in=others.values("leader_id"))
        .values("player_id")
        .annotate(average=Avg("score"), total=Count("id"))
    }
    rows = [(g, saved.get(g.leader_id), stats.get(g.leader_id)) for g in others]
    return render(
        request,
        "matches/reviews.html",
        {
            "match": game,
            "rows": rows,
            "stars": range(1, 6),
            "received": Review.objects.filter(match=game, player=request.user).select_related(
                "author"
            ),
        },
    )
