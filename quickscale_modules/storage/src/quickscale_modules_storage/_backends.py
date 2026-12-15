"""S3-compatible storage backends owned by the storage module."""

from __future__ import annotations

import os
import pathlib
import posixpath
from typing import Any
from uuid import uuid4

from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from storages.backends.s3 import S3Storage
from storages.utils import ReadBytesWrapper, clean_name, is_seekable

#: Length of the per-save random token in the common case.
_UNIQUE_TOKEN_LENGTH = 12
#: Fewer available stem characters than this cannot carry a meaningful token.
_MIN_RANDOM_STEM_LENGTH = 6
#: Largest content one guarded single PutObject may carry.
_GUARDED_EXACT_MAX_BYTES = 5 * 1024**3


def _immutable_version_id(value: object) -> str | None:
    """Return a provable immutable version id, or ``None`` when unprovable."""
    if not isinstance(value, str) or not value or value == "null":
        return None
    return value


def _guarded_content_length(content: Any) -> int:
    """Return the known byte length for guarded content, else refuse."""
    if isinstance(content, (bytes, bytearray, memoryview)):
        return len(content)
    if not is_seekable(content):
        raise ValueError("guarded exact writes require bounded known-length content")
    try:
        position = content.tell()
        content.seek(0, os.SEEK_END)
        end = content.tell()
        content.seek(position, os.SEEK_SET)
    except AttributeError, OSError, ValueError:
        raise ValueError(
            "guarded exact writes require bounded known-length content"
        ) from None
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
    """

    def get_available_name(self, name: str, max_length: int | None = None) -> str:
        """Return a key whose stem carries a per-save random token."""
        candidate = self._unique_candidate(clean_name(name), max_length)
        return super().get_available_name(candidate, max_length=max_length)

    def write_guarded_exact(self, name: str, content: Any) -> tuple[str, str | None]:
        """Write bounded known-length content at exactly *name* with one put.

        The conditional ``IfNoneMatch: *`` put refuses an occupied key with
        :class:`FileExistsError` before any alternate key exists. The returned
        version id is a provable immutable provider version, or ``None`` when
        the response carries no provable version (including the literal
        ``null`` an unversioned or suspended bucket reuses).
        """
        if _guarded_content_length(content) > _GUARDED_EXACT_MAX_BYTES:
            raise ValueError("guarded exact write exceeds the single-put limit")
        cleaned_name = clean_name(name)
        normalized = self._normalize_name(cleaned_name)
        params = self._get_write_parameters(normalized, content)
        params["IfNoneMatch"] = "*"
        if isinstance(content, (bytes, bytearray, memoryview)):
            body = bytes(content)
        else:
            if is_seekable(content):
                content.seek(0, os.SEEK_SET)
            wrapped = ReadBytesWrapper(content)
            if (
                self.gzip
                and params["ContentType"] in self.gzip_content_types
                and "ContentEncoding" not in params
            ):
                wrapped = self._compress_content(wrapped)
                params["ContentEncoding"] = "gzip"
            body = wrapped.read()
            if not isinstance(body, (bytes, bytearray, memoryview)):
                raise TypeError("guarded exact write content must read as bytes")
            body = bytes(body)
        if len(body) > _GUARDED_EXACT_MAX_BYTES:
            raise ValueError("guarded exact write exceeds the single-put limit")
        try:
            response = self.bucket.meta.client.put_object(
                Bucket=self.bucket_name,
                Key=normalized,
                Body=body,
                **params,
            )
        except ClientError as exc:
            response_data = getattr(exc, "response", None) or {}
            status = response_data.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = response_data.get("Error", {}).get("Code")
            if status == 412 or code in {"PreconditionFailed", "412"}:
                raise FileExistsError(name) from exc
            raise
        return cleaned_name, _immutable_version_id(response.get("VersionId"))

    def delete_guarded_incarnation(self, name: str, *, version_id: str | None) -> bool:
        """Delete exactly one provable version, never the current key.

        Without a provable immutable version id no provider delete runs and
        ``False`` is returned. A missing version is already absent and returns
        ``True``; provider failures propagate for the caller to retain and log.
        """
        provable = _immutable_version_id(version_id)
        if provable is None:
            return False
        normalized = self._normalize_name(clean_name(name))
        try:
            self.bucket.meta.client.delete_object(
                Bucket=self.bucket_name,
                Key=normalized,
                VersionId=provable,
            )
        except ClientError as exc:
            response = getattr(exc, "response", None) or {}
            status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            code = response.get("Error", {}).get("Code")
            if status == 404 or code in {"NoSuchVersion", "NoSuchKey", "404"}:
                return True
            raise
        return True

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
