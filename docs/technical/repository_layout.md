# Repository Layout (Authoritative)

> **Related docs**: [Implementation Contract](implementation_contract.md) | [Generated Project Structure](generated_project_structure.md)

This companion owns the maintainer-side repository layout, package-placement reference, and naming/import matrix. [decisions.md](./decisions.md) remains the tie-breaker for policy disputes.

<a id="post-mvp-structure"></a>
## Current Maintainer Repository Layout

This section is a maintainer-side reference for how the QuickScale repository is organized today. It is not a promise that every path here appears in generated client projects.

```
quickscale/
├── README.md
├── START_HERE.md
├── CHANGELOG.md
├── GLOSSARY.md
├── docs/
├── scripts/
├── quickscale/
├── quickscale_cli/
├── quickscale_core/
├── quickscale_ui/
└── quickscale_modules/
    ├── README.md
    ├── analytics/
    ├── auth/
    ├── backups/
    ├── blog/
    ├── crm/
    ├── forms/
    ├── listings/
    ├── notifications/
    ├── social/
    └── storage/
```

Notes:
- Starter-theme assets live under `quickscale_core/generator/templates/themes/`.
- `quickscale_ui/` is the UI kit: component classes, `qs_ui` template tags, partials and Alpine
  widgets, published as the `quickscale-ui` distribution in lockstep with the other QuickScale
  packages. The component classes are emitted into generated projects as the managed
  `frontend/src/quickscaleUi.css`; the tags, partials and widget script ship in
  `quickscale_ui`.
- `quickscale_modules/` is the first-party module workspace used by maintainers.
- Package-local READMEs describe local responsibilities, but root docs remain authoritative.

<a id="package-structure"></a>
## Package Structure

Individual `quickscale_modules/*` packages are never installed or resolved outside the monorepo;
they run wired together by `quickscale plan`/`quickscale apply`.

- ✅ The root `pyproject.toml` is the single dependency-resolution source: every module is a
  `path = "...", develop = true` dependency resolved into one `poetry.lock`
- ✅ `quickscale_modules/` is a PEP 420 namespace (no `__init__.py` at the namespace root;
  CI fails the build if one exists); `quickscale_core` is a regular package
- ✅ `src/` layout, tests in a parallel `tests/` directory; no nested package names
- ❌ Per-module `poetry.lock` files, sibling-module version-range dependencies, or any other
  standalone-install machinery for a module package
- ❌ Treating a package `README.md` as authoritative over root docs or decisions.md

## Optional Extraction / Personal Monorepo Pattern

Advanced users may keep a personal QuickScale-flavored monorepo for extracted reusable code. This is a workflow pattern, not generated output.

```
my-quickscale/
├── quickscale_core/
├── quickscale_cli/
├── quickscale_modules/
│   ├── auth/
│   ├── custom_reports/
│   └── listings/
├── docs/
└── scripts/
```

Use this pattern only when you are intentionally maintaining shared code across multiple projects. Generated client projects remain standard Django repositories.

<a id="6-naming-import-matrix-summary"></a>
<a id="naming-import-matrix-summary"></a>
## 6. Naming & Import Matrix (Summary)

Target names for the migration release ([naming-conventions.md](../planning/naming-conventions.md)).
The current tree keeps the `quickscale_` module forms until each rename slice lands; the
conformance check accepts both spellings until then.

| Concern | Import Path | Django App Label |
|---|---|---|
| Core | `quickscale_core` | `quickscale_core` |
| CLI | `quickscale_cli` | n/a |
| UI kit | `quickscale_ui` | `qs_ui` |
| Orgs Module | `qs_orgs` | `qs_orgs` |
| Auth Module | `qs_auth` | `qs_auth` |
| Listings Module | `qs_listings` | `qs_listings` |
| Notifications Module | `qs_notifications` | `qs_notifications` |
| Social Module | `qs_social` | `qs_social` |
| Storage Module | `qs_storage` | `qs_storage` |
| React Starter | generated frontend assets | user-owned project code |
| HTML Starter (removed) | generated Django templates (historical) | user-owned project code (existing projects) |

Rules:
- Dotted import paths map to underscore-qualified Django app labels where needed.
- Generated projects use standard Django import patterns.
- Do not introduce alternate naming systems when the existing package and app-label pattern is sufficient.
- The narrow shared rendered-link seam is imported as
  `quickscale_modules_orgs.sanitization` by
  `quickscale_modules_blog.views` and `quickscale_modules_listings.views`.
  Its public symbols are `sanitize_href` and `sanitize_rendered_html`; the
  consumer views do not define or re-export sanitizer aliases.
