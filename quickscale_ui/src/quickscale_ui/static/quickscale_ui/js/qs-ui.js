/*
 * QuickScale UI kit Alpine components.
 *
 * Loaded by the project's static kit script, before Alpine.start(). The
 * component names and attributes follow the design-system rules: Alpine
 * components are `qs<Name>`, and state is expressed through the attributes
 * Radix sets (`data-state`, `data-highlighted`, `aria-expanded`) rather than
 * kit-specific state classes.
 */

import { qsThemeToggle } from './qs-theme.js';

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

export function qsDialog() {
  return {
    init() {
      this.$refs.dialog.addEventListener('cancel', (event) => {
        // Keep the state attributes in step with Escape instead of letting the
        // native close race the observer.
        event.preventDefault();
        this.close();
      });
      this.syncState();
    },

    show() {
      if (this.$refs.dialog.open) {
        return;
      }
      this.$refs.dialog.showModal();
      this.syncState();
    },

    close() {
      if (this.$refs.dialog.open) {
        this.$refs.dialog.close();
      }
      this.syncState();
    },

    onNativeClose() {
      this.syncState();
    },

    syncState() {
      const open = this.$refs.dialog.open;
      const state = open ? 'open' : 'closed';
      this.$refs.trigger.setAttribute('aria-expanded', String(open));
      this.$refs.trigger.setAttribute('data-state', state);
      this.$refs.dialog.setAttribute('data-state', state);
    },
  };
}

export function qsTabs() {
  return {
    init() {
      const list = this.tablist();
      if (!list) {
        return;
      }
      list.addEventListener('click', (event) => {
        const tab = event.target.closest('[role="tab"]');
        if (tab) {
          this.activate(tab);
        }
      });
      list.addEventListener('keydown', (event) => this.onKeydown(event));
      const tabs = this.tabs();
      const selected = tabs.find(
        (tab) => tab.getAttribute('aria-selected') === 'true',
      );
      const initial = selected || tabs[0];
      if (initial) {
        this.activate(initial);
      }
    },

    tablist() {
      return this.$el.querySelector('[role="tablist"]');
    },

    tabs() {
      const list = this.tablist();
      return list ? Array.from(list.querySelectorAll('[role="tab"]')) : [];
    },

    activate(tab) {
      for (const item of this.tabs()) {
        const active = item === tab;
        item.setAttribute('aria-selected', String(active));
        item.setAttribute('data-state', active ? 'active' : 'inactive');
        item.tabIndex = active ? 0 : -1;
        const panel = document.getElementById(
          item.getAttribute('aria-controls'),
        );
        if (panel) {
          panel.setAttribute('data-state', active ? 'active' : 'inactive');
          panel.hidden = !active;
        }
      }
    },

    onKeydown(event) {
      const current = event.target.closest('[role="tab"]');
      if (!current) {
        return;
      }
      const tabs = this.tabs();
      const index = tabs.indexOf(current);
      let next = null;
      if (event.key === 'ArrowRight') {
        next = tabs[(index + 1) % tabs.length];
      } else if (event.key === 'ArrowLeft') {
        next = tabs[(index - 1 + tabs.length) % tabs.length];
      } else if (event.key === 'Home') {
        next = tabs[0];
      } else if (event.key === 'End') {
        next = tabs[tabs.length - 1];
      }
      if (!next) {
        return;
      }
      event.preventDefault();
      this.activate(next);
      next.focus();
    },
  };
}

export function qsToast() {
  let root = null;
  const paused = { pointer: false, focus: false };

  return {
    timer: null,
    remaining: 0,
    startedAt: 0,

    init() {
      root = this.$el;
      const duration = Number(root.dataset.qsDuration || 0);
      this.remaining = Number.isFinite(duration) && duration > 0 ? duration : 0;
      if (this.remaining > 0) {
        this.start();
      }
      root.addEventListener('mouseenter', () => this.setPaused('pointer', true));
      root.addEventListener('mouseleave', () => this.setPaused('pointer', false));
      root.addEventListener('focusin', () => this.setPaused('focus', true));
      root.addEventListener('focusout', (event) => {
        if (!root.contains(event.relatedTarget)) {
          this.setPaused('focus', false);
        }
      });
    },

    setPaused(reason, value) {
      paused[reason] = value;
      if (paused.pointer || paused.focus) {
        this.pause();
      } else {
        this.resume();
      }
    },

    start() {
      this.startedAt = Date.now();
      this.timer = setTimeout(() => this.dismiss(), this.remaining);
    },

    pause() {
      if (this.timer === null) {
        return;
      }
      clearTimeout(this.timer);
      this.timer = null;
      this.remaining -= Date.now() - this.startedAt;
      if (this.remaining < 0) {
        this.remaining = 0;
      }
    },

    resume() {
      if (
        this.timer === null
        && this.remaining > 0
        && root.dataset.state === 'open'
      ) {
        this.start();
      }
    },

    dismiss() {
      if (this.timer !== null) {
        clearTimeout(this.timer);
        this.timer = null;
      }
      root.setAttribute('data-state', 'closed');
      root.hidden = true;
    },
  };
}

export function qsAvatar() {
  let root = null;

  return {
    init() {
      root = this.$el;
      const image = this.$refs.image;
      if (!image) {
        return;
      }
      const fail = () => root.setAttribute('data-state', 'fallback');
      image.addEventListener('error', fail);
      if (image.complete && image.naturalWidth === 0) {
        fail();
      }
    },
  };
}

export function registerQuickScaleUI(Alpine) {
  Alpine.data('qsDropdown', qsDropdown);
  Alpine.data('qsDialog', qsDialog);
  Alpine.data('qsTabs', qsTabs);
  Alpine.data('qsToast', qsToast);
  Alpine.data('qsAvatar', qsAvatar);
  Alpine.data('qsThemeToggle', qsThemeToggle);
}

if (typeof window !== 'undefined') {
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.registerUI = registerQuickScaleUI;
  if (window.Alpine) {
    registerQuickScaleUI(window.Alpine);
  }
}
