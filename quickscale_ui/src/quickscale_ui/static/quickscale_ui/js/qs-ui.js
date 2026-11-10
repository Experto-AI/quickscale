/*
 * QuickScale UI kit Alpine components.
 *
 * Loaded by the project's static kit script, before Alpine.start(). The
 * component names and attributes follow the design-system rules: Alpine
 * components are `qs<Name>`, and state is expressed through the attributes
 * Radix sets (`data-state`, `data-highlighted`, `aria-expanded`) rather than
 * kit-specific state classes.
 */

const MENU_ITEM = '[role="menuitem"]:not([data-disabled="true"])';

export function qsDropdown() {
  return {
    open: false,

    init() {
      this.$watch('open', () => this.syncState());
      this.syncState();
    },

    items() {
      return Array.from(this.$refs.menu.querySelectorAll(MENU_ITEM));
    },

    syncState() {
      const state = this.open ? 'open' : 'closed';
      this.$refs.trigger.setAttribute('aria-expanded', String(this.open));
      this.$refs.trigger.setAttribute('data-state', state);
      this.$refs.menu.setAttribute('data-state', state);
      this.$refs.menu.hidden = !this.open;
      if (!this.open) {
        this.clearHighlight();
      }
    },

    toggle() {
      if (this.open) {
        this.close();
      } else {
        this.openAndFocusFirst();
      }
    },

    close() {
      this.open = false;
      this.syncState();
    },

    activate() {
      this.close();
      this.$refs.trigger.focus();
    },

    closeAndFocusTrigger() {
      const wasOpen = this.open;
      this.close();
      if (wasOpen) {
        this.$refs.trigger.focus();
      }
    },

    closeForTab() {
      // Let the browser compute the next tab stop from the trigger: closing
      // the menu first would hide the currently focused item.
      this.close();
      this.$refs.trigger.focus();
    },

    openAndFocusFirst() {
      this.open = true;
      this.syncState();
      this.$nextTick(() => this.focusItem(0));
    },

    openAndFocusLast() {
      this.open = true;
      this.syncState();
      this.$nextTick(() => this.focusItem(-1));
    },

    focusItem(index) {
      const items = this.items();
      if (items.length === 0) {
        return;
      }
      const resolved = index < 0 ? items.length + index : index;
      items[resolved].focus();
    },

    focusFirst() {
      this.focusItem(0);
    },

    focusLast() {
      this.focusItem(-1);
    },

    focusNext() {
      this.moveFocus(1);
    },

    focusPrevious() {
      this.moveFocus(-1);
    },

    moveFocus(delta) {
      const items = this.items();
      if (items.length === 0) {
        return;
      }
      const current = items.indexOf(document.activeElement);
      const start = current === -1 ? (delta > 0 ? -1 : 0) : current;
      const next = (start + delta + items.length) % items.length;
      items[next].focus();
    },

    highlight(event) {
      const item = event.target.closest('[role="menuitem"]');
      if (!item || !this.$refs.menu.contains(item)) {
        this.clearHighlight();
        return;
      }
      if (item.dataset.disabled === 'true') {
        this.clearHighlight();
        return;
      }
      this.clearHighlight();
      item.setAttribute('data-highlighted', 'true');
    },

    clearHighlight() {
      this.$refs.menu
        .querySelectorAll('[data-highlighted]')
        .forEach((item) => item.removeAttribute('data-highlighted'));
    },
  };
}

export function registerQuickScaleUI(Alpine) {
  Alpine.data('qsDropdown', qsDropdown);
}

if (typeof window !== 'undefined') {
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.registerUI = registerQuickScaleUI;
  if (window.Alpine) {
    registerQuickScaleUI(window.Alpine);
  }
}
