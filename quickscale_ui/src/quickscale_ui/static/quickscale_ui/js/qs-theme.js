/*
 * QuickScale UI kit dark-mode preference.
 *
 * The inline bootstrap emitted by `qs_head` applies the stored preference (or
 * the OS setting) before first paint; this module owns the same storage key
 * for the Alpine toggle and exposes the helpers a project may reuse. Keep the
 * key in step with `quickscale_ui/theme.py`.
 */

export const THEME_STORAGE_KEY = 'qs-theme';

export function storedTheme() {
  try {
    const value = window.localStorage.getItem(THEME_STORAGE_KEY);
    return value === 'light' || value === 'dark' ? value : null;
  } catch (error) {
    return null;
  }
}

export function systemTheme() {
  const prefersDark = typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-color-scheme: dark)').matches;
  return prefersDark ? 'dark' : 'light';
}

export function preferredTheme() {
  return storedTheme() || systemTheme();
}

export function applyTheme(theme) {
  const resolved = theme === 'dark' ? 'dark' : 'light';
  const root = document.documentElement;
  root.classList.toggle('dark', resolved === 'dark');
  root.style.colorScheme = resolved;
  return resolved;
}

export function storeTheme(theme) {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch (error) {
    // Storage can be unavailable (private mode); the page still switches.
  }
  return applyTheme(theme);
}

export function qsThemeToggle() {
  return {
    init() {
      this.sync();
    },

    current() {
      return document.documentElement.classList.contains('dark')
        ? 'dark'
        : 'light';
    },

    sync() {
      const theme = this.current();
      this.$el.setAttribute('aria-pressed', String(theme === 'dark'));
      this.$el.setAttribute('data-state', theme);
      if (this.$refs.sun) {
        this.$refs.sun.toggleAttribute('hidden', theme !== 'dark');
      }
      if (this.$refs.moon) {
        this.$refs.moon.toggleAttribute('hidden', theme === 'dark');
      }
    },

    toggle() {
      storeTheme(this.current() === 'dark' ? 'light' : 'dark');
      this.sync();
    },
  };
}
