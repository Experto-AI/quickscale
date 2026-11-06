import { Link } from 'react-router-dom'
import { Building2, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useOrgNavigation } from '@/hooks/useOrgNavigation'
import { useOrgs } from '@/hooks/useOrgs'

export function OrgSwitcher() {
  const { appPaths, currentOrgSlug, isSaas } = useOrgNavigation()
  const orgsQuery = useOrgs()

  if (!isSaas) {
    return null
  }

  const organizations = orgsQuery.data?.organizations ?? []
  const activeOrganization = organizations.find(
    (organization) => organization.slug === currentOrgSlug,
  )

  return (
    <div className="space-y-3 rounded-lg bg-sidebar-accent/40 p-4">
      <div className="flex items-center gap-2 text-sm font-medium text-sidebar-foreground">
        <Building2 className="h-4 w-4" />
        Organization
      </div>

      {orgsQuery.isLoading ? (
        <div className="flex items-center gap-2 rounded-md border border-sidebar-border/60 px-3 py-2 text-sm text-sidebar-foreground/70">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading organizations...
        </div>
      ) : orgsQuery.isError ? (
        <div className="space-y-2 rounded-md border border-sidebar-border/60 px-3 py-2">
          <p className="text-sm font-medium text-sidebar-foreground">
            Organization unavailable
          </p>
          <p className="text-xs text-sidebar-foreground/70">
            Your organization could not be loaded right now.
          </p>
          <Button variant="outline" size="sm" asChild className="w-full justify-start">
            <Link to={appPaths.orgList}>Open organizations</Link>
          </Button>
        </div>
      ) : organizations.length === 0 ? (
        <Button variant="outline" asChild className="w-full justify-start">
          <Link to={appPaths.orgCreate}>Create your first organization</Link>
        </Button>
      ) : activeOrganization ? (
        <div className="rounded-md border border-sidebar-border/60 px-3 py-2">
          <p className="text-sm font-medium text-sidebar-foreground">
            {activeOrganization.name}
          </p>
          <p className="mt-1 text-xs text-sidebar-foreground/70">
            Workspace shown in this view.
          </p>
        </div>
      ) : (
        <Button variant="outline" asChild className="w-full justify-start">
          <Link to={appPaths.orgList}>Open your organization</Link>
        </Button>
      )}
    </div>
  )
}
