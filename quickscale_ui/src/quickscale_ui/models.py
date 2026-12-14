# mypy: disable-error-code="var-annotated"
"""Models for the QuickScale UI kit.

The kit persists only the per-client client-report throttle budget.  Its own
table keeps an active window outside Django's shared cache table, whose
ordinary writes can cull live cache rows.
"""

from __future__ import annotations

from django.db import models


class ClientReportBudget(models.Model):
    """One client's fixed-window report budget for a throttle key."""

    tenant_excluded = "Operational report throttle budget — global, not tenant-scoped."

    budget_key = models.CharField(max_length=255, primary_key=True)
    report_count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "client report budget"
        verbose_name_plural = "client report budgets"

    def __str__(self) -> str:
        return f"{self.budget_key}: {self.report_count}"
