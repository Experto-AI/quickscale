# quickscale-ui

The QuickScale UI kit: the templates-first component layer of QuickScale-generated Django
projects. It provides `qs-*` component classes built on the project's design tokens, the
`qs_ui` template tags and form renderer, and Alpine widgets written for the CSP build.

Generated projects install this package and pin it in lockstep with the other QuickScale
packages — you normally do not install it on its own.

## Use

```django
{% load qs_ui %}
{% qs_button %}Save{% endqs_button %}
```

Components: button, badge, card, alert, input, select, textarea, checkbox, radio, dialog,
dropdown, tabs, pagination, header, footer, flash messages, table, empty state, loading
indicator, toast, avatar and breadcrumb.

## Documentation

- [Repository](https://github.com/Experto-AI/quickscale)
- [UI kit reference](https://github.com/Experto-AI/quickscale/blob/main/docs/technical/design_system.md#the-quickscale-ui-kit-ui-kit)
- [Documentation](https://github.com/Experto-AI/quickscale/tree/main/docs)
- [Changelog](https://github.com/Experto-AI/quickscale/blob/main/CHANGELOG.md)
