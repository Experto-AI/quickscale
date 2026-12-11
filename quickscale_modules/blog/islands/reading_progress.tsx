import { useEffect, useState } from 'react'

import { Badge, Button } from '@/components/kit'
import { defineIsland, type IslandProps } from '@/islands/_defineIsland'

function readPercent(): number {
  const documentElement = document.documentElement
  const scrollable = documentElement.scrollHeight - documentElement.clientHeight
  if (scrollable <= 0) {
    return 100
  }

  return Math.min(100, Math.max(0, Math.round((documentElement.scrollTop / scrollable) * 100)))
}

/**
 * Blog reading-progress island (SA391).
 *
 * The post itself is server-rendered; this island only adds the reading
 * position and a back-to-top action, so a page without it loses no content and
 * requests no island bundle. It renders through the kit React components, the
 * React half of the classes the Django templates use.
 */
function ReadingProgress({ props }: { props: IslandProps }) {
  const [percent, setPercent] = useState(readPercent)
  const label = typeof props.label === 'string' ? props.label : 'Reading progress'

  useEffect(() => {
    const update = () => setPercent(readPercent())
    update()
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', update)
    return () => {
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
  }, [])

  return (
    <aside
      className="fixed inset-x-0 bottom-4 z-40 mx-auto flex w-fit items-center gap-2 rounded-full border bg-background/95 px-3 py-2 shadow"
      aria-label={label}
    >
      <Badge variant="secondary">{percent}% read</Badge>
      <Button size="sm" variant="ghost" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>
        Back to top
      </Button>
    </aside>
  )
}

defineIsland('qs-blog-reading-progress', ReadingProgress)
