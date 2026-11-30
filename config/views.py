from django.db import connection
from django.http import JsonResponse


def root(request):
    """Friendly API root so the base URL isn't a bare 404. No auth."""
    return JsonResponse({"service": "warehouse-api", "health": "/health/"})


def health(request):
    """Liveness + DB check. No auth. Returns 200 {"status": "ok"}."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        cursor.fetchone()
    return JsonResponse({"status": "ok"})
