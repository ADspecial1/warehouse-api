from django.db import connection
from django.http import JsonResponse


def health(request):
    """Liveness + DB check. No auth. Returns 200 {"status": "ok"}."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})
