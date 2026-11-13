import { createRoot, type Root } from 'react-dom/client'
import type { ComponentType } from 'react'

export type IslandProps = Record<string, unknown>

type IslandComponent = ComponentType<{ props: IslandProps }>

type QuickScaleFailureReporter = {
  islandFailed?: (element: HTMLElement, error: unknown) => void
}

declare global {
  interface Window {
    QuickScale?: QuickScaleFailureReporter
  }
}

function parseProps(raw: string | undefined): IslandProps {
  if (!raw) {
    return {}
  }

  const parsed: unknown = JSON.parse(raw)
  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new TypeError('Island props must be a JSON object')
  }

  return parsed as IslandProps
}

/**
 * Register one island custom element that renders a React component.
 *
 * Props travel on the element's `data-qs-props` JSON attribute; the kit's
 * `{% qs_island %}` tag writes it. The element renders in light DOM so the
 * page's Tailwind CSS and tokens apply. A mount failure unmounts the root and
 * hands the element to the kit's `QuickScale.islandFailed`, which shows the
 * visible kit alert instead of a silent blank region.
 */
export function defineIsland(tag: string, Component: IslandComponent): void {
  if (customElements.get(tag)) {
    return
  }

  class QuickScaleIslandElement extends HTMLElement {
    private root?: Root

    connectedCallback(): void {
      if (this.root) {
        return
      }

      let props: IslandProps
      try {
        props = parseProps(this.dataset.qsProps)
      } catch (error) {
        this.fail(error)
        return
      }

      this.root = createRoot(this, {
        onUncaughtError: (error) => this.fail(error),
      })
      this.root.render(<Component props={props} />)
    }

    disconnectedCallback(): void {
      this.root?.unmount()
      this.root = undefined
    }

    private fail(error: unknown): void {
      this.root?.unmount()
      this.root = undefined
      window.QuickScale?.islandFailed?.(this, error)
    }
  }

  customElements.define(tag, QuickScaleIslandElement)
}
