"""S3-compatible storage backends owned by the storage module."""

from __future__ import annotations

import os
import pathlib
import posixpath
import threading
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from storages.backends.s3 import S3Storage, is_seekable
from storages.utils import ReadBytesWrapper, clean_name

#: Length of the per-save random token in the common case.
_UNIQUE_TOKEN_LENGTH = 12
#: Fewer available stem characters than this cannot carry a meaningful token.
_MIN_RANDOM_STEM_LENGTH = 6

#: Per-thread record of conditional-put incarnations: (id(storage), key) ->
#: (etag, last_modified). ``delete`` uses it to bind a cleanup delete to the
#: exact object this thread wrote; without a record it falls back to the
#: parent's unconditional delete.
_INCARNATIONS = threading.local()


def _content_length(content: Any) -> int | None:
    """Return the remaining byte length of seekable content, else None."""
    if not is_seekable(content):
        return None
    try:
        position = content.tell()
        content.seek(0, os.SEEK_END)
        end = content.tell()
        content.seek(position, os.SEEK_SET)
    except OSError, ValueError:
        return None
    return max(0, end - position)


class UniqueKeyS3Storage(S3Storage):
    """S3-compatible storage that allocates a fresh object key for every save.

    ``file_overwrite = False`` only makes ``Storage.save`` check whether a key
    exists before writing.  Two uploads that race that check both see the same
    free key, and the later write replaces the earlier object.  This backend
    appends a random token to every allocated name before the check, so two
    concurrent saves of the same filename necessarily choose different keys.

    Only the filename stem is tokenised: every directory segment the caller
    allocated is preserved, including the leading ``org/<uuid>/`` or
    ``user/<id>/`` owner segment, so a later purge can still scope an
    organization's objects by prefix.

    The caller's ``max_length`` contract is preserved.  A normal extension is
    kept when it fits; a pathological suffix is truncated, and the original
    stem is shortened as needed, so the token always survives at Django's
    default media length.  A field whose limit leaves fewer than
    :data:`_MIN_RANDOM_STEM_LENGTH` characters after its directory cannot
    host a per-save token; it keeps Django's stock allocation so previously
    valid uploads still succeed.

    Writes are conditional: every put carries ``IfNoneMatch: *``, so a write
    cannot replace an object that already occupies the key — the put is
    rejected instead, which ``_save`` surfaces as :class:`FileExistsError`.
    That makes this backend's ``_save`` unable to overwrite an occupied key
    even if the caller's allocation lock was lost between its freshness
    check and the write, which callers such as the blog media upload rely on
    (see their ``guarantees_no_overwrite`` check).
    """

    guarantees_no_overwrite = True

    #: Largest object written with a single conditional put (S3's single-put
    #: ceiling). Larger writes keep the parent managed-transfer path.
    conditional_put_max_bytes = 5 * 1024**1024 * 1024 - 1024 * 1024

    def get_available_name(self, name: str, max_length: int | None = None) -> str:
        """Return a key whose stem carries a per-save random token."""
        candidate = self._unique_candidate(clean_name(name), max_length)
        return super().get_available_name(candidate, max_length=max_length)

    def _save(self, name: str, content: Any) -> str:
        """Write only if the key is still unoccupied at put time.

        Mirrors the parent save (cleaning, write parameters, gzip handling)
        but puts directly instead of through the managed transfer, which
        rejects the ``IfNoneMatch`` precondition as an extra arg. A rejected
        conditional put (412) becomes :class:`FileExistsError`, matching
        the filesystem backend's exclusive-create failure, so callers can
        treat both shipped backends alike.
        """
        content_length = _content_length(content)
        if (
            content_length is not None
            and content_length > self.conditional_put_max_bytes
        ):
            # Beyond the single-put ceiling the precondition cannot be sent
            # with a multipart upload; keep the parent transfer behavior
            # for general large writes (callers needing the no-overwrite
            # guarantee refuse oversized content themselves).
            return super()._save(name, content)  # type: ignore[return-value]
        cleaned_name = clean_name(name)
        normalized = self._normalize_name(cleaned_name)
        params = self._get_write_parameters(normalized, content)
        params["IfNoneMatch"] = "*"
        if is_seekable(content):
            content.seek(0, os.SEEK_SET)
        content = ReadBytesWrapper(content)
        if (
            self.gzip
            and params["ContentType"] in self.gzip_content_types
            and "ContentEncoding" not in params
        ):
            content = self._compress_content(content)
            params["ContentEncoding"] = "gzip"
        obj = self.bucket.Object(normalized)
        original_close = content.close
        content.close = lambda: None
        try:
            response = obj.put(Body=content, **params)
        except ClientError as exc:
            response = exc.response or {}
            status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = response.get("Error", {}).get("Code")
            if status == 412 or code in {"PreconditionFailed", "412"}:
                raise FileExistsError(name) from exc
            raise
        finally:
            content.close = original_close
        self._record_incarnation(normalized, response)
        return cleaned_name

    def _record_incarnation(self, normalized_name: str, put_response: Any) -> None:
        """Remember this thread's put incarnation for a conditional delete."""
        etag = (
            (put_response or {}).get("ETag") if isinstance(put_response, dict) else None
        )
        last_modified = None
        try:
            head = self.bucket.meta.client.head_object(
                Bucket=self.bucket_name, Key=normalized_name
            )
            last_modified = head.get("LastModified")
            etag = etag or head.get("ETag")
        except Exception:  # noqa: BLE001 - etag-only conditioning still applies
            last_modified = None
        entries = getattr(_INCARNATIONS, "entries", None)
        if entries is None:
            entries = {}
            _INCARNATIONS.entries = entries  # type: ignore[attr-defined]
        entries[(id(self), normalized_name)] = (etag, last_modified)

    def delete(self, name: str) -> None:
        """Delete the object this thread conditionally wrote, if still ours.

        With a recorded incarnation the delete carries its etag (and last
        modified time) as preconditions: a retry after a lost reply meets
        either our own object (deleted, then precondition-failed because it
        is already gone) or a competitor's replacement (precondition-failed,
        retained) — never an unconditional second delete. A precondition
        failure is therefore a silent no-op. Without a record (writes from
        other threads/callers) the parent's unconditional delete applies.
        """
        normalized = self._normalize_name(clean_name(name))
        entries = getattr(_INCARNATIONS, "entries", {})
        incarnation = entries.get((id(self), normalized))
        if incarnation is None:
            super().delete(name)
            return
        etag, last_modified = incarnation
        params: dict[str, Any] = {"Bucket": self.bucket_name, "Key": normalized}
        if etag:
            params["IfMatch"] = etag
        if last_modified is not None:
            params["IfMatchLastModifiedTime"] = last_modified
        try:
            self.bucket.meta.client.delete_object(**params)
        except ClientError as exc:
            response = exc.response or {}
            status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = response.get("Error", {}).get("Code")
            if status == 412 or code in {"PreconditionFailed", "412"}:
                entries.pop((id(self), normalized), None)
                return
            raise
        entries.pop((id(self), normalized), None)

    @staticmethod
    def _unique_candidate(name: str, max_length: int | None) -> str:
        """Build the tokenised name, or keep *name* below the token floor."""
        directory, filename = posixpath.split(name)
        extension = pathlib.PurePosixPath(filename).suffix
        stem = filename.removesuffix(extension)

        if max_length is None:
            token = uuid4().hex[:_UNIQUE_TOKEN_LENGTH]
            return posixpath.join(directory, f"{stem}_{token}{extension}")

        prefix_length = len(directory) + (1 if directory else 0)
        available = max_length - prefix_length
        if available < _MIN_RANDOM_STEM_LENGTH:
            # No room for a meaningful random token: preserve Django's
            # stock contract for this field rather than rejecting its input.
            return name

        # Keep a normal extension when it fits.  A pathological suffix (for
        # example a filename built from many dot-separated segments) is
        # truncated so it cannot consume the token budget and force the racy
        # stock allocation.
        token_length = min(_UNIQUE_TOKEN_LENGTH, available - len(extension))
        if token_length < _MIN_RANDOM_STEM_LENGTH:
            extension_budget = available - _MIN_RANDOM_STEM_LENGTH
            extension = extension[-extension_budget:] if extension_budget > 0 else ""
            token_length = min(_UNIQUE_TOKEN_LENGTH, available - len(extension))

        token = uuid4().hex[:token_length]
        stem_budget = available - token_length - len(extension)
        if stem_budget >= 2:
            return posixpath.join(
                directory,
                f"{stem[: stem_budget - 1]}_{token}{extension}",
            )
        return posixpath.join(directory, f"{token}{extension}")
