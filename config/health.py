from django.db import connection
from django.http import JsonResponse


def health_check(request):
    """Readiness probe: Django responds and its primary database accepts queries."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        # Never disclose database errors or credentials to unauthenticated callers.
        return JsonResponse({"status": "unavailable"}, status=503)

    return JsonResponse({"status": "ok"})
