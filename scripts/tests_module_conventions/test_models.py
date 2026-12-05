"""Control cases for the models module-convention rules."""

from __future__ import annotations

import pytest

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import (
    _golden_module,
    _violations,
    _with_files,
)

NON_TENANT_MODELS = (
    _golden_module().files["models.py"] + "\n\nclass Gadget(models.Model):\n"
    "    class Meta:\n"
    "        ordering = ['pk']\n\n"
    "    def __str__(self) -> str:\n"
    "        return 'gadget'\n"
)


def test_tenant_meta_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=(
            "from quickscale_modules_orgs.models import TenantModel\n\n\n"
            "class Widget(TenantModel):\n"
            "    class Meta:\n"
            "        ordering = ['pk']\n\n"
            "    def __str__(self) -> str:\n"
            "        return 'widget'\n"
        ),
    )
    assert _violations(checker.rule_13_tenant_models, broken)


def test_admin_registration_controls() -> None:
    module = _golden_module()
    tenant_admin = (
        "from django.contrib import admin\n"
        "from quickscale_modules_orgs.admin import TenantModelAdmin\n\n"
        "from quickscale_modules_demo.models import Widget\n\n\n"
        "@admin.register(Widget)\n"
        "class WidgetAdmin(TenantModelAdmin):\n"
        '    list_display = ["organization"]\n'
        '    list_filter = ["organization"]\n'
    )
    accepted = _with_files(module, **{"admin.py": tenant_admin})
    assert _violations(checker.rule_13_tenant_models, accepted) == []

    plain_admin = (
        "from django.contrib import admin\n"
        "from quickscale_modules_demo.models import Widget\n\n\n"
        "@admin.register(Widget)\n"
        "class WidgetAdmin(admin.ModelAdmin):\n"
        "    pass\n"
    )
    refused = _with_files(module, **{"admin.py": plain_admin})
    assert any(
        "use TenantModelAdmin" in violation
        for violation in _violations(checker.rule_13_tenant_models, refused)
    )


def test_admin_organization_column_and_filter_control() -> None:
    """Rule 13: a tenant admin exposes the organization column and filter."""
    module = _golden_module()
    missing_both = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_orgs.admin import TenantModelAdmin\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(TenantModelAdmin):\n"
                "    list_display = ['pk']\n"
                "    list_filter = ['status']\n"
            )
        },
    )
    violations = _violations(checker.rule_13_tenant_models, missing_both)
    assert any("organization column in list_display" in violation for violation in violations)
    assert any("organization filter in list_filter" in violation for violation in violations)

    with_selector = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_orgs.admin import TenantModelAdmin\n"
                "from quickscale_modules_demo.admin_filters import OrganizationListFilter\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(TenantModelAdmin):\n"
                "    list_display = ['organization', 'pk']\n"
                "    list_filter = [OrganizationListFilter, 'status']\n"
            )
        },
    )
    assert _violations(checker.rule_13_tenant_models, with_selector) == []

    computed_override = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_orgs.admin import TenantModelAdmin\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "class WidgetAdminBase(TenantModelAdmin):\n"
                "    list_display = ['organization']\n"
                "    list_filter = ['organization']\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(WidgetAdminBase):\n"
                "    list_filter = build_filters()\n"
            )
        },
    )
    assert any(
        "organization filter in list_filter" in violation
        for violation in _violations(checker.rule_13_tenant_models, computed_override)
    )


def test_admin_non_tenant_registration_control() -> None:
    module = _with_files(_golden_module(), models=NON_TENANT_MODELS)
    tenant_admin = (
        "from django.contrib import admin\n"
        "from quickscale_modules_orgs.admin import TenantModelAdmin\n"
        "from quickscale_modules_demo.models import Gadget\n\n\n"
        "@admin.register(Gadget)\n"
        "class GadgetAdmin(TenantModelAdmin):\n"
        "    pass\n"
    )
    refused = _with_files(module, **{"admin.py": tenant_admin})
    assert any(
        "use admin.ModelAdmin" in violation
        for violation in _violations(checker.rule_13_tenant_models, refused)
    )

    plain_admin = (
        "from django.contrib import admin\n"
        "from quickscale_modules_demo.models import Gadget\n\n\n"
        "@admin.register(Gadget)\n"
        "class GadgetAdmin(admin.ModelAdmin):\n"
        "    pass\n"
    )
    accepted = _with_files(module, **{"admin.py": plain_admin})
    assert _violations(checker.rule_13_tenant_models, accepted) == []


def test_admin_multi_model_registration_control() -> None:
    module = _with_files(_golden_module(), models=NON_TENANT_MODELS)
    mixed = (
        "from django.contrib import admin\n"
        "from quickscale_modules_orgs.admin import TenantModelAdmin\n"
        "from quickscale_modules_demo.models import Gadget, Widget\n\n\n"
        "@admin.register(Widget, Gadget)\n"
        "class MixedAdmin(TenantModelAdmin):\n"
        '    list_display = ["organization"]\n'
        '    list_filter = ["organization"]\n'
    )
    refused = _with_files(module, **{"admin.py": mixed})
    violations = _violations(checker.rule_13_tenant_models, refused)
    assert any("non-tenant model Gadget" in violation for violation in violations)
    assert not any("tenant model Widget" in violation for violation in violations)


def test_admin_registration_spelling_and_origin_controls() -> None:
    module = _golden_module()
    site_call = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_demo.models import Widget\n\n"
                "admin.site.register(Widget)\n"
            )
        },
    )
    assert any(
        "use @admin.register" in violation
        for violation in _violations(checker.rule_13_tenant_models, site_call)
    )

    local_base = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "class TenantModelAdmin:\n"
                "    pass\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(TenantModelAdmin):\n"
                "    pass\n"
            )
        },
    )
    assert any(
        "use TenantModelAdmin" in violation
        for violation in _violations(checker.rule_13_tenant_models, local_base)
    )

    undefined = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_orgs.models import Organization\n\n\n"
                "@admin.register(Organization)\n"
                "class OrganizationAdmin(admin.ModelAdmin):\n"
                "    pass\n"
            )
        },
    )
    assert any(
        "does not define" in violation
        for violation in _violations(checker.rule_13_tenant_models, undefined)
    )


def test_admin_base_chain_and_alias_controls() -> None:
    module = _golden_module()
    chained = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from ._admin_base import WidgetAdminBase\n\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(WidgetAdminBase):\n"
                '    list_display = ["organization"]\n'
                '    list_filter = ["organization"]\n'
            ),
            "_admin_base.py": (
                "from quickscale_modules_orgs.admin import TenantModelAdmin\n\n\n"
                "class WidgetAdminBase(TenantModelAdmin):\n"
                "    pass\n"
            ),
        },
    )
    assert _violations(checker.rule_13_tenant_models, chained) == []

    aliased = _with_files(
        module,
        **{
            "admin.py": (
                "from django.contrib import admin\n"
                "from quickscale_modules_orgs.admin import TenantModelAdmin as OrgsAdmin\n"
                "from quickscale_modules_demo.models import Widget\n\n\n"
                "@admin.register(Widget)\n"
                "class WidgetAdmin(OrgsAdmin):\n"
                '    list_display = ["organization"]\n'
                '    list_filter = ["organization"]\n'
            )
        },
    )
    assert _violations(checker.rule_13_tenant_models, aliased) == []


def test_model_str_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=(
            "from quickscale_modules_orgs.models import TenantModel\n\n\n"
            "class Widget(TenantModel):\n"
            "    class Meta(TenantModel.Meta):\n"
            "        ordering = ['pk']\n"
        ),
    )
    assert any(
        "__str__" in violation for violation in _violations(checker.rule_14_model_basics, broken)
    )


def test_literal_choices_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=(
            "from quickscale_modules_orgs.models import TenantModel\n\n"
            "WIDGET_CHOICES = ['a', 'b']\n\n\n"
            "class Widget(TenantModel):\n"
            "    class Meta(TenantModel.Meta):\n"
            "        ordering = ['pk']\n\n"
            "    def __str__(self) -> str:\n"
            "        return 'widget'\n"
        ),
    )
    assert any(
        "choice" in violation for violation in _violations(checker.rule_14_model_basics, broken)
    )


def test_upload_to_extension_control() -> None:
    module = _golden_module()
    client_named_models = (
        "from pathlib import Path\n\n"
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n\n"
        "def widget_upload_to(instance, filename):\n"
        '    return f"widgets/{Path(filename).suffix.lower()}"\n\n\n'
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(upload_to=widget_upload_to)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    flagged = _with_files(module, models=client_named_models)
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted_models = client_named_models.replace(
        '    return f"widgets/{Path(filename).suffix.lower()}"\n',
        '    return f"widgets/{filename}"\n',
    )
    accepted = _with_files(module, models=accepted_models)
    assert _violations(checker.rule_14_model_basics, accepted) == []


@pytest.mark.parametrize(
    "import_line",
    [
        "from ._uploads import widget_upload_to",
        "from quickscale_modules_demo._uploads import widget_upload_to",
    ],
)
def test_upload_to_extension_via_sibling_builder_control(
    import_line: str,
) -> None:
    module = _golden_module()
    imported_models = (
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n"
        f"{import_line}\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(upload_to=widget_upload_to)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    flagged = _with_files(
        module,
        models=imported_models,
        **{
            "_uploads.py": (
                "from pathlib import Path\n\n\n"
                "def widget_upload_to(instance, filename):\n"
                '    return f"widgets/{Path(filename).suffix.lower()}"\n'
            )
        },
    )
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted = _with_files(
        module,
        models=imported_models,
        **{
            "_uploads.py": (
                'def widget_upload_to(instance, filename):\n    return f"widgets/{filename}"\n'
            )
        },
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_upload_to_extension_via_custom_field_control() -> None:
    module = _golden_module()
    custom_field_models = (
        "from pathlib import Path\n\n"
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n\n"
        "def widget_upload_to(instance, filename):\n"
        '    return f"widgets/{Path(filename).suffix.lower()}"\n\n\n'
        "class WidgetImageField(models.ImageField):\n"
        "    pass\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = WidgetImageField(upload_to=widget_upload_to)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    flagged = _with_files(module, models=custom_field_models)
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted_models = custom_field_models.replace(
        '    return f"widgets/{Path(filename).suffix.lower()}"\n',
        '    return f"widgets/{filename}"\n',
    )
    accepted = _with_files(module, models=accepted_models)
    assert _violations(checker.rule_14_model_basics, accepted) == []


@pytest.mark.parametrize(
    "import_line",
    [
        "from . import _uploads",
        "from quickscale_modules_demo import _uploads",
        "import quickscale_modules_demo._uploads as _uploads",
    ],
)
def test_upload_to_extension_via_qualified_builder_control(
    import_line: str,
) -> None:
    module = _golden_module()
    qualified_models = (
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n"
        f"{import_line}\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(upload_to=_uploads.widget_upload_to)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    flagged = _with_files(
        module,
        models=qualified_models,
        **{
            "_uploads.py": (
                "from pathlib import Path\n\n\n"
                "def widget_upload_to(instance, filename):\n"
                '    return f"widgets/{Path(filename).suffix.lower()}"\n'
            )
        },
    )
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted = _with_files(
        module,
        models=qualified_models,
        **{
            "_uploads.py": (
                'def widget_upload_to(instance, filename):\n    return f"widgets/{filename}"\n'
            )
        },
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


@pytest.mark.parametrize(
    "import_line",
    [
        "from ._uploads import widget_upload_to as image_path",
        "from quickscale_modules_demo._uploads import widget_upload_to as image_path",
    ],
)
def test_upload_to_extension_via_function_alias_control(
    import_line: str,
) -> None:
    module = _golden_module()
    aliased_models = (
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n"
        f"{import_line}\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(upload_to=image_path)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    flagged = _with_files(
        module,
        models=aliased_models,
        **{
            "_uploads.py": (
                "from pathlib import Path\n\n\n"
                "def widget_upload_to(instance, filename):\n"
                '    return f"widgets/{Path(filename).suffix.lower()}"\n'
            )
        },
    )
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted = _with_files(
        module,
        models=aliased_models,
        **{
            "_uploads.py": (
                'def widget_upload_to(instance, filename):\n    return f"widgets/{filename}"\n'
            )
        },
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_upload_to_extension_same_named_decoy_control() -> None:
    module = _golden_module()
    qualified_models = (
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n"
        "from . import _uploads\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(upload_to=_uploads.widget_upload_to)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    accepted = _with_files(
        module,
        models=qualified_models,
        **{
            "_uploads.py": (
                'def widget_upload_to(instance, filename):\n    return f"widgets/{filename}"\n'
            ),
            "_archive.py": (
                "from pathlib import Path\n\n\n"
                "def widget_upload_to(instance, filename):\n"
                '    return f"archive/{Path(filename).suffix.lower()}"\n'
            ),
        },
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_upload_to_extension_unaliased_dotted_import_control() -> None:
    module = _golden_module()
    dotted_models = (
        "import quickscale_modules_demo._uploads\n"
        "import quickscale_modules_demo._archive\n\n"
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n\n"
        "class Widget(TenantModel):\n"
        "    image = models.ImageField(\n"
        "        upload_to=quickscale_modules_demo._uploads.widget_upload_to\n"
        "    )\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )
    dirty_builder = (
        "from pathlib import Path\n\n\n"
        "def widget_upload_to(instance, filename):\n"
        '    return f"widgets/{Path(filename).suffix.lower()}"\n'
    )
    clean_builder = 'def widget_upload_to(instance, filename):\n    return f"widgets/{filename}"\n'

    flagged = _with_files(
        module,
        models=dotted_models,
        **{"_uploads.py": dirty_builder, "_archive.py": clean_builder},
    )
    assert any(
        "client filename" in violation
        for violation in _violations(checker.rule_14_model_basics, flagged)
    )

    accepted = _with_files(
        module,
        models=dotted_models,
        **{"_uploads.py": clean_builder, "_archive.py": dirty_builder},
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_constraint_name_controls() -> None:
    module = _golden_module()
    assert _violations(checker.rule_25_constraint_names, module) == []
    unnamed = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        indexes = [models.Index(fields=['name'])]\n"
        ),
    )
    assert any(
        "Index without a name" in violation
        for violation in _violations(checker.rule_25_constraint_names, unnamed)
    )
    bad_prefix = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(fields=['slug'], name='widget_slug_unique')\n"
            "        ]\n"
        ),
    )
    assert any(
        "must start with quickscale_demo_" in violation
        for violation in _violations(checker.rule_25_constraint_names, bad_prefix)
    )
    together = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        unique_together = [('a', 'b')]\n"
        ),
    )
    assert any(
        "uses unique_together" in violation
        for violation in _violations(checker.rule_25_constraint_names, together)
    )
    abstract = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        abstract = True\n"
            "        indexes = [models.Index(fields=['name'])]\n"
        ),
    )
    assert _violations(checker.rule_25_constraint_names, abstract) == []
    abstract_constraint = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        abstract = True\n"
            "        constraints = [models.UniqueConstraint(fields=['slug'])]\n"
        ),
    )
    assert any(
        "UniqueConstraint without a name" in violation
        for violation in _violations(checker.rule_25_constraint_names, abstract_constraint)
    )


def test_model_basics_app_label_control() -> None:
    module = _golden_module()
    assert _violations(checker.rule_14_model_basics, module) == []
    broken = _with_files(
        module,
        models=module.files["models.py"].replace(
            "    class Meta(TenantModel.Meta):\n        ordering = ['pk']",
            "    class Meta(TenantModel.Meta):\n        app_label = 'quickscale_demo'\n"
            "        ordering = ['pk']",
        ),
    )
    assert any(
        "app_label" in violation for violation in _violations(checker.rule_14_model_basics, broken)
    )


def test_model_basics_datetime_suffix_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=module.files["models.py"].replace(
            "    class Meta(TenantModel.Meta):",
            "    published_date = models.DateTimeField(auto_now_add=True)\n\n"
            "    class Meta(TenantModel.Meta):",
        ),
    )
    assert any(
        "_at suffix" in violation for violation in _violations(checker.rule_14_model_basics, broken)
    )
    accepted = _with_files(
        module,
        models=module.files["models.py"].replace(
            "    class Meta(TenantModel.Meta):",
            "    published_at = models.DateTimeField(auto_now_add=True)\n\n"
            "    class Meta(TenantModel.Meta):",
        ),
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_model_basics_verbose_name_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=module.files["models.py"].replace(
            "    class Meta(TenantModel.Meta):\n        ordering = ['pk']",
            "    class Meta(TenantModel.Meta):\n        verbose_name = 'Widget'\n"
            "        ordering = ['pk']",
        ),
    )
    assert any(
        "verbose_name" in violation
        for violation in _violations(checker.rule_14_model_basics, broken)
    )
    accepted = _with_files(
        module,
        models=module.files["models.py"].replace(
            "    class Meta(TenantModel.Meta):\n        ordering = ['pk']",
            "    class Meta(TenantModel.Meta):\n        verbose_name_plural = 'Widgetry'\n"
            "        ordering = ['pk']",
        ),
    )
    assert _violations(checker.rule_14_model_basics, accepted) == []


def test_constraint_token_controls() -> None:
    module = _golden_module()
    wrong_model = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'], name='quickscale_demo_gadget_slug_unique'\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "must start with quickscale_demo_widget_" in violation
        for violation in _violations(checker.rule_25_constraint_names, wrong_model)
    )
    org_token = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'], name='quickscale_demo_widget_org_unique'\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "as 'org'" in violation
        for violation in _violations(checker.rule_25_constraint_names, org_token)
    )
    no_suffix = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'], name='quickscale_demo_widget_slug'\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "must end with _unique" in violation
        for violation in _violations(checker.rule_25_constraint_names, no_suffix)
    )


def test_constraint_field_purpose_control() -> None:
    module = _golden_module()
    wrong_field = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'], name='quickscale_demo_widget_title_unique'\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "constrained field" in violation
        for violation in _violations(checker.rule_25_constraint_names, wrong_field)
    )
    opaque_condition = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "def populated(value):\n"
            "    return models.Q(**{value + '__isnull': False})\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'],\n"
            "                condition=populated('slug'),\n"
            "                name='quickscale_demo_widget_slug_unique',\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert _violations(checker.rule_25_constraint_names, opaque_condition) == []


def test_model_basics_auth_base_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=(
            "from django.contrib.auth.models import AbstractUser\n\n\n"
            "class Account(AbstractUser):\n"
            "    class Meta:\n"
            "        app_label = 'quickscale_demo'\n"
            "        verbose_name = 'Account'\n"
        ),
    )
    violations = _violations(checker.rule_14_model_basics, broken)
    assert any("app_label" in violation for violation in violations)
    assert any("verbose_name" in violation for violation in violations)


def test_constraint_suffix_only_purpose_control() -> None:
    module = _golden_module()
    broken = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.UniqueConstraint(\n"
            "                fields=['slug'], name='quickscale_demo_widget_unique'\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "names no constrained field" in violation
        for violation in _violations(checker.rule_25_constraint_names, broken)
    )


def test_check_constraint_purpose_control() -> None:
    module = _golden_module()
    wrong_field = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.CheckConstraint(\n"
            "                condition=models.Q(quantity__gte=0),\n"
            "                name='quickscale_demo_widget_price_positive',\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert any(
        "names no checked field" in violation
        for violation in _violations(checker.rule_25_constraint_names, wrong_field)
    )
    correct_field = _with_files(
        module,
        models=(
            "from django.db import models\n\n\n"
            "class Widget(models.Model):\n"
            "    class Meta:\n"
            "        constraints = [\n"
            "            models.CheckConstraint(\n"
            "                condition=models.Q(quantity__gte=0),\n"
            "                name='quickscale_demo_widget_quantity_positive',\n"
            "            )\n"
            "        ]\n"
        ),
    )
    assert _violations(checker.rule_25_constraint_names, correct_field) == []


TENANT_REFERENCES = (
    'TENANT = tenant_org_fk()\nMANAGER = TenantManager()\nbase_manager_name = "objects"\n'
)

GETTEXT_VIEWS = (
    "from django.utils.translation import gettext\n\n\n"
    "def label() -> str:\n"
    "    return gettext('demo')\n"
)


def _constraint_models(constraint_block: str) -> str:
    return (
        "from django.db import models\n\n\n"
        "class Widget(models.Model):\n"
        "    class Meta:\n"
        f"{constraint_block}"
    )


def _index_models(index_line: str) -> str:
    return (
        "from django.db import models\n\n\n"
        "class Widget(models.Model):\n"
        "    class Meta:\n"
        "        indexes = [\n"
        f"{index_line}\n"
        "        ]\n"
    )


def _unique_constraint(name: str) -> str:
    return (
        "        constraints = [\n"
        f"            models.UniqueConstraint(fields=['slug'], name='{name}')\n"
        "        ]\n"
    )


def _user_relation_models(related_name: str | None) -> str:
    argument = "" if related_name is None else f", related_name={related_name!r}"
    return (
        "from django.conf import settings\n"
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n\n"
        "class Widget(TenantModel):\n"
        "    owner = models.ForeignKey(settings.AUTH_USER_MODEL, "
        f"on_delete=models.CASCADE{argument})\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )


def _uuid_models() -> str:
    return (
        "import uuid\n\n"
        "from django.db import models\n"
        "from quickscale_modules_orgs.models import TenantModel\n\n\n"
        "class Widget(TenantModel):\n"
        "    id = models.UUIDField(primary_key=True, default=uuid.uuid4)\n\n"
        "    class Meta(TenantModel.Meta):\n"
        "        ordering = ['pk']\n\n"
        "    def __str__(self) -> str:\n"
        "        return 'widget'\n"
    )


def _verbose_plural_models() -> str:
    return (
        _golden_module()
        .files["models.py"]
        .replace(
            "    class Meta(TenantModel.Meta):\n        ordering = ['pk']",
            "    class Meta(TenantModel.Meta):\n        verbose_name_plural = 'widgets'\n"
            "        ordering = ['pk']",
        )
    )


def test_tenant_reference_and_gettext_controls() -> None:
    module = _golden_module()
    tenant_calls = _with_files(module, views=TENANT_REFERENCES)
    assert _violations(checker.rule_13_tenant_models, tenant_calls) == [
        "rule 13: demo: views.py retypes base_manager_name",
        "rule 13: demo: views.py calls tenant_org_fk",
        "rule 13: demo: views.py constructs TenantManager",
    ]
    orgs_tenant_calls = _with_files(_golden_module("orgs"), views=TENANT_REFERENCES)
    assert _violations(checker.rule_13_tenant_models, orgs_tenant_calls) == []
    gettext_views = _with_files(module, views=GETTEXT_VIEWS)
    assert _violations(checker.rule_14_model_basics, gettext_views) == [
        "rule 14: demo: views.py uses gettext",
    ]


def test_model_relation_uuid_and_ordering_controls() -> None:
    module = _golden_module()
    missing_related_name = _with_files(module, models=_user_relation_models(None))
    assert _violations(checker.rule_14_model_basics, missing_related_name) == [
        "rule 14: demo: user relation without an explicit related_name",
    ]
    plus_relation = _with_files(module, models=_user_relation_models("+"))
    assert _violations(checker.rule_14_model_basics, plus_relation) == []
    stem_relation = _with_files(module, models=_user_relation_models("quickscale_demo_owner"))
    assert _violations(checker.rule_14_model_basics, stem_relation) == []
    uuid_primary_key = _with_files(module, models=_uuid_models())
    assert _violations(checker.rule_14_model_basics, uuid_primary_key) == [
        "rule 14: demo: UUID primary key outside orgs",
    ]
    no_ordering = _with_files(
        module, models=module.files["models.py"].replace("        ordering = ['pk']\n", "")
    )
    assert _violations(checker.rule_14_model_basics, no_ordering) == [
        "rule 14: demo: Widget declares no Meta.ordering",
    ]
    verbose_plural = _with_files(module, models=_verbose_plural_models())
    assert _violations(checker.rule_14_model_basics, verbose_plural) == [
        "rule 14: demo: Widget.Meta.verbose_name_plural repeats Django's default",
    ]


def test_constraint_name_shape_and_length_controls() -> None:
    module = _golden_module()
    bad_shape = _with_files(
        module,
        models=_index_models("            models.Index(fields=['name'], name='idx_widget'),"),
    )
    assert _violations(checker.rule_25_constraint_names, bad_shape) == [
        "rule 25: demo: models.py:7 index 'idx_widget' must be qs_demo_<model>_<field>_idx",
    ]
    too_long = _with_files(
        module,
        models=_index_models(
            "            models.Index(fields=['name'], "
            "name='qs_demo_widget_some_very_long_field_name_idx'),"
        ),
    )
    assert any(
        "exceeds Django's 30-character limit" in violation
        for violation in _violations(checker.rule_25_constraint_names, too_long)
    )
    org_token = _with_files(
        module,
        models=_constraint_models(_unique_constraint("quickscale_demo_widget_org_unique")),
    )
    assert _violations(checker.rule_25_constraint_names, org_token) == [
        "rule 25: demo: models.py:7 constraint 'quickscale_demo_widget_org_unique' names the "
        "organization field as 'org'",
        "rule 25: demo: models.py:7 constraint 'quickscale_demo_widget_org_unique' purpose "
        "token 'org' names no constrained field",
    ]
    unique_inside = _with_files(
        module,
        models=_constraint_models(_unique_constraint("quickscale_demo_widget_unique_slug_unique")),
    )
    assert _violations(checker.rule_25_constraint_names, unique_inside) == [
        "rule 25: demo: models.py:7 constraint 'quickscale_demo_widget_unique_slug_unique' "
        "uses 'unique' outside the _unique suffix",
    ]
    name_too_long = _with_files(
        module,
        models=_constraint_models(
            _unique_constraint("quickscale_demo_widget_" + "a" * 60 + "_unique")
        ),
    )
    assert any(
        "exceeds PostgreSQL's 63-character limit" in violation
        for violation in _violations(checker.rule_25_constraint_names, name_too_long)
    )
