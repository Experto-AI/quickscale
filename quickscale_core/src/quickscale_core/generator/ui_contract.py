"""Validate selected modules' kit compatibility contracts before generation.

SA389: a selected module's templates may use only the kit contract the
embedding release supports, so generation refuses a manifest that declares no
``ui_contract`` or names one this release does not support.  The check lives
here rather than in :mod:`quickscale_core.generator.generator` because the
generator module is held under the repository's large-file ceiling; the
generator imports this module lazily inside its generation path so the
emission-mapping path stays free of the manifest/resolver package.
"""

from __future__ import annotations

from collections.abc import Iterable

from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.manifest.loader import require_ui_contract


def validate_selected_module_ui_contracts(
    module_names: Iterable[str] | None,
) -> None:
    """Refuse generation for a selected module without a supported contract.

    Args:
        module_names: The modules the caller selected, or ``None`` for the
            legacy no-selection call, which contributes nothing here.

    Raises:
        ManifestError: If a selected module's manifest is missing, malformed,
            declares no ``ui_contract``, or declares an unsupported one.
    """
    for module_name in dict.fromkeys(module_names or ()):
        manifest = load_module_manifest_with_fallback(module_name)
        require_ui_contract(manifest, module_name)
