"""The shared, staff-guarded Markdownx endpoints (Module Conventions rule 41).

The Markdown editors of every installed module post to the two Markdownx
paths, and the vendor's ``markdownx.urls`` mount carries no authorization.
This URLconf is the one mounted copy: the same two paths, each refusing
anonymous and non-staff callers, so every installed module's editor keeps
working and no anonymous preview or upload surface is exposed.  Storage owns
the mount because it is the media layer both consumers depend on; the mount
and its ``MARKDOWNX_*`` settings are declared here only.

The upload endpoint is served by the module's decoded-image form instead of
the vendor's plain ``ImageForm``: the vendor form keeps the client's filename
extension and content type, and its GIF and SVG shortcut stores those bytes
without Pillow, so without the wrapper an HTML or SVG document could land in
public media on the site's origin.  The wrapper decodes every upload through
storage's shared image validation and stores the decoded format's own
identity -- the fixed extension and content-type mappings -- never the
client's claims.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.urls import path

from markdownx.forms import ImageForm
from markdownx.settings import MARKDOWNX_UPLOAD_MAX_SIZE
from markdownx.views import ImageUploadView, MarkdownifyView

from quickscale_modules_storage._helpers import (
    _image_content_type_for_format,
    _image_extension_for_format,
    build_user_upload_path,
    validate_file_upload,
)
from quickscale_modules_storage.services import build_public_media_url

#: The formats a shared editor upload may carry: the content types the module
#: adapter writes for ``MARKDOWNX_UPLOAD_CONTENT_TYPES`` minus SVG, so an
#: upload is stored only once Pillow decoded it as one of them.  SVG is an
#: active document on the site's origin and is never an accepted upload.
_ALLOWED_UPLOAD_FORMATS = frozenset({"JPEG", "PNG", "GIF"})


class _UploadedImage(NamedTuple):
    """The path and prepared image the vendor form returns before commit."""

    path: str
    image: Any


class _DecodedImageForm(ImageForm):
    """The vendor image form, storing only the decoded upload's own identity.

    ``clean`` runs the vendor content-type and size checks, then decodes the
    upload through the module's shared validation so a document that is not
    one of the allowed image formats is refused instead of stored.  The
    stored name's extension and the stored content type are re-derived from
    the decoded format, so a mislabelled filename or ``Content-Type`` cannot
    choose either.

    ``_save`` allocates the stored key through storage's owner-aware builder:
    every editor upload carries the staff uploader's ``user/<id>/`` segment,
    so an editor upload is never an unowned object.
    """

    def __init__(self, *args: Any, user: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._media_owner = user
        self._validated_format: str | None = None

    def clean(self):
        """Refuse undecodable uploads and re-derive the stored identity."""
        upload = super().clean()
        try:
            validated = validate_file_upload(
                upload,
                max_size_bytes=MARKDOWNX_UPLOAD_MAX_SIZE,
                allowed_image_formats=set(_ALLOWED_UPLOAD_FORMATS),
            )
        except ValueError as error:
            raise ValidationError(str(error)) from error

        self._validated_format = validated.format
        extension = _image_extension_for_format(validated.format)
        upload.name = f"{Path(upload.name).stem}{extension}"
        upload.content_type = _image_content_type_for_format(validated.format)
        return upload

    def _save(self, image: Any, file_name: str, commit: bool) -> Any:
        """Store the decoded upload under its owner-scoped key."""
        full_path = build_user_upload_path(
            "markdownx",
            asset_kind="uploads",
            filename=file_name,
            image_format=self._validated_format,
            user=self._media_owner,
        )

        if commit:
            saved_name = default_storage.save(full_path, image)
            return build_public_media_url(saved_name)

        return _UploadedImage(path=full_path, image=image)


class _DecodedImageUploadView(ImageUploadView):
    """The vendor upload view serving the module's decoded-image form."""

    form_class = _DecodedImageForm

    def get_form_kwargs(self) -> dict[str, Any]:
        """Pass the authenticated staff uploader as the media owner."""
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs


urlpatterns = [
    path(
        "upload/",
        staff_member_required(_DecodedImageUploadView.as_view()),
        name="markdownx_upload",
    ),
    path(
        "markdownify/",
        staff_member_required(MarkdownifyView.as_view()),
        name="markdownx_markdownify",
    ),
]
