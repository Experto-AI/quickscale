# Vendored Lucide icons

The SVGs in this directory are copied unchanged from
[`lucide-static`](https://www.npmjs.com/package/lucide-static) 0.563.0, the
version family the starter theme's `lucide-react` dependency pins. They are
ISC-licensed; the upstream license notice is kept in each file.

The set matches the icons the starter theme imports from `lucide-react`, so a
template icon and an island icon render the same glyph. `{% qs_icon "check" %}`
inlines one file as an `svg` element on `currentColor`; the tag rejects a name
outside this directory. Adding a theme icon means copying its `lucide-static`
file here and using the kebab-case file name in the template.
