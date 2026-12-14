from django.conf import settings


def demo_environment(request):
    """The shared demo password reminder is only for loopback debug requests."""
    return {"show_demo_credentials_notice": bool(settings.DEBUG and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1"))}
