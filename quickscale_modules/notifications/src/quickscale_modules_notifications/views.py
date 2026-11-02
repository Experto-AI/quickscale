"""HTTP views for the QuickScale notifications module."""

from __future__ import annotations

from typing import Any

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from quickscale_modules_notifications.services import ingest_webhook_event


class NotificationWebhookView(APIView):
    """Signed webhook ingestion endpoint for provider delivery events.

    Resend's Svix signature headers are the authentication (Module Conventions
    rule 26), so the view declares no authentication, permission, or throttle
    classes and passes the raw body and signature headers to one
    ``services.py`` function.  A verified event the module does not track is
    acknowledged as ``ignored`` instead of retried.
    """

    authentication_classes = []
    permission_classes = []
    throttle_classes = []
    http_method_names = ["post"]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        del args, kwargs
        result = ingest_webhook_event(
            body=request.body,
            svix_id=request.headers.get("svix-id", ""),
            svix_timestamp=request.headers.get("svix-timestamp", ""),
            svix_signature=request.headers.get("svix-signature", ""),
        )
        response_body = (
            {"status": "ignored"}
            if result.ignored
            else {"status": "accepted", "duplicate": result.duplicate}
        )
        return Response(response_body)
