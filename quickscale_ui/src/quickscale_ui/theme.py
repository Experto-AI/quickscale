"""The kit's light/dark preference and its CSP-verifiable bootstrap.

One preference lives under :data:`THEME_STORAGE_KEY`: an explicit ``"light"``
or ``"dark"``, while an absent value follows the OS setting.  The inline
:data:`THEME_BOOTSTRAP_SCRIPT` applies it before first paint and is emitted by
``{% qs_head %}``; :func:`theme_bootstrap_csp_sources` returns the CSP source
expression a project adds to ``script-src`` so exactly that script is allowed.
The Alpine toggle in ``qs-theme.js`` reads and writes the same key.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from typing import Final

from django.utils.safestring import SafeString, mark_safe

#: The ``localStorage`` key holding an explicit ``"light"`` or ``"dark"``.
#: The value must stay in step with ``THEME_STORAGE_KEY`` in ``qs-theme.js``
#: and with the inline bootstrap script.
THEME_STORAGE_KEY: Final[str] = "qs-theme"

#: The kit's fixed inline theme bootstrap.  A generated project's policy adds
#: this hash to ``script-src``; the generated shell emits the same fixed text on
#: pages without an SEO head, so one hash covers both.  The text is fixed: the
#: hash is only stable while this string does not change.
THEME_BOOTSTRAP_SCRIPT: Final[str] = """\
(() => {
  const key = "qs-theme";
  let preference = null;
  try {
    preference = window.localStorage.getItem(key);
  } catch (error) {
    preference = null;
  }
  if (preference !== "light" && preference !== "dark") {
    const prefersDark = typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-color-scheme: dark)").matches;
    preference = prefersDark ? "dark" : "light";
  }
  const root = document.documentElement;
  root.classList.toggle("dark", preference === "dark");
  root.style.colorScheme = preference;
})();\
"""


@lru_cache(maxsize=1)
def theme_bootstrap_hash() -> str:
    """Return the SHA-256 CSP hash of the inline theme bootstrap."""
    digest = hashlib.sha256(THEME_BOOTSTRAP_SCRIPT.encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def theme_bootstrap_csp_sources() -> tuple[str, ...]:
    """Return the bootstrap's CSP source expression for a ``script-src`` list."""
    return (f"'{theme_bootstrap_hash()}'",)


def theme_bootstrap_script() -> SafeString:
    """Return the inline bootstrap script for the head partial."""
    return mark_safe(THEME_BOOTSTRAP_SCRIPT)  # noqa: S308 - static repository text
