"""Operator read scope behind ``quickscale_storage_media_inventory``.

The scope lives beside the command that invokes it and owns the
provider-present ``transaction.atomic()`` so the command module opens no
transaction of its own (Module Conventions rule 17). A project without a
provider has no cross-tenant row-level security to step around and reads
directly; a provider that cannot supply its scope fails the command instead
of letting hidden rows look like orphans.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from django.core.management.base import CommandError

from quickscale_core.runtime import collect_capabilities

_COMMAND_NAME = "quickscale_storage_media_inventory"
_SCOPE_REASON = "media inventory: read database row references"

#: Rule 4 capability an installed row-level-security provider declares.
_OPERATOR_READ_SCOPE_CAPABILITY = "operator_read_scope_providers"


@contextmanager
def _operator_read_scope() -> Iterator[None]:
    """Read tenant media rows under a supplied audited cross-tenant scope.

    A project without a provider has no cross-tenant RLS to step around and
    reads its rows directly.  A provider that is installed but cannot supply
    its scope fails the command instead of letting hidden rows look like
    orphans, and exactly one provider must declare the capability so two
    scopes can never be composed silently.
    """
    providers = collect_capabilities(_OPERATOR_READ_SCOPE_CAPABILITY)
    if not providers:
        yield
        return
    if len(providers) != 1:
        raise CommandError(
            "Exactly one installed app must supply the audited cross-tenant "
            f"read scope; {len(providers)} declared it."
        )
    provider = providers[0]
    hook = getattr(provider, "command_operator_read_scope", None)
    if not callable(hook):
        raise CommandError(
            "An installed cross-tenant read-scope provider exposes no usable "
            "'command_operator_read_scope' hook."
        )

    from django.db import transaction

    with transaction.atomic():
        with hook(command=_COMMAND_NAME, reason=_SCOPE_REASON):
            yield
