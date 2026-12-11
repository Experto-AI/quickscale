import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { build } from 'esbuild'

/**
 * Bundle the kit React parity fixture for Node.
 *
 * The theme's kit components resolve `react` and `@radix-ui/*` from the
 * generated project's dependency tree, which this scratch spike does not have.
 * `nodePaths` points esbuild at the spike's own matching React dependencies so
 * the SSR bundle is self-contained.
 */
const root = path.dirname(fileURLToPath(import.meta.url))

await build({
  entryPoints: [path.join(root, 'src', 'kit-parity.tsx')],
  bundle: true,
  platform: 'node',
  format: 'cjs',
  outfile: path.join(root, 'dist', 'kit-parity.cjs'),
  nodePaths: [path.join(root, 'node_modules')],
  logLevel: 'error',
})
