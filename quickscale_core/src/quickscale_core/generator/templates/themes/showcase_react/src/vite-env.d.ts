/// <reference types="vite/client" />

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
