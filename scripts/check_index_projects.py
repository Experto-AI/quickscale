#!/usr/bin/env python3
"""
Fail when a released distribution has no project on TestPyPI or PyPI yet.

``publish.yml`` uploads with Trusted Publishing, which cannot create a project
unless a *pending* publisher was registered for it.  A distribution released
for the first time therefore fails at the upload, after the tag is pushed.

A pending publisher is visible only in the owner's account, so a missing
project fails here until the operator names it in ``PENDING_PUBLISHERS``, for
example ``PENDING_PUBLISHERS="pypi:quickscale-ui"``.  An index accepts one
pending publisher per repository, workflow and environment, so when several
projects are missing on one index, naming them is not enough: all but one need
a first manual upload and their own publisher.

Not covered, because no public endpoint shows it: whether an existing project
trusts this repository's workflow.

Exit codes:
    0 - every distribution exists, or its one pending publisher is confirmed
    1 - a project is missing
    2 - an index or the workspace roster could not be read
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import check_release_published as _published

#: GitHub environment in ``publish.yml`` -> (JSON API, account publishing page).
INDEXES = {
    "testpypi": (
        "https://test.pypi.org/pypi",
        "https://test.pypi.org/manage/account/publishing/",
    ),
    "pypi": (_published.DEFAULT_INDEX, "https://pypi.org/manage/account/publishing/"),
}


def check_index(name: str, distributions: list[str], confirmed: set[str]) -> bool:
    """Report one index's missing projects; return whether the tag may proceed."""
    api_url, publishing_page = INDEXES[name]
    missing = [
        distribution
        for distribution in distributions
        if not _published.fetch_index_payload(distribution, api_url).get("releases")
    ]
    if not missing:
        print(f"  {name}: all {len(distributions)} projects exist")
        return True
    if len(missing) == 1 and f"{name}:{missing[0]}" in confirmed:
        print(f"  {name}: {missing[0]} is new; pending publisher confirmed by the operator")
        return True
    print(f"  {name}: no project yet for {', '.join(missing)}", file=sys.stderr)
    if len(missing) > 1:
        print(
            f"    Only one pending publisher fits this workflow and environment. Upload all but "
            f"one manually once and add a publisher (workflow publish.yml, environment {name}) "
            f"in each new project's settings.",
            file=sys.stderr,
        )
    else:
        print(
            f"    Register a pending publisher (workflow publish.yml, environment {name}) at "
            f'{publishing_page}, then pass PENDING_PUBLISHERS="{name}:{missing[0]}".',
            file=sys.stderr,
        )
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    confirmed = set(os.environ.get("PENDING_PUBLISHERS", "").split())
    try:
        distributions = list(_published.release_distributions(args.repo_root.resolve()))
        results = [check_index(name, distributions, confirmed) for name in INDEXES]
    except _published.CheckError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
