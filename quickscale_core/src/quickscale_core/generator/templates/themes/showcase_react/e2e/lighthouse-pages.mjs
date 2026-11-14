/**
 * Print the public pages the generated Lighthouse lane audits.
 *
 * The list is the theme's step-5 JS-off list in `public-pages.ts`, filtered by
 * the shell's installed-and-enabled module list, so the lane never requests a
 * module page the project does not route. Node reads the TypeScript module
 * through its built-in type stripping; the generated project requires Node 24.
 */
import { PUBLIC_PAGES, parseModuleFlags } from './public-pages.ts'

const BASE_URL = (
  process.env.QS_LIGHTHOUSE_BASE_URL ?? 'http://127.0.0.1:8000'
).replace(/\/+$/, '')

const response = await fetch(`${BASE_URL}/`, { redirect: 'error' })
if (!response.ok) {
  throw new Error(
    `${BASE_URL}/ answered HTTP ${response.status}; ` +
      'the Lighthouse lane needs the running Django stack',
  )
}

const html = await response.text()
const metaTag = html.match(/<meta\b[^>]*\bname="qs-modules"[^>]*>/i)
const content = metaTag?.[0].match(/\bcontent="([^"]*)"/i)?.[1]
if (content === undefined) {
  throw new Error('The shell document is missing the qs-modules meta tag')
}

const moduleFlags = parseModuleFlags(content)
const paths = PUBLIC_PAGES.filter(
  (page) => page.module === undefined || moduleFlags[page.module] === true,
).map((page) => page.path)
if (paths.length === 0) {
  throw new Error('The shell enables no public page for the Lighthouse lane')
}

for (const path of paths) {
  console.log(path)
}
