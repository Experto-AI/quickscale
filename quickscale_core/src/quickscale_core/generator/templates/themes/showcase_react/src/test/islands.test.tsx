import { useEffect, useState } from 'react'
import { waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { defineIsland } from '@/islands/_defineIsland'

function mountElement(tag: string, props?: string): HTMLElement {
  const element = document.createElement(tag)
  if (props !== undefined) {
    element.dataset.qsProps = props
  }
  document.body.append(element)
  return element
}

afterEach(() => {
  document.body.innerHTML = ''
  delete window.QuickScale
})

describe('defineIsland', () => {
  it('mounts the component in light DOM with parsed props', async () => {
    defineIsland('qs-test-reading-progress', ({ props }) => (
      <p data-testid="label">{String(props.label)}</p>
    ))

    const element = mountElement(
      'qs-test-reading-progress',
      '{"label":"Reading progress"}',
    )

    await waitFor(() => {
      expect(element.textContent).toBe('Reading progress')
    })
    expect(element.shadowRoot).toBeNull()
  })

  it('renders an empty props object when the attribute is absent', async () => {
    defineIsland('qs-test-no-props', ({ props }) => (
      <p>{Object.keys(props).length === 0 ? 'empty' : 'unexpected'}</p>
    ))

    const element = mountElement('qs-test-no-props')

    await waitFor(() => {
      expect(element.textContent).toBe('empty')
    })
  })

  it('hands a malformed props payload to the kit failure state', () => {
    const islandFailed = vi.fn()
    window.QuickScale = { islandFailed }
    defineIsland('qs-test-invalid-props', () => <p>never</p>)

    const element = mountElement('qs-test-invalid-props', '[]')

    expect(islandFailed).toHaveBeenCalledWith(element, expect.any(TypeError))
  })

  it('unmounts the root when the element leaves the document', async () => {
    let cleanedUp = false
    defineIsland('qs-test-unmount', () => {
      useEffect(() => () => {
        cleanedUp = true
      }, [])
      return <p>mounted</p>
    })

    const element = mountElement('qs-test-unmount')
    await waitFor(() => {
      expect(element.textContent).toBe('mounted')
    })

    element.remove()
    expect(cleanedUp).toBe(true)
  })

  it('hands a render crash to the kit failure state', async () => {
    const islandFailed = vi.fn()
    window.QuickScale = { islandFailed }
    defineIsland('qs-test-crash', () => {
      const [failed] = useState(() => {
        throw new Error('boom')
      })
      return <p>{String(failed)}</p>
    })

    const element = mountElement('qs-test-crash')

    await waitFor(() => {
      expect(islandFailed).toHaveBeenCalledWith(element, expect.any(Error))
    })
  })

  it('ignores a second registration of the same tag', () => {
    defineIsland('qs-test-once', () => <p>first</p>)

    expect(() => defineIsland('qs-test-once', () => <p>second</p>)).not.toThrow()
  })
})
