import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { OrgListPage } from '@/pages/orgs/OrgListPage'
import type { QuickScaleConfig } from '@/hooks/useModules'
import { moduleFlags, modulePaths, moduleApiPaths, moduleDocumentPaths } from '@/test/seamFixtures'

const fetchMock = vi.fn()

vi.stubGlobal('fetch', fetchMock)

function buildConfig(): QuickScaleConfig {
  return {
    projectName: 'QuickScale Test Project',
    modules: moduleFlags(),
    modulePaths: modulePaths({ analytics: '/analytics/' }),
    moduleApiPaths: moduleApiPaths(),
    moduleDocumentPaths: moduleDocumentPaths(),
    owner: { mode: 'saas', currentOrgSlug: null },
  }
}

function jsonResponse(status: number, payload: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers({ 'content-type': 'application/json' }),
    json: async () => payload,
  } as Response
}

function renderPage() {
  window.__QUICKSCALE__ = buildConfig()
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <OrgListPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  fetchMock.mockReset()
  delete window.__QUICKSCALE__
})

describe('OrgListPage', () => {
  it('renders the loading skeleton cards while the org list loads', () => {
    fetchMock.mockReturnValue(new Promise(() => {}))
    const { container } = renderPage()

    expect(container.querySelectorAll('.animate-pulse')).toHaveLength(3)
  })

  it('renders the state panel when the org list request fails', async () => {
    fetchMock.mockResolvedValue(jsonResponse(500, { error: { code: 'server_error' } }))
    renderPage()

    expect(await screen.findByText('Unable to load organizations')).toBeInTheDocument()
    expect(screen.getByText('API Error: 500')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /back to workspace/i })).toHaveAttribute(
      'href',
      '/orgs',
    )
  })

  it('opens each workspace through the session-writing document route', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(200, [
          {
            id: '1',
            name: 'Personal Space',
            slug: 'personal-space',
            is_personal: true,
          },
          {
            id: '2',
            name: 'Acme Inc',
            slug: 'acme',
            is_personal: false,
            role_label: 'Admin',
          },
        ]),
      )
      .mockResolvedValueOnce(jsonResponse(200, []))
    renderPage()

    expect(await screen.findByText('Personal Space')).toBeInTheDocument()
    expect(screen.getByText('Personal workspace')).toBeInTheDocument()
    expect(screen.getByText('Acme Inc')).toBeInTheDocument()
    expect(screen.getByText('/acme')).toBeInTheDocument()
    expect(screen.getByText('Shared organization workspace')).toBeInTheDocument()
    expect(screen.getByText('Admin')).toBeInTheDocument()
    expect(screen.getByText(/more than one organization membership/i)).toBeInTheDocument()

    const openLinks = screen.getAllByRole('link', { name: /open workspace/i })
    expect(openLinks[0]).toHaveAttribute('href', '/orgs/personal-space/select/')
    expect(openLinks[1]).toHaveAttribute('href', '/orgs/acme/select/')
    expect(screen.queryByRole('link', { name: /create organization/i })).toBeNull()
  })

  it('shows a single organization without offering a second creation', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(200, [
          { id: '1', name: 'Acme Inc', slug: 'acme', is_personal: false },
        ]),
      )
      .mockResolvedValueOnce(jsonResponse(200, []))
    renderPage()

    expect(await screen.findByText('Acme Inc')).toBeInTheDocument()
    expect(screen.queryByText(/more than one organization membership/i)).toBeNull()
    expect(screen.queryByRole('link', { name: /create/i })).toBeNull()
    expect(screen.getByRole('link', { name: /open workspace/i })).toHaveAttribute(
      'href',
      '/orgs/acme/select/',
    )
  })

  it('renders the empty state when no organizations exist', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, []))
    renderPage()

    expect(await screen.findByText('No organizations yet')).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: /create your first organization/i }),
    ).toHaveAttribute('href', '/orgs/new')
  })
})
