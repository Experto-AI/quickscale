"""Backup-catalog archive reader for the restore identity preflight.

A PostgreSQL custom archive carries the backup catalog rows its dump captured.
A restore replaces the target database with those rows, and the post-restore
metadata writer then selects one row by primary key.  This reader proves which
rows the archive carries before any destructive step, so a divergent or
rekeyed catalog overlap is refused instead of overwriting an unrelated row.

The reader is fail-closed: a missing client, an unreadable, malformed or
truncated archive, an ambiguous table entry, a missing required column, a wrong
field count, a missing COPY terminator or an unrepresentable COPY escape
returns ``None`` (unknown) rather than a partial row set.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from quickscale_core.dr_engine._primitives import _PG_RESTORE_BINARY

#: PostgreSQL stores archive identifiers in the dump's database encoding, which
#: the supported PostgreSQL 18 path writes as UTF-8.  Decode explicitly so the
#: reader never depends on the recovery host's locale.
_ARCHIVE_OUTPUT_ENCODING = "utf-8"
_ARCHIVE_TOC_LINE = re.compile(r"^\d+;\s+\d+\s+\d+\s+(?P<rest>.*)$")
_ARCHIVE_TABLE_DATA_KIND = re.compile(
    r"^(?P<kind>TABLE\s+DATA)(?P<separator>\s|$)(?P<rest>.*)$"
)
_ARCHIVE_COPY_HEADER_SUFFIX = " FROM stdin;"
_COPY_SIMPLE_ESCAPES: dict[str, int] = {
    "b": 0x08,
    "f": 0x0C,
    "n": 0x0A,
    "r": 0x0D,
    "t": 0x09,
    "v": 0x0B,
    "\\": 0x5C,
}
_COPY_OCTAL_DIGITS = frozenset("01234567")
_COPY_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _archive_table_data_toc_match(line: str, schema: str, table: str) -> bool | None:
    """Classify one TOC line for one table's ``TABLE DATA`` entry.

    ``True`` is the exact single-space-separated ``TABLE DATA schema table
    owner`` row.  ``False`` is any other table's entry.  ``None`` means the
    line could name ``schema.table`` but its boundary cannot be read exactly
    (a tab, a repeated space, a quoted identifier, extra or missing fields),
    so the caller cannot prove which rows the archive carries.  The separate
    schema-object parser deliberately ignores ``TABLE DATA`` lines.
    """
    line_match = _ARCHIVE_TOC_LINE.match(line)
    if line_match is None:
        return False
    kind_match = _ARCHIVE_TABLE_DATA_KIND.match(line_match.group("rest"))
    if kind_match is None:
        return False
    payload = kind_match.group("rest")
    fragments = re.split(r"\s+", payload.strip())
    if len(fragments) < 2:
        return False
    entry_schema = fragments[0].strip('"')
    entry_table = fragments[1].strip('"')
    if (entry_schema, entry_table) != (schema, table):
        return False
    if (
        kind_match.group("kind") == "TABLE DATA"
        and kind_match.group("separator") == " "
        and len(fragments) == 3
        and "\t" not in payload
        and '"' not in payload
        and payload == f"{schema} {table} {fragments[2]}"
    ):
        return True
    return None


def _unescape_copy_field(text: str) -> str | None:
    """Return one COPY text field with its escape sequences resolved.

    The reader accepts exactly the escapes PostgreSQL's COPY text format can
    emit or consume: the single-character escapes, three-digit octal and
    two-digit hexadecimal byte escapes.  Byte escapes are collected as bytes
    and the complete field is decoded as UTF-8, matching PostgreSQL's byte
    semantics for a multibyte filename.  An unknown escape, a trailing
    backslash, a byte value above ``0xFF`` or an invalid UTF-8 sequence
    returns ``None`` so a malformed row is refused rather than misread.  A
    whole-field ``\\N`` is the NULL marker and is handled by the caller.
    """
    decoded = bytearray()
    index = 0
    while index < len(text):
        character = text[index]
        if character != "\\":
            try:
                decoded.extend(character.encode("utf-8"))
            except UnicodeEncodeError:
                return None
            index += 1
            continue
        index += 1
        if index >= len(text):
            return None
        escape = text[index]
        simple = _COPY_SIMPLE_ESCAPES.get(escape)
        if simple is not None:
            decoded.append(simple)
            index += 1
            continue
        if escape == "x":
            digits = ""
            index += 1
            while (
                index < len(text)
                and len(digits) < 2
                and text[index] in _COPY_HEX_DIGITS
            ):
                digits += text[index]
                index += 1
            if not digits:
                return None
            decoded.append(int(digits, 16))
            continue
        if escape in _COPY_OCTAL_DIGITS:
            digits = escape
            index += 1
            while (
                index < len(text)
                and len(digits) < 3
                and text[index] in _COPY_OCTAL_DIGITS
            ):
                digits += text[index]
                index += 1
            value = int(digits, 8)
            if value > 0xFF:
                return None
            decoded.append(value)
            continue
        return None
    try:
        return decoded.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _archive_copy_header(
    lines: Sequence[str],
    *,
    schema: str,
    table: str,
    columns: Sequence[str],
) -> tuple[int, list[str], list[int]] | None:
    """Return the single COPY header's line index, columns and projections."""
    header_prefix = f"COPY {schema}.{table} ("
    header_indexes = [
        index
        for index, line in enumerate(lines)
        if line.startswith(header_prefix) and line.endswith(_ARCHIVE_COPY_HEADER_SUFFIX)
    ]
    if len(header_indexes) != 1:
        return None
    header_index = header_indexes[0]
    header = lines[header_index]
    column_text = header[len(header_prefix) : -len(_ARCHIVE_COPY_HEADER_SUFFIX)]
    if not column_text.endswith(")"):
        return None
    header_columns = [item.strip() for item in column_text[:-1].split(",")]
    if not header_columns or not all(header_columns):
        return None
    if len(set(header_columns)) != len(header_columns):
        return None
    positions: list[int] = []
    for column in columns:
        if column not in header_columns:
            return None
        positions.append(header_columns.index(column))
    return header_index, header_columns, positions


def _decode_archive_copy_row(
    line: str,
    *,
    expected_fields: int,
) -> list[str | None] | None:
    """Decode one tab-separated COPY row under the COPY text contract."""
    fields = line.split("\t")
    if len(fields) != expected_fields:
        return None
    decoded_fields: list[str | None] = []
    for raw_value in fields:
        if raw_value == "\\N":
            decoded_fields.append(None)
            continue
        value = _unescape_copy_field(raw_value)
        if value is None:
            return None
        decoded_fields.append(value)
    return decoded_fields


def _parse_archive_copy_rows(
    output: str,
    *,
    schema: str,
    table: str,
    columns: Sequence[str],
) -> tuple[dict[str, str | None], ...] | None:
    """Parse one table's COPY block from ``pg_restore --data-only`` output.

    The output must hold exactly one ``COPY schema.table (...) FROM stdin;``
    block terminated by ``\\.``.  Every field is validated under the COPY text
    contract before the required columns are projected by name, so a bad
    escape in a column this reader does not return still refuses the row.  A
    missing or duplicated required column, a wrong field count or a missing
    terminator returns ``None``.
    """
    lines = [line.rstrip("\r") for line in output.split("\n")]
    header = _archive_copy_header(
        lines,
        schema=schema,
        table=table,
        columns=columns,
    )
    if header is None:
        return None
    header_index, header_columns, positions = header

    rows: list[dict[str, str | None]] = []
    for line in lines[header_index + 1 :]:
        if line == "\\.":
            return tuple(rows)
        if line.startswith("COPY "):
            return None
        decoded_fields = _decode_archive_copy_row(
            line,
            expected_fields=len(header_columns),
        )
        if decoded_fields is None:
            return None
        rows.append(
            {
                column: decoded_fields[position]
                for column, position in zip(columns, positions, strict=True)
            }
        )
    return None


def _archive_table_rows(
    local_path: Path,
    schema: str,
    table: str,
    columns: Sequence[str],
) -> tuple[dict[str, str | None], ...] | None:
    """Return one table's rows carried by a custom archive, or ``None``.

    A restore replaces the database with the archive, including the backup
    catalog rows the dump carried.  The post-restore metadata writer then
    selects the trusted artifact's row by primary key, so an archive row with
    the same key but a different capture would make it overwrite an unrelated
    row after the data restore had committed.  This reader proves which rows
    the archive carries before any destructive step:

    * ``pg_restore --list`` must carry exactly one exact ``TABLE DATA
      schema.table owner`` entry.  The schema-object parser deliberately
      skips those entries, so this reader matches the line itself.  An archive
      with no entry restores no row for the table and returns ``()``.
    * ``pg_restore --data-only --schema=... --table=... --file=-`` emits the
      table's data without a database connection.  Its output must hold
      exactly one ``COPY`` block with a ``\\.`` terminator, one tab-separated
      field per header column, and only COPY text escapes.

    A missing client, an unreadable archive or output that cannot be decoded,
    an ambiguous or malformed boundary, a missing required column, a wrong
    field count, a missing terminator or an unrepresentable escape returns
    ``None``: the caller cannot prove the archive's rows and must fail closed
    rather than guess.
    """
    try:
        listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [_PG_RESTORE_BINARY, "--list", str(local_path)],
            capture_output=True,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if listing.returncode != 0:
        return None
    try:
        listing_output = listing.stdout.decode(_ARCHIVE_OUTPUT_ENCODING)
    except UnicodeDecodeError:
        return None

    table_data_entries = 0
    for line in listing_output.split("\n"):
        matched = _archive_table_data_toc_match(line.rstrip("\r"), schema, table)
        if matched is None:
            return None
        if matched:
            table_data_entries += 1
    if table_data_entries == 0:
        return ()
    if table_data_entries > 1:
        return None

    try:
        restored = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            [
                _PG_RESTORE_BINARY,
                "--data-only",
                f"--schema={schema}",
                f"--table={table}",
                "--file=-",
                str(local_path),
            ],
            capture_output=True,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if restored.returncode != 0:
        return None
    try:
        restored_output = restored.stdout.decode(_ARCHIVE_OUTPUT_ENCODING)
    except UnicodeDecodeError:
        return None
    return _parse_archive_copy_rows(
        restored_output,
        schema=schema,
        table=table,
        columns=columns,
    )
