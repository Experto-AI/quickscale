# {{ project_name }} - React Frontend

This is the React frontend for {{ project_name }}, built with QuickScale.

## Shipped Surface

This directory comes from QuickScale's current `showcase_react` starter theme.
`showcase_react` is the sole QuickScale starter theme; the former `showcase_html`
(server-rendered HTML + CSS) secondary option was removed in SA94.

Fresh `showcase_react` generations also include dormant PostHog starter support in
`src/lib/analytics.ts` and Django-owned public social pages at `/social` and
`/social/embeds` that render the social module's curated payload server-side on the `qs_ui`
kit. The theme's React social page files remain dormant shipped state until the migration
release.

## Tech Stack

- **React 19** - UI library
- **TypeScript** - Type safety
- **Vite** - Build tool and dev server
- **Tailwind CSS 4** - Utility-first CSS built through the `@tailwindcss/vite` plugin
- **shadcn/ui** - Component library
- **React Router** - Client-side routing
- **TanStack Query** - Server state management
- **Zustand** - Client state management
- **React Hook Form + Zod** - Form handling and validation
- **Vitest + RTL** - Testing

## Getting Started

### Prerequisites

- Node.js 24.22.1+
- pnpm (required)

### Installation

```bash
# Install dependencies
pnpm install

# Materialize the JavaScript entry loaded by Django
pnpm build

# Start development server
pnpm dev
```

Vite serves the live token stylesheet at http://localhost:5173 while Django loads the compiled
JavaScript entry produced by `pnpm build`. Open the application through Django at
http://localhost:8000 so the required runtime configuration is present.

### Development

The development server proxies API requests to the Django backend at http://localhost:8000.

The dormant analytics helper only initializes when `VITE_POSTHOG_KEY` contains a real
PostHog project key. Leave it unset for the default no-op starter behavior.

```bash
# Run tests
pnpm test

# Run tests with coverage
pnpm test:coverage

# Browser E2E against the Django stack at http://127.0.0.1:8000
pnpm test:e2e

# Lint code (ESLint)
pnpm lint

# Lint and auto-fix
pnpm lint:fix

# TypeScript type check
pnpm type-check

# Run all lint checks (type-check + ESLint)
pnpm lint:all

# Format with Prettier
pnpm format

# Check formatting (CI-friendly)
pnpm format:check

# Build for production
pnpm build
```

`pnpm test:e2e` needs the Django stack running (`quickscale up`): the React app
validates `window.__QUICKSCALE__`, which the Django-rendered document injects
and Vite alone does not. The Playwright config loads the project root `.env`, so
the browser checks resolve the same `QS_FRONTEND_ORIGIN` and
`QS_FRONTEND_HOST_PORT` as Django and Vite; an exported value still wins.

### Production Build

```bash
pnpm build
```

This outputs the built files to `../static/frontend/` for Django to serve.

## Project Structure

```
frontend/
├── design/              # Project-owned Tailwind 4 entry, tokens, fonts, brand
│   └── tokens.css
├── public/              # Static assets
├── src/
│   ├── components/
│   │   ├── kit/         # Kit React components (qs- component classes)
│   │   ├── layout/      # Layout components (Header, Sidebar, etc.)
│   │   ├── social/      # Django-owned public social shell
│   │   └── ui/          # shadcn/ui components
│   ├── hooks/           # Custom React hooks
│   ├── islands/         # Project islands + the island mount helper
│   │   └── quickscale/  # Managed Vite shims for module islands
│   ├── lib/             # Shared utilities + dormant analytics helper
│   ├── pages/           # SPA pages + Django-owned public social pages
│   ├── stores/          # Zustand stores
│   ├── test/            # Test utilities and setup
│   ├── App.tsx          # Main app component
│   ├── index.css        # Imports the design layer and the generated stylesheets
│   ├── main.tsx         # Entry point
│   ├── quickscaleIslands.ts   # Managed island tag → Vite shim registry
│   ├── quickscaleSources.css  # Managed Tailwind @source list
│   └── quickscaleUi.css       # Managed QuickScale UI kit component classes
├── index.html           # HTML template
├── package.json
├── tsconfig.json
└── vite.config.ts
```

`src/quickscaleSources.css` is generated from the embedded module set: it tells Tailwind 4 to
scan `templates/`, every `modules/<name>/` folder, and `src/islands/`. `src/quickscaleUi.css`
carries the managed QuickScale UI kit component classes, stamped with the QuickScale version
that rendered it. `quickscale apply` and `quickscale update` regenerate both; do not edit them
by hand.

The generated Django project also includes `templates/social/link_tree.html` and
`templates/social/embeds.html`, which keep those public routes under Django ownership and render
the social module's curated links and embeds server-side through the `qs_ui` kit. The social
module's page views pass the payload; no template mounts the dormant React social pages.

## Islands

An island is a custom element backed by React. A module declares each one in its `module.yml`
`islands:` list (`tag` plus the module-relative `entry`), and the page renders the element with
the kit's `{% qs_island tag=... props=... %}` tag. The generator writes
`src/quickscaleIslands.ts` from those declarations and one Vite shim per island under
`src/islands/quickscale/`; `vite.config.ts` builds one entry per shim, and `quickscale apply`
and `quickscale update` regenerate both. A page loads its island through django-vite:

```django
{% load django_vite qs_ui %}
{% qs_island tag="qs-blog-reading-progress" %}
{% block extra_js %}
{{ block.super }}
{% vite_react_refresh %}
{% vite_asset "src/islands/quickscale/qs-blog-reading-progress.ts" %}
{% endblock %}
```

Only that page requests the island bundle. `{% vite_react_refresh %}` emits the React
plugin's development preamble and nothing in production; without it the Vite dev server's
transformed island module throws before it mounts. Islands render in light DOM, so page CSS
and tokens apply. A project adds its own islands as `.ts`/`.tsx` files directly under
`src/islands/`; shared helpers there use an underscore prefix (`_defineIsland.tsx`) and are not
build entries.
The mount helper wires a failure to the kit's visible island error state. Island components use
the kit React components under `src/components/kit/`, which write the same `qs-` classes as the
Django partials instead of shadcn utility strings.

The embedded blog module's `post_detail.html` is the documented example
(`qs-blog-reading-progress`).

## Adding shadcn/ui Components

```bash
npx shadcn@latest add <component-name>
```

See https://ui.shadcn.com/docs/components for available components.
