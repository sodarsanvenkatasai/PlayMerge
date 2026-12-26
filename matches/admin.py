from django.contrib import admin
from django.db import transaction

from .models import Booking, Due, Event, Interest, Match
from .services import record


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Match)
class MatchAdmin(ReadOnly):
    list_display = (
        "id",
        "venue",
        "city",
        "starts_at",
        "host",
        "state",
        "confirmed",
        "capacity",
        "hidden",
    )
    list_filter = ("state", "hidden")
    actions = ("hide", "unhide")

    def toggle(self, request, qs, value):
        if not request.user.has_perm("matches.change_match"):
            raise PermissionError
        for pk in qs.values_list("pk", flat=True):
            with transaction.atomic():
                m = Match.objects.select_for_update().get(pk=pk)
                m.hidden = value
                record(m, request.user, "visibility", {"hidden": value})

    @admin.action(description="Hide selected matches from search", permissions=["moderate"])
    def hide(self, request, qs):
        self.toggle(request, qs, True)

    @admin.action(description="Restore selected matches", permissions=["moderate"])
    def unhide(self, request, qs):
        self.toggle(request, qs, False)

    def has_moderate_permission(self, request):
        return request.user.has_perm("matches.change_match")


admin.site.register([Booking, Interest, Due, Event], ReadOnly)
