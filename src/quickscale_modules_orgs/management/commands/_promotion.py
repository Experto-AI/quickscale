"""Slug promotion behind ``quickscale_orgs_promote_to_saas``.

The promotion pass lives beside the command that invokes it and owns the
run's ``transaction.atomic()`` so the command module opens no transaction
of its own (Module Conventions rule 17). Every personal organization's
slug change is applied in that one transaction: a failure on any later
organization rolls back the slug writes already made for earlier ones.
Report lines are returned to the command, which prints them after this
operation's atomic block exits — a database commit for standalone
execution, so a rolled-back standalone run never reports changes. A
caller that wraps the command in its own transaction owns the outer
commit boundary; under such a caller the lines print before that outer
transaction commits or rolls back.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import count
from typing import cast

from django.db import models, transaction
from django.utils.text import slugify

from quickscale_modules_orgs._constants import RESERVED_ORG_SLUGS
from quickscale_modules_orgs.models import (
    OrgRole,
    Organization,
    OrganizationMembership,
)


def _owner_slug_inputs(organization: Organization) -> tuple[str, str]:
    """Return the owner username and pk used as slug bases, or two empties."""
    owner_membership = (
        OrganizationMembership.objects.select_related("user")
        .filter(organization=organization, role=OrgRole.OWNER)
        .order_by("joined_at", "user__pk")
        .first()
    )
    if owner_membership is None:
        return "", ""
    owner_username = str(getattr(owner_membership.user, "username", "") or "")
    return owner_username, str(owner_membership.user.pk)


def _unique_slug_bases(
    raw_bases: list[str],
    max_length: int,
    organization: Organization,
) -> list[str]:
    """Normalize, truncate, and deduplicate slug bases, with a last-resort base."""
    unique_bases: list[str] = []
    for base in raw_bases:
        normalized_base = str(base or "")[:max_length].strip("-")
        if normalized_base and normalized_base not in unique_bases:
            unique_bases.append(normalized_base)
    return unique_bases or [f"org-{organization.pk}"]


def _personal_slug_bases(organization: Organization) -> list[str]:
    slug_field = cast(models.SlugField, Organization._meta.get_field("slug"))
    max_length = slug_field.max_length or 150
    owner_username, owner_pk = _owner_slug_inputs(organization)

    raw_bases = [
        slugify(str(organization.slug or "")),
        slugify(owner_username),
        slugify(organization.name),
        f"user-{owner_pk}" if owner_pk else "",
        f"org-{organization.pk}",
    ]
    return _unique_slug_bases(raw_bases, max_length, organization)


def _iter_slug_candidates(organization: Organization) -> Iterator[str]:
    slug_field = cast(models.SlugField, Organization._meta.get_field("slug"))
    max_length = slug_field.max_length or 150
    bases = _personal_slug_bases(organization)

    for base in bases:
        if base not in RESERVED_ORG_SLUGS:
            yield base
        for suffix in count(2):
            suffix_token = f"-{suffix}"
            candidate_base = base[: max_length - len(suffix_token)].strip("-")
            if not candidate_base:
                break
            candidate = f"{candidate_base}{suffix_token}"
            if candidate not in RESERVED_ORG_SLUGS:
                yield candidate


def _slug_is_valid(current_slug: str) -> bool:
    """Return whether *current_slug* already satisfies the slug contract."""
    return bool(
        current_slug
        and slugify(current_slug) == current_slug
        and current_slug not in RESERVED_ORG_SLUGS
    )


def _update_organization_slug(
    organization: Organization,
    used_slugs: set[str],
    *,
    dry_run: bool,
) -> tuple[bool, str | None]:
    """Normalize one organization's slug.

    Returns whether the slug changed and, when it did, the report line
    for the caller to print after the surrounding transaction commits.
    """
    current_slug = str(organization.slug or "").strip()
    if _slug_is_valid(current_slug):
        return False, None

    used_slugs.discard(current_slug)
    new_slug = next(
        candidate
        for candidate in _iter_slug_candidates(organization)
        if candidate not in used_slugs
    )
    if new_slug == current_slug:
        used_slugs.add(current_slug)
        return False, None

    if dry_run:
        line = (
            f"organization={organization.pk} personal_slug="
            f"{current_slug or '<blank>'} -> {new_slug} (dry run)"
        )
    else:
        organization.slug = new_slug
        organization.save(update_fields=["slug"])
        line = (
            f"organization={organization.pk} personal_slug="
            f"{current_slug or '<blank>'} -> {new_slug}"
        )
    used_slugs.add(new_slug)
    return True, line


def promote_personal_organization_slugs(
    *,
    dry_run: bool,
) -> tuple[list[str], int]:
    """Normalize every personal organization's slug as one operation.

    Rule 17: this support operation owns its ``transaction.atomic()``, so
    the command module opens no transaction of its own. The used-slug
    snapshot and every slug write run inside that transaction; a failure
    after an earlier successful write rolls the whole set back and the
    exception propagates with no report lines returned. A dry run reads
    the same snapshot and computes the same candidates but writes
    nothing.

    Args:
        dry_run: Report the slug changes without saving them.

    Returns:
        The per-organization report lines in pk order and how many
        personal organizations changed (or would change, in a dry run).
    """
    lines: list[str] = []
    updated_count = 0

    with transaction.atomic():
        used_slugs = {
            str(slug)
            for slug in Organization.objects.exclude(slug="").values_list(
                "slug", flat=True
            )
        }
        for organization in Organization.objects.filter(is_personal=True).order_by(
            "pk"
        ):
            changed, line = _update_organization_slug(
                organization,
                used_slugs,
                dry_run=dry_run,
            )
            if changed:
                updated_count += 1
                if line is not None:
                    lines.append(line)

    return lines, updated_count
