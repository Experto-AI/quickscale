import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import {
  Alert,
  AlertDescription,
  AlertTitle,
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/kit'

describe('kit React components', () => {
  it('writes the kit button classes instead of shadcn utilities', () => {
    render(
      <Button variant="secondary" size="sm">
        Save
      </Button>,
    )

    const button = screen.getByRole('button', { name: 'Save' })
    expect(button.className).toBe('qs-btn qs-btn-secondary qs-btn-sm')
    expect(button.getAttribute('type')).toBe('button')
  })

  it('keeps an explicit button type', () => {
    render(<Button type="submit">Save</Button>)

    expect(
      screen.getByRole('button', { name: 'Save' }).getAttribute('type'),
    ).toBe('submit')
  })

  it('renders a button as its child with asChild', () => {
    render(
      <Button asChild>
        <a href="/next">Next</a>
      </Button>,
    )

    expect(screen.getByRole('link', { name: 'Next' }).className).toBe(
      'qs-btn qs-btn-primary',
    )
  })

  it('writes the kit badge variant class', () => {
    render(<Badge variant="outline">Draft</Badge>)

    expect(screen.getByText('Draft').className).toBe(
      'qs-badge qs-badge-outline',
    )
  })

  it('renders the card family on the kit classes', () => {
    const { container } = render(
      <Card>
        <CardHeader>
          <CardTitle>Title</CardTitle>
          <CardDescription>Description</CardDescription>
        </CardHeader>
        <CardContent>Body</CardContent>
        <CardFooter>Footer</CardFooter>
      </Card>,
    )

    expect(container.querySelector('.qs-card')).not.toBeNull()
    expect(container.querySelector('.qs-card-header')).not.toBeNull()
    expect(container.querySelector('.qs-card-title')?.textContent).toBe(
      'Title',
    )
    expect(container.querySelector('.qs-card-description')?.textContent).toBe(
      'Description',
    )
    expect(container.querySelector('.qs-card-content')?.textContent).toBe(
      'Body',
    )
    expect(container.querySelector('.qs-card-footer')?.textContent).toBe(
      'Footer',
    )
  })

  it('renders the alert family on the kit classes', () => {
    const { container } = render(
      <Alert variant="warning">
        <AlertTitle>Careful</AlertTitle>
        <AlertDescription>Read this.</AlertDescription>
      </Alert>,
    )

    expect(container.querySelector('.qs-alert')).not.toBeNull()
    expect(container.querySelector('.qs-alert-warning')).not.toBeNull()
    expect(container.querySelector('.qs-alert-title')?.textContent).toBe(
      'Careful',
    )
    expect(container.querySelector('.qs-alert-description')?.textContent).toBe(
      'Read this.',
    )
  })
})
