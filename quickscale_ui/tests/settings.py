"""Django settings for the QuickScale UI kit tests.

The kit has no database models; the scratch spike project supplies the
template and static configuration the comparison page needs.  The browser
suite adds its own test page from this directory.
"""

from __future__ import annotations

from pathlib import Path

import spike.settings as spike_settings
from spike.settings import *  # noqa: F403

TEST_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
spike_settings.TEMPLATES[0]["DIRS"].insert(0, TEST_TEMPLATE_DIR)
