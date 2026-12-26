import json
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

from .models import Match
from .selectors import summary, visible
from .services import FIELDS, Problem, execute, recommendations
from .views import limited


def error(code, text, status):
    return JsonResponse({"code": code, "message": text}, status=status)


@never_cache
def endpoint(request, pk, action="summary"):
    read = action in ("summary", "suggestions")
    if action not in FIELDS and not read:
        return error("NOT_FOUND", "Unknown action.", 404)
    if request.method != ("GET" if read else "POST"):
        return error("METHOD", "Unsupported method.", 405)
    if action != "summary" and not request.user.is_authenticated:
        return error("LOGIN", "Please sign in.", 401)
    try:
        if pk > 2**63 - 1:
            raise Match.DoesNotExist
        if read:
            m = visible(request.user).get(pk=pk)
            if action == "summary":
                return JsonResponse(summary(m, request.user))
            if request.user.pk != m.host_id:
                return error("FORBIDDEN", "Only the host can see requests.", 403)
            options = recommendations(m)
            return JsonResponse(
                {
                    "version": m.version,
                    "vacancies": summary(m, request.user)["vacancies"],
                    "interest_ids": [x.id for x in options],
                    "sizes": [x.size for x in options],
                    "seats_filled": sum(x.size for x in options),
                }
            )
        if limited(request, "commands", 80):
            return error("SLOW_DOWN", "Wait a minute and try again.", 429)
        if request.content_type != "application/json":
            return error("CONTENT_TYPE", "Expected JSON.", 400)
        try:
            if len(request.body) > 8192:
                raise RequestDataTooBig()
            data = json.loads(request.body)
            if not isinstance(data, dict):
                raise TypeError()
            key = UUID(str(data.pop("request_id")))
        except (ValueError, TypeError, KeyError, RequestDataTooBig, RecursionError):
            return error("INVALID_JSON", "Send a JSON object with a request UUID.", 400)
        response, status = execute(request.user, pk, action, data, key)
        return JsonResponse(response, status=status)
    except Problem as exc:
        return JsonResponse(exc.body, status=exc.status)
    except Match.DoesNotExist:
        return error("NOT_FOUND", "Match not found.", 404)
