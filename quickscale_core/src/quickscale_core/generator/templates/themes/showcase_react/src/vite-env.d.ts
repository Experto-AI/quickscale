/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_POSTHOG_KEY?: string
  readonly VITE_POSTHOG_HOST?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
// `@alpinejs/csp` ships no declaration file. The shell exposes its default
// export on `window.Alpine`, and the kit's JavaScript registers the kit
// components against it.
declare module '@alpinejs/csp' {
  interface AlpineCsp {
    data(name: string, callback: (...args: unknown[]) => unknown): AlpineCsp
    start(): void
  }

  const Alpine: AlpineCsp
  export default Alpine
}
