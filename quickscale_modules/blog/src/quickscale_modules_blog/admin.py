"""Admin configuration for QuickScale blog module"""

from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from markdownx.admin import MarkdownxModelAdmin

from quickscale_modules_orgs.admin import OrgAwareAdminMixin, TenantModelAdmin
from quickscale_modules_orgs.models import OrgRole, Organization
from quickscale_modules_orgs.permissions import user_has_org_role
from quickscale_modules_orgs.public_context import is_saas_mode

from .models import (
    _ROUTABLE_SLUG_PATTERN,
    AuthorProfile,
    BlogMediaAsset,
    Category,
    Post,
    Tag,
)


class PostAdminForm(forms.ModelForm):
    """Admin form for blog posts."""

    class Meta:
        model = Post
        fields = "__all__"

    def __init__(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)
        if "author" in self.fields:
            self.fields["author"].required = False
            if (
                not self.instance.pk
                and self.request
                and self.request.user.is_authenticated
            ):
                self.fields["author"].initial = self.request.user


@admin.register(Category)
class CategoryAdmin(OrgAwareAdminMixin, TenantModelAdmin):
    """Admin for blog categories"""

    list_display = ["name", "slug", "organization"]
    list_filter = ["organization"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "description"]


@admin.register(Tag)
class TagAdmin(OrgAwareAdminMixin, TenantModelAdmin):
    """Admin for blog tags"""

    list_display = ["name", "slug", "organization"]
    list_filter = ["organization"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name"]


@admin.register(AuthorProfile)
class AuthorProfileAdmin(admin.ModelAdmin):
    """Admin for author profiles"""

    list_display = ["user", "bio"]
    search_fields = ["user__username", "user__email", "bio"]
    raw_id_fields = ["user"]


@admin.register(BlogMediaAsset)
class BlogMediaAssetAdmin(OrgAwareAdminMixin, TenantModelAdmin):
    """Admin for uploaded blog media assets."""

    list_display = [
        "original_filename",
        "kind",
        "organization",
        "uploaded_by",
        "width",
        "height",
        "created_at",
    ]
    list_filter = ["organization", "kind", "created_at"]
    search_fields = ["original_filename", "alt", "uploaded_by__username"]
    readonly_fields = ["width", "height", "created_at"]


class MissingSlugFilter(admin.SimpleListFilter):
    """List posts whose slug cannot route, so operators can repair them."""

    title = "slug"
    parameter_name = "unroutable_slug"

    def lookups(self, request, _model_admin):  # type: ignore[no-untyped-def]
        """Offer the one repair-list view: posts without a routable slug."""
        return [("unroutable", "Posts without a routable slug")]

    def queryset(self, request, queryset):  # type: ignore[no-untyped-def]
        """Restrict the changelist to unroutable-slug posts when selected."""
        if self.value() == "unroutable":
            return queryset.exclude(slug__regex=_ROUTABLE_SLUG_PATTERN)
        return queryset


@admin.register(Post)
class PostAdmin(TenantModelAdmin, OrgAwareAdminMixin, MarkdownxModelAdmin):
    """Admin for blog posts with Markdown support"""

    form = PostAdminForm
    _org_related_fields = ["category", "tags"]

    # The tenant wrapper must run last during form construction. Keep the
    # org-aware overrides explicit so their narrower return types also win.
    get_exclude = OrgAwareAdminMixin.get_exclude
    get_fieldsets = OrgAwareAdminMixin.get_fieldsets
    get_readonly_fields = OrgAwareAdminMixin.get_readonly_fields

    list_display = [
        "title",
        "slug",
        "author",
        "status",
        "category",
        "organization",
        "published_at",
        "created_at",
    ]
    list_filter = [
        "organization",
        "status",
        MissingSlugFilter,
        "category",
        "created_at",
        "published_at",
    ]
    search_fields = ["title", "slug", "content", "author__username"]
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ["tags"]
    date_hierarchy = "published_at"

    fieldsets = [
        (
            "Content",
            {
                "fields": [
                    "title",
                    "slug",
                    "author",
                    "organization",
                    "content",
                    "excerpt",
                ],
            },
        ),
        (
            "Media",
            {
                "fields": ["featured_image", "featured_image_alt"],
            },
        ),
        (
            "Classification",
            {
                "fields": ["status", "category", "tags"],
            },
        ),
        (
            "Dates",
            {
                "fields": ["published_at"],
                "classes": ["collapse"],
            },
        ),
    ]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):  # type: ignore[no-untyped-def]
        """Show author as dropdown with blank default and current user option."""
        if db_field.name == "author":
            user_model = get_user_model()
            allowed_author_ids = {request.user.pk}

            object_id = (
                request.resolver_match.kwargs.get("object_id")
                if request.resolver_match
                else None
            )
            if object_id:
                try:
                    current_author_id = Post.all_objects.values_list(
                        "author_id", flat=True
                    ).get(pk=object_id)
                    allowed_author_ids.add(current_author_id)
                except Post.DoesNotExist:
                    pass
                except ValueError:
                    pass
                except TypeError:
                    pass

            kwargs["empty_label"] = "No author"

            kwargs["queryset"] = user_model.objects.filter(
                pk__in=allowed_author_ids
            ).order_by("username")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):  # type: ignore[no-untyped-def]
        """Save the model."""
        super().save_model(request, obj, form, change)

    def get_form(self, request, obj=None, change=False, **kwargs):  # type: ignore[no-untyped-def]
        """Default authorized Solo additions to System without overriding VIEW-AS."""
        form_class = super().get_form(request, obj, change=change, **kwargs)
        organization = form_class.base_fields.get("organization")
        if (
            obj is None
            and not is_saas_mode()
            and organization is not None
            and not organization.disabled
        ):
            system_org = Organization.objects.get_system_org()
            # Admin selection requires membership, not a particular org role.
            if user_has_org_role(request.user, system_org, OrgRole.VIEWER):
                organization.initial = system_org.pk

        class RequestAwareForm(form_class):  # type: ignore[valid-type,misc]
            def __init__(self, *args, **inner_kwargs):  # type: ignore[no-untyped-def]
                inner_kwargs["request"] = request
                super().__init__(*args, **inner_kwargs)
                if organization is not None and organization.disabled and obj is None:
                    # The locked field's initial wins over add-page query defaults.
                    self.initial.pop("organization", None)

        # TenantModelAdmin applies the VIEW-AS lock after the same-org
        # wrapper builds its fields. Preserve them in the request-aware form.
        RequestAwareForm.base_fields = form_class.base_fields
        return RequestAwareForm
