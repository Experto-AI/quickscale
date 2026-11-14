"""Behavior extension for the QuickScale notifications module.

A project changes notifications' behavior by subclassing
:class:`NotificationsExtension` and naming the subclass in
``QS_NOTIFICATIONS_EXTENSION``.  The module resolves one cached instance through
``quickscale_core.runtime.get_extension`` and asks it for the delivery backend on
every dispatch, so the default class keeps Django's email backend and a project
subclass can swap the provider with no module edit.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quickscale_modules_notifications._delivery import DeliveryMailer


class NotificationsExtension:
    """Default behavior contract for the notifications module.

    ``get_backend()`` is the provider-swap point: it returns a callable that
    takes one :class:`django.core.mail.EmailMultiAlternatives` and returns the
    provider message id (or ``None``).  A project subclasses this class and
    names the subclass in ``QS_NOTIFICATIONS_EXTENSION``; the module always
    calls its extension through ``get_extension("notifications")``.
    """

    def get_backend(self) -> DeliveryMailer:
        """Return the callable that delivers one message to the provider."""
        from quickscale_modules_notifications._delivery import _send_email_message

        return _send_email_message
