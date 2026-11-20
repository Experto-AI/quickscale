import fs from 'node:fs'
import type { IncomingMessage } from 'node:http'
import { isIP, type Socket } from 'node:net'
import path from 'path'
import { defineConfig, loadEnv, type Plugin } from 'vite'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'

import { QS_ISLAND_ENTRIES } from './src/quickscaleIslands'
import { QS_DEV_PROXY_ROUTES } from './src/quickscaleRoutes'

function quickscaleManualChunks(id: string): string | undefined {
  const normalizedId = id.replace(/\\/g, '/')

  if (!normalizedId.includes('/node_modules/')) {
    return undefined
  }

  if (
    normalizedId.includes('/@radix-ui/') ||
    normalizedId.includes('/lucide-react/') ||
    normalizedId.includes('/class-variance-authority/') ||
    normalizedId.includes('/clsx/') ||
    normalizedId.includes('/tailwind-merge/')
  ) {
    return 'ui'
  }

  if (normalizedId.includes('/react-dom/') || normalizedId.includes('/react/')) {
    return 'react-vendor'
  }

  return 'vendor'
}

// Module island sources live under ../modules/<name>/, outside this Vite
// root. A bare package import from such a file cannot resolve through this
// project's node_modules by directory walk, so ask Vite to resolve the bare
// import as if the frontend's own entry imported it. Returning a raw
// require.resolve path instead would bypass Vite's dependency optimizer and
// serve React's CommonJS files to the browser. Relative imports and virtual
// ids keep their normal resolution.
function quickscaleIslandDependencies(): Plugin {
  return {
    name: 'quickscale-island-dependencies',
    enforce: 'pre',
    async resolveId(source, importer) {
      if (
        !importer ||
        source.startsWith('.') ||
        source.startsWith('/') ||
        source.includes(':')
      ) {
        return null
      }

      if (!path.relative(__dirname, importer).startsWith('..')) {
        return null
      }

      return this.resolve(source, path.join(__dirname, 'src/main.tsx'), {
        skipSelf: true,
      })
    },
  }
}

// One build entry per declared module island. The generated registry carries
// the tag and its managed shim, so a manifest that adds an island needs no
// hand edit here.
function quickscaleModuleIslandInputs(): Record<string, string> {
  return Object.fromEntries(
    QS_ISLAND_ENTRIES.map((island) => [
      `island-${island.tag}`,
      path.resolve(__dirname, island.shim),
    ]),
  )
}

// Project islands are ordinary files under src/islands/; one entry per file.
// A shared helper is prefixed with an underscore and is not an entry. The
// managed shim directory sits below this one and is not matched.
function quickscaleProjectIslandInputs(): Record<string, string> {
  const islandDirectory = path.resolve(__dirname, 'src/islands')
  if (!fs.existsSync(islandDirectory)) {
    return {}
  }

  return Object.fromEntries(
    fs
      .readdirSync(islandDirectory, { withFileTypes: true })
      .filter(
        (entry) =>
          entry.isFile() &&
          !entry.name.startsWith('_') &&
          /\.(?:ts|tsx)$/.test(entry.name),
      )
      .map((entry) => [
        `island-${entry.name.replace(/\.[^.]+$/, '')}`,
        path.resolve(islandDirectory, entry.name),
      ]),
  )
}

const QS_BACKEND_DEV_ORIGIN = 'http://localhost:8000'

// The Django-owned prefixes every generated project serves regardless of its
// module set. Module mounts are not listed here: the managed
// `src/quickscaleRoutes.ts` names each installed module's manifest-declared
// mount, so a module that joins or leaves the project needs no edit in this
// file (SA487).
const QS_CORE_DEV_PROXY_ROUTES = ['/_quickscale', '/admin', '/healthcheck'] as const
const QS_STATIC_DEV_PROXY_PATTERN = '^/static(?:$|/(?!frontend(?:/|$)))'

function quickscaleDevProxy(): Record<
  string,
  { target: string; changeOrigin: boolean }
> {
  const proxy: Record<string, { target: string; changeOrigin: boolean }> = {}
  for (const route of [
    ...QS_CORE_DEV_PROXY_ROUTES,
    QS_STATIC_DEV_PROXY_PATTERN,
    ...QS_DEV_PROXY_ROUTES,
  ]) {
    proxy[route] = { target: QS_BACKEND_DEV_ORIGIN, changeOrigin: true }
  }
  return proxy
}

function quickscaleCanonicalHostname(hostname: string): boolean {
  const unbracketedHostname =
    hostname.startsWith('[') && hostname.endsWith(']') ? hostname.slice(1, -1) : hostname
  if (isIP(unbracketedHostname)) {
    return true
  }

  return hostname.split('.').every((label) => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label))
}

function quickscaleFrontendHostPort(configuredPort: string | undefined): number {
  configuredPort = configuredPort?.trim() || '5173'
  const hostPort = Number(configuredPort)
  if (
    !/^[1-9]\d{0,4}$/.test(configuredPort) ||
    !Number.isInteger(hostPort) ||
    hostPort < 1 ||
    hostPort > 65535
  ) {
    throw new Error('QS_FRONTEND_HOST_PORT must be between 1 and 65535')
  }
  return hostPort
}

function quickscaleFrontendOrigin(
  configuredOrigin: string | undefined,
  frontendHostPort: number,
): URL {
  const originText = configuredOrigin?.trim() || `http://localhost:${frontendHostPort}`

  let origin: URL
  try {
    origin = new URL(originText)
  } catch {
    throw new Error('QS_FRONTEND_ORIGIN must be an HTTP(S) origin')
  }

  if (
    !['http:', 'https:'].includes(origin.protocol) ||
    origin.username ||
    origin.password ||
    origin.pathname !== '/' ||
    origin.search ||
    origin.hash ||
    origin.port === '0' ||
    !quickscaleCanonicalHostname(origin.hostname) ||
    ![origin.origin, `${origin.origin}/`].includes(originText)
  ) {
    throw new Error('QS_FRONTEND_ORIGIN must be an HTTP(S) origin')
  }

  return origin
}

function quickscaleExactHostAllowed(requestHost: string | undefined, frontendOrigin: URL): boolean {
  return requestHost === frontendOrigin.host
}

function quickscaleExactHostPlugin(frontendOrigin: URL): Plugin {
  return {
    name: 'quickscale-exact-host',
    apply: 'serve',
    configureServer(server) {
      const rejectHost = (request: IncomingMessage): boolean => {
        const requestHosts = request.headersDistinct.host
        return (
          requestHosts?.length !== 1 || !quickscaleExactHostAllowed(requestHosts[0], frontendOrigin)
        )
      }

      server.middlewares.use((request, response, next) => {
        if (!rejectHost(request)) {
          next()
          return
        }

        response.writeHead(403, { 'Content-Type': 'text/plain' })
        response.end(`Blocked request. Expected Host: ${frontendOrigin.host}`)
      })

      server.httpServer?.prependListener('upgrade', (request: IncomingMessage, socket: Socket) => {
        if (!rejectHost(request)) {
          return
        }

        socket.write('HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n')
        socket.destroy()
      })
    },
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const environment = {
    ...loadEnv(mode, path.resolve(__dirname, '..'), ''),
    ...process.env,
  }
  const frontendHostPort = quickscaleFrontendHostPort(environment.QS_FRONTEND_HOST_PORT)
  const frontendOrigin = quickscaleFrontendOrigin(
    environment.QS_FRONTEND_ORIGIN,
    frontendHostPort,
  )
  const frontendAllowedHosts = [frontendOrigin.hostname]

  return {
    plugins: [
      quickscaleIslandDependencies(),
      quickscaleExactHostPlugin(frontendOrigin),
      tailwindcss(),
      react(),
    ],
    base: '/static/frontend/',
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    server: {
      port: 5173,
      strictPort: true,
      allowedHosts: frontendAllowedHosts,
      fs: {
        // A module island entry is imported from ../modules/<name>/; the dev
        // server must serve that file outside its frontend root.
        allow: [__dirname, path.resolve(__dirname, '..')],
      },
      proxy: quickscaleDevProxy(),
    },
    build: {
      outDir: '../static/frontend',
      emptyOutDir: true,
      manifest: true,
      rollupOptions: {
        // Django templates load every entry by its stable name: the compiled
        // stylesheet, the Alpine kit runtime and the dormant analytics module.
        input: {
          index: path.resolve(__dirname, 'src/index.css'),
          alpine: path.resolve(__dirname, 'src/alpine.ts'),
          analytics: path.resolve(__dirname, 'src/analytics.ts'),
          ...quickscaleModuleIslandInputs(),
          ...quickscaleProjectIslandInputs(),
        },
        output: {
          manualChunks: quickscaleManualChunks,
          // Use consistent filenames for Django template compatibility
          entryFileNames: 'assets/[name].js',
          chunkFileNames: 'assets/[name].js',
          assetFileNames: 'assets/[name].[ext]',
        },
      },
    },
  }
})
