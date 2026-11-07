# Design System {#design-system}

> **Related docs**: [decisions.md](decisions.md) | [frontend.md](frontend.md) |
> [module_architecture.md](module_architecture.md) |
> [shared-design-system.md](../planning/shared-design-system.md) (proposal and rationale)

**Purpose:** the binding rules for how QuickScale renders components in Django templates and in
React islands. The proposal that led here, the options weighed, and the open work live in the
planning doc; this file holds only rules someone can violate.

**Scope and transition:** these rules bind every Django template and every island that a change
adds or edits, from the release that ships `quickscale_ui` (planning step 5); until then they bind
new templates only where the kit already provides the component. The rules about behavior
libraries, island runtime, and module stylesheets bind from 2026-11-07. Which pages are templates and where React runs is decided in
§[Frontend Rendering Decisions](decisions.md#frontend-rendering-decisions-sa241). Existing
templates, module stylesheets, and SPA pages that break these rules are known gaps: audits report
them as findings, and the migration release removes them.

## The QuickScale UI kit {#ui-kit}

**Decision (2026-11-07):** QuickScale writes and owns its UI kit, `quickscale_ui`: a package in
this monorepo (distribution name `quickscale-ui`; Django app label and template tag library
`quickscale_ui` until the migration release, `qs_ui` from it, per
[naming-conventions.md](../planning/naming-conventions.md)). Modules that render templates depend on it.

- ✅ The kit is three layers on the design tokens in `design/tokens.css`: component classes
  (`.qs-btn`, `.qs-btn-primary`, `.qs-card`, …) in one stylesheet inside `@layer components`; `ui/`
  template partials exposed as custom template tags; and widget behavior written in Alpine.js
  and native HTML (`<dialog>`, `popover`, `<details>`).
- ✅ Component classes reproduce shadcn/ui's look: their class strings come from shadcn's
  component source, and Basecoat's MIT-licensed CSS MAY be copied as a starting point.
- ✅ The CSS build is Tailwind 4. Kit partials use only kit component classes, never Tailwind
  utilities, so the build never scans the installed kit package.
- ✅ Every name the kit or a module puts in the browser carries the `qs` prefix: classes
  `qs-<component>[-<variant>]` and `qs-<module>-<thing>`, custom elements `qs-<name>`, data
  attributes `data-qs-<name>`, events `qs:<module>:<event>`, Alpine components `qs<Name>`, one
  global `window.QuickScale`. shadcn token names (`--primary`, `--radius`, …) stay unprefixed.
- ❌ daisyUI, Flowbite, Preline, Franken UI, Basecoat's JavaScript, or any other component
  library as a runtime dependency of templates.
- ❌ A second behavior library beside htmx and Alpine.js (jQuery, Basecoat JS, Flowbite JS,
  hand-rolled widget scripts).

## Templates {#templates}

- ✅ A module or theme template renders a component (button, card, badge, alert, form field,
  dialog, dropdown, tabs, pagination, header, footer, flash message) only through the kit's
  `ui/` template tags.
- ✅ Tailwind utilities MAY be used in templates for layout and spacing.
- ✅ A module stylesheet carries content styling only (for example prose inside a blog post).
- ❌ A component class name (`.qs-btn`, `.qs-card`, …) or a third-party kit class written directly in a
  module template.
- ❌ A module stylesheet that styles buttons, cards, forms, alerts, navigation, or page chrome.

## Islands {#islands}

- ✅ A widget beyond what Alpine.js covers ships as an island: a custom element, rendering in
  light DOM, with React inside.
- ✅ Island components are shadcn/ui components edited to use the kit's component classes in
  place of their `cva` class strings, so templates and islands share one set of classes.
- ✅ Indexable text is rendered by the template, never only by an island.
- ❌ Shadow DOM for islands.
- ❌ Preact, Lit, or another island runtime beside React.
- ❌ An island component that keeps shadcn's own `cva` class strings for a component the kit
  defines.

## Pages and SEO {#pages-and-seo}

- ✅ A public view passes a `seo` context object (title, description, canonical, image,
  JSON-LD), built by one core helper; the head partial reads only that object.
- ✅ A model with public pages MAY offer `get_seo()`; the view and the sitemap both call it, so
  page and sitemap data come from one place.
- ✅ Logged-in views get a default `seo` object carrying `noindex`.
- ❌ A public page rendered without `seo`: it fails in debug and in tests.
- ❌ Meta tags, `hreflang`, or JSON-LD emitted anywhere but the head partial.
