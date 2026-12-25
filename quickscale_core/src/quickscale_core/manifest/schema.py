"""Module Manifest Schema

Dataclasses for module manifest (module.yml) configuration.
Defines mutable vs immutable config options for modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

#: Root prefix that all manifest-declared managed-file output paths must
#: resolve under.  This is the single source of truth for the write
#: boundary enforced by the loader and assembler.
MANAGED_FILE_ROOT_PREFIX = "quickscale_managed/"

#: The ownership classes a generated-project contract step may declare.
#: ``managed`` is written by ``quickscale apply``/``update``,
#: ``region`` is refreshed inside a marker-paired region, ``manual`` is a
#: user-owned file the operator edits and verifies, ``package`` is a change
#: that reaches the project only through the effective lockstep pin state
#: (declared bounds, resolved lock, installed core/UI distributions), and
#: ``informational`` records a change with no generated-project
#: runtime behavior (tests, docs, CI pins, or lockfiles).
CONTRACT_STEP_CLASSES = frozenset(
    {"managed", "region", "manual", "package", "informational"}
)

#: The classes an apply/update run writes and records without the bulk
#: confirmation flag.  A project whose only unadopted steps are
#: these is not blocked: the deterministic write is the adoption.
MECHANICAL_CONTRACT_STEP_CLASSES = frozenset({"managed", "region"})

#: The kit compatibility contracts this QuickScale release supports.
#: A module declares exactly one as the manifest's top-level ``ui_contract``
#: field.  The value is an opaque ``vN`` identifier bumped only when the kit
#: removes or renames a component, variant, or tag argument; each release
#: supports exactly one contract, and a module declaring another fails
#: generation (design system § 8, decision 9).
CURRENT_UI_CONTRACT = "v1"
SUPPORTED_UI_CONTRACTS = frozenset({CURRENT_UI_CONTRACT})


@dataclass(frozen=True)
class ManagedFileDeclaration:
    """Declarative description of a single module-owned managed file.

    Managed files are generated artifacts that a module contributes to the
    generated project.  The declaration is intentionally minimal: a renderer
    identifier and a rooted output path.  Content generation is deferred to
    a later phase; this dataclass captures only the structural contract.

    Attributes:
        key: The YAML key identifying this managed file within the
            module's ``managed_files`` section.
        renderer: Renderer identifier (e.g. a template path or renderer
            name) that describes how the file content is produced.
        output_path: Destination path for the generated file, relative
            to the project root.  Must start with
            ``quickscale_managed/`` to enforce the write boundary.
    """

    key: str
    renderer: str
    output_path: str

    @property
    def is_within_managed_root(self) -> bool:
        """Return True when the output_path is under the managed root prefix."""
        return self.output_path.startswith(MANAGED_FILE_ROOT_PREFIX)


@dataclass
class ConfigOption:
    """Configuration option for a module"""

    name: str
    option_type: str  # boolean, string, integer, list
    default: Any = None
    django_setting: str | None = None  # Only for mutable options
    description: str = ""
    mutability: Literal["mutable", "immutable"] = "immutable"
    validation: dict[str, Any] = field(default_factory=dict)

    @property
    def is_mutable(self) -> bool:
        """Check if this option is mutable (can be changed after embed)"""
        return self.mutability == "mutable" and self.django_setting is not None


def parse_version_tuple(version_str: str) -> tuple[int, ...]:
    """Parse a dotted version string into a comparable integer tuple.

    Strips pre-release suffixes (e.g. ``"0.87.0-alpha"`` → ``"0.87.0"``)
    and maps each numeric component.  Returns ``(0,)`` for unparseable
    input so callers can fail safe (unknown < known) rather than raise.

    Example::

        >>> parse_version_tuple("0.87.0")
        (0, 87, 0)
        >>> parse_version_tuple(None)  # legacy / unknown
        (0,)
    """
    if not version_str or not isinstance(version_str, str):
        return (0,)
    try:
        core = version_str.split("-")[0]
        return tuple(int(p) for p in core.split("."))
    except ValueError, AttributeError:
        return (0,)


@dataclass
class ContractVintage:
    """Declares a module's contract-vintage step and adoption boundary.

    Every declared vintage carries an ``id`` — the loader refuses a
    shipped vintage without one; a generated project's embedded copy of an
    older release is the explicit exception — and the CLI credits the step
    while the project records its release-keyed version key or a legacy id
    that is unique across the declaration.  A project that has not credited
    it is behind the module's contract and follows ``manual_adoption_steps``
    before the module is fully supported.

    ``quickscale status`` compares each installed module's declared vintage
    against the project's recorded tokens and surfaces the gap.

    Attributes:
        minimum: The QuickScale release that introduced the contract.
            Projects behind the declared step are flagged with it so the
            operator can place the change in a release.
        manual_adoption_steps: Human-readable list of steps an existing
            project must follow to catch up to the module's current
            contract.  Empty when no specific manual action is required.
        id: The step's legacy id in the adopted-step namespace.  A declared
            vintage must carry one: the loader refuses a missing id (only an
            embedded historical copy may omit the key) and any present id
            that is not a non-empty string.  A reader credits the step by
            its release-keyed version key or by this id when the id is
            unique across the declaration.
        module: The module that declares this vintage, set only on the
            module entries the project-contract loader exposes from a
            split release file.  A manifest's own parsed vintage leaves
            it ``None``: the manifest is its own module context.
        version_key: The version-keyed identity
            ``<release>/<module>/<id>`` the loader derives for an
            exposed module entry.  Empty on a manifest-parsed vintage;
            readers derive it from the manifest's module context and
            release.
    """

    minimum: str
    manual_adoption_steps: list[str] = field(default_factory=list)
    id: str | None = None
    module: str | None = None
    version_key: str = ""


@dataclass(frozen=True)
class ContentCheckTarget:
    """One project file a manual adoption step's check verifies.

    A check declares one or more targets, and the step is satisfied only
    while every applicable target carries its declared change.  Exactly one
    of ``contains``, ``contains_any``, ``sha256``,
    ``logging_handlers_require_filter``, ``manifest_enabled_setting``,
    ``manifest_dependency``, ``python_ast_contains``, ``toml_dependency``,
    ``toml_lockstep_dependency``, ``package_call``, the
    ``managed_region``/``managed_region_contains`` pair and the
    ``yaml_path``/``yaml_equals`` pair
    is declared per target, so each target has one meaning and never passes
    on an ambiguous comparison.

    Attributes:
        path: Project-relative target, with ``{package}`` standing in for
            the generated project's Python package where needed.
        contains: Text the target must contain.  ``{package}`` is
            substituted from the project's Python package like the path.
        contains_any: Non-empty alternatives, at least one of which the
            target must contain.  This is the form for a change a project
            may already carry in an equivalent hand-written shape (for
            example a per-folder ``COPY`` line added by hand where the
            shipped template now copies the whole build output): every
            alternative is a complete accepted form, and a target carrying
            none of them still fails.  ``{package}`` is substituted in
            each alternative like ``contains``.
        sha256: Hex SHA-256 digest the target must match.
        logging_handlers_require_filter: Name of a logging filter every
            handler in every module-level ``LOGGING`` block of the target
            must list.  The target must be Python whose ``LOGGING`` value is
            a dict literal with a dict-literal ``handlers`` mapping; anything
            the check cannot prove, such as a reference to ``LOGGING``
            outside its assignment or a dict unpacking, fails closed.
        manifest_enabled_setting: The Django setting name the target
            manifest's effective ``enabled`` option must declare.  The target
            is parsed through the authoritative module-manifest loader, so
            comments, quoting and line endings do not affect the comparison
            and a differently named setting fails.
        manifest_dependency: Package name the target module manifest's
            ``dependencies`` list must declare.  The target is parsed through
            the authoritative module-manifest loader, so comments, quoting and
            line endings do not affect the comparison.
        python_ast_contains: Python source statements the target must contain,
            matched structurally through :mod:`ast` rather than as text.
            Comments and formatting cannot satisfy it; an import matches when
            the target imports every declared binding from the same module, and
            a list literal matches when its declared elements appear in order
            among the target's elements.  It proves source structure, not
            whether the matching statements execute or supply the effective
            runtime setting.
        toml_dependency: Package name the target TOML file's
            ``[tool.poetry.dependencies]`` table must declare with a non-empty
            string or table specification.  The target is parsed as TOML, so a
            comment cannot satisfy it.
        toml_lockstep_dependency: Package name the target TOML file must
            declare in ``[tool.poetry.dependencies]`` with a declared version
            range that overlaps the file's declared ``quickscale-core`` pin and
            admits a version at or after the step's ``minimum`` release.  Both
            dependencies must carry a usable declared version; a missing,
            malformed, disjoint or stale declaration fails closed.
        yaml_path: Dot-separated mapping path in a YAML target, such as
            ``services.backend.user``.  Declared with ``yaml_equals``; both
            fields are one check mode, so a commented-out or differently
            owned mapping entry cannot satisfy it.
        yaml_equals: The string the value at ``yaml_path`` must equal.
        package_call: The verified package call or kit tag the target must
            carry live, declared as ``<module>.<symbol>`` for the
            ``quickscale_core.runtime.settings`` or ``quickscale_ui.settings``
            facade, or as ``qs_ui.<tag>``.  A Python
            target passes only on a live call or binding of that named
            symbol; a template target passes only on a live tag invocation
            outside a template comment.
        managed_region: Title declared with ``managed_region_contains`` (one mode);
            markers ``# QuickScale <title> (managed)`` / ``# End QuickScale <title>``.
        managed_region_contains: Live body text; commented or outside-marker
            text fails, surrounding custom code passes; ``{package}`` substitutes.
        optional: A target a project is not required to carry, such as a
            user-owned page only fresh generations emit.  A present target is
            still checked; only its absence proves nothing to migrate.
    """

    path: str
    contains: str | None = None
    sha256: str | None = None
    logging_handlers_require_filter: str | None = None
    optional: bool = False
    manifest_enabled_setting: str | None = None
    manifest_dependency: str | None = None
    python_ast_contains: str | None = None
    toml_dependency: str | None = None
    toml_lockstep_dependency: str | None = None
    yaml_path: str | None = None
    yaml_equals: str | None = None
    # Declared after every pre-existing field: this type is exported
    # and constructed positionally by callers, so a new mode must never
    # rebind an established positional slot (a digest passed third must
    # stay the digest).
    contains_any: tuple[str, ...] | None = None
    package_call: str | None = None
    managed_region: str | None = None
    managed_region_contains: str | None = None


@dataclass(frozen=True)
class ContractContentCheck:
    """A verifiable content or hash check for a manual adoption step.

    A ``manual`` step names one or more user-owned generated files the
    operator edits; the check says how a later verifier can prove every named
    target carries the change.  A step is satisfied only while every
    applicable target verifies, so a check that spans a lane — the orgs
    tenant-isolation tests, Makefile target, CI job, and production settings —
    cannot pass on one file alone.

    Attributes:
        targets: The project files this check verifies, in declaration order.
            A check declares at least one target; the loader refuses an empty
            list.
        requires_modules: Installed modules that make the check applicable.
            Empty means every project is checked.  A check for a
            module-specific surface, such as the orgs tenant-isolation lane,
            names its module so a project that does not install it is not
            asked to carry it.  A module-scoped check is re-verified even
            after its step id is recorded, because a safety contract can be
            absent while the id is present.
    """

    targets: tuple[ContentCheckTarget, ...]
    requires_modules: tuple[str, ...] = ()


#: The restart policies Railway service settings accept.
RAILWAY_RESTART_POLICY_TYPES = frozenset({"ALWAYS", "NEVER", "ON_FAILURE"})


@dataclass(frozen=True)
class RailwayServiceSettings:
    """The generated project's Railway service-instance settings.

    Declared once in the packaged generated-project contract.  The generator
    renders these values into the generated project's
    ``.railway/railway.py`` Python IaC file, and ``quickscale deploy
    railway`` applies that file through ``railway config plan``/``apply``
    before it uploads, so the project contract is their single source and
    the retired ``railway.json`` template carries no copy.  The keys
    ``builder`` and ``dockerfilePath`` are deliberately absent: Railway
    detects the root Dockerfile.

    Attributes:
        start_command: The service's start command (``./start.sh``).
        pre_deploy_command: The pre-deploy command argv
            (``("./predeploy.sh",)``).
        healthcheck_path: The readiness path Railway gates promotion on
            (``/ready/``).
        healthcheck_timeout: The readiness timeout in seconds.
        restart_policy_type: One of :data:`RAILWAY_RESTART_POLICY_TYPES`.
        restart_policy_max_retries: The restart retry budget.
    """

    start_command: str
    pre_deploy_command: tuple[str, ...]
    healthcheck_path: str
    healthcheck_timeout: int
    restart_policy_type: str
    restart_policy_max_retries: int

    def api_input(self) -> dict[str, object]:
        """Return the settings under Railway's service-instance field names."""
        return {
            "startCommand": self.start_command,
            "preDeployCommand": list(self.pre_deploy_command),
            "healthcheckPath": self.healthcheck_path,
            "healthcheckTimeout": self.healthcheck_timeout,
            "restartPolicyType": self.restart_policy_type,
            "restartPolicyMaxRetries": self.restart_policy_max_retries,
        }


@dataclass
class ProjectContractStep:
    """One generated-project contract change and its adoption steps.

    Each template contract change is declared once at the project level,
    instead of copying adoption prose into each module manifest.

    The ownership class says how an existing project adopts the change: a
    ``managed`` file is rewritten by ``quickscale apply``/``update``,
    a ``region`` file is refreshed in its marker pair, a ``manual`` file is
    edited by the operator, a ``package`` step is proven by the project's
    effective lockstep pin state, and an
    ``informational`` step changes no generated-project runtime behavior.  A
    ``manual`` step always declares a check and adoption records it only after
    the target verifies.

    Attributes:
        id: Stable identifier for the change.
        minimum: Minimum ``project_contract`` version that satisfies the
            step.  A project below it is behind this step.
        title: One-line summary shown before the adoption steps.
        step_class: One of :data:`CONTRACT_STEP_CLASSES`.
        manual_adoption_steps: Human-readable steps an existing project
            follows to catch up.
        content_check: The verifiable check a ``manual`` step declares.
        package_minimum: For a ``package`` step, the minimum version that
            carries the change.  The step records with no confirmation flag
            only once the declared core/UI bounds, the resolved lock
            entries, and the installed distributions all agree at or above
            this release.
        supersedes: Earlier declared step ids this step replaces as active
            predicates.  The replaced steps keep their declarations and
            recorded ids stay readable; at or after the direct-upgrade floor
            they no longer appear behind, pend for recording, or re-verify.
        supersedes_version_keys: The resolved version keys of the steps in
            ``supersedes``, in the same order.  Each authored entry resolves
            first by exact version key, then by a legacy name unique across
            the declaration; the authored values in ``supersedes`` stay
            byte-identical for existing readers.
        order: The step's position in the declaration's loaded order.
            The inline legacy layout synthesizes it from file position and
            the split layout requires each step to declare it; consumers
            that render or record steps in order keep today's order under
            either layout.  ``None`` only on a directly constructed step
            the loader never parsed.
        version_key: The version-keyed identity ``<release>/<id>`` the
            loader derives from the step's release (its ``minimum``, which
            the split layout also requires to equal its file's release).
            Empty only on a directly constructed step.  Readers credit the
            step by this version key or by its legacy ``id`` when that id
            is unique across the declaration; displayed ids stay the legacy
            names, while writers record a new adoption's version key and
            preserve legacy alias tokens already in state by union.
        structured_evidence: Whether the step was declared under the
            structured-evidence contract.  The declaration index declares
            the contract's introduction release and the fixed set of
            grandfathered unmarked ids; a declared boundary refuses at
            assembly a step that is neither marked nor grandfathered,
            and a marked step refuses when no introduction is declared.
            Unmarked is the historical reading every existing
            declaration carries.
    """

    id: str
    minimum: str
    title: str
    step_class: str
    manual_adoption_steps: list[str] = field(default_factory=list)
    content_check: ContractContentCheck | None = None
    package_minimum: str | None = None
    supersedes: tuple[str, ...] = ()
    supersedes_version_keys: tuple[str, ...] = ()
    order: int | None = None
    version_key: str = ""
    # Declared last, after every pre-existing field (see ContentCheckTarget
    # for the positional-construction rule this preserves).
    structured_evidence: bool = False


@dataclass
class ProjectContractVintage:
    """The generated-project contract vintage declaration.

    Declares each template contract change once, with its adoption steps.
    Loaded from the packaged declaration index ``data/project_contract.yml``
    and its ``data/contract_steps/<release>.yml`` release files.

    Attributes:
        steps: Ordered declared contract steps.
        railway: The Railway service-instance settings the generator
            renders into ``.railway/railway.py``, or ``None`` for a
            declaration that predates the typed block.  The generator and
            the deploy refuse a declaration without it.
        direct_upgrade_floor: The oldest recorded ``project_contract``
            version a project may carry into a direct upgrade with the
            running release, or ``None`` for a declaration that predates
            the floor.  A project recorded below it must first reach the
            floor's baseline through the documented intermediate path;
            steps whose ``minimum`` is below it are retired as active
            predicates for a project at or after it, while their
            declarations stay in ``steps`` so recorded history remains
            readable.
        module_vintages: Module contract-vintage entries exposed from a
            split declaration's release files, sorted by (release,
            module).  They keep their manifest semantics under their
            module tag and never become project steps; empty for the
            inline legacy layout, where each module manifest's own
            ``contract_vintage`` block stays the module-vintage source.
            A shipped manifest load synthesizes its ``contract_vintage``
            from the entry for its module, so the exposed entries are the
            shipped modules' vintage source.
        structured_evidence_since: The release that introduced the
            structured-evidence contract marker, or ``None`` for a
            declaration that predates it.  Its presence activates the
            assembly boundary below; with no introduction declared an
            unmarked declaration loads unchanged and a marked step
            refuses at assembly.
        structured_evidence_grandfathered_ids: The fixed set of
            then-existing unmarked step ids the introduction grandfathered,
            as declared in the index.  A declared boundary refuses an assembled
            step that is neither marked nor in this set, and a set entry
            naming no assembled step or a marked step.
    """

    steps: list[ProjectContractStep] = field(default_factory=list)
    railway: RailwayServiceSettings | None = None
    direct_upgrade_floor: str | None = None
    module_vintages: tuple[ContractVintage, ...] = ()
    structured_evidence_since: str | None = None
    structured_evidence_grandfathered_ids: tuple[str, ...] = ()


@dataclass
class ModuleOperations:
    """A module's own operations text.

    Populated from the top-level ``operations`` section: the module names the
    operator-facing section (``title``), authors its Markdown body (``text``),
    and declares the module-owned values the text references (``values``,
    keyed by the ``{name}`` token the text uses).  The generated project's
    managed ``quickscale-operations.md`` page renders these sections, and the
    user-owned ``OPERATIONS.md`` links that page once, so the module owns its
    operations contract and a module release changes no user-owned file.

    The ``text`` may also reference a declared option's resolved value or a
    core contract token (see
    ``quickscale_core.contracts.module_options.ADOPTION_STEP_TOKENS``); both
    resolve when the page renders.

    Attributes:
        title: The section heading rendered on the managed page.
        text: The module-owned Markdown body.
        values: Module-owned values keyed by token name; the text references
            each as ``{name}``.  A value is a string, or a tuple of strings
            for a declared group (rendered comma-separated, each entry
            guarded as its own module-owned value).
    """

    title: str
    text: str
    values: dict[str, str | tuple[str, ...]] = field(default_factory=dict)


@dataclass
class FrontendResources:
    """A retired module frontend resource contract, retained for compatibility.

    Populated from the top-level ``frontend_resources`` section.  ``paths``
    maps a resource name (``stats``) to that resource's module-relative API
    subpath (``stats/``), and ``payload_types`` maps a response type name
    (``CrmStats``) to its fields and TypeScript types (``contacts: number``).

    The retired SPA's managed ``frontend/src/quickscaleSeam.hooks.ts`` once
    rendered these declarations; the SPA is retired and the file is no longer
    emitted, so no current code consumes the section.  The field remains in the
    schema, with these validation rules, until the naming release removes it.

    Attributes:
        paths: Resource name -> module-relative API subpath, in declaration
            order.
        payload_types: Type name -> ordered field name/type pairs, or a
            union expression string, in declaration order.  A field type is a
            scalar (``string``, ``number``, ``boolean``), a declared type
            name, an array of either (``OrgSummary[]``), or a nullable form
            (``string | null``).
    """

    paths: dict[str, str] = field(default_factory=dict)
    payload_types: dict[str, dict[str, str] | str] = field(default_factory=dict)


@dataclass(frozen=True)
class IslandDeclaration:
    """One custom-element island a module declares.

    Declared in the top-level ``islands`` list: ``tag`` is the custom-element
    name the module defines (``qs-<module>-<purpose>``) and ``entry`` is the
    module-relative file that registers it.  The declaration is the manifest's
    source for the island's Vite entry, and ``quickscale check`` proves the
    entry resolves inside the installed module and that the tag is unique
    across installed modules.  The manifest carries no per-island options:
    props travel on the element's ``data-qs-props`` attribute and each tag owns
    one entry file.

    Attributes:
        tag: The custom-element name, lowercase ASCII with a hyphen and
            prefixed by the manifest's own module stem.
        entry: The module-relative file that defines and registers the
            element, for example ``islands/plan_picker.tsx``.  Its existence
            is checked against the installed module, never at load time, so an
            embedded historical copy stays readable.
    """

    tag: str
    entry: str


@dataclass(frozen=True)
class MakeTarget:
    """One generated-project ``make`` target a module declares.

    The generated ``Makefile`` carries a managed region in which every
    installed module's targets render under their declared name and help
    text, so a module release changes no user-owned ``Makefile`` line and a
    new module adds a target with no core edit.

    Attributes:
        name: The make target name (``check-tenant-isolation``).  A name
            colliding with a core target or another module's target fails
            at load or generation.
        help: The one-line help text rendered after ``##``.
        recipe: Ordered shell lines, each rendered with a leading tab; a
            line is one shell invocation.
    """

    name: str
    help: str
    recipe: tuple[str, ...]


@dataclass
class ProjectBlocks:
    """A module's generated-project blocks outside its Django package.

    Populated from the top-level ``project_blocks`` section.  Most fields are
    a contribution the generated project's user-owned root files carry inside
    one managed region, so a module owns the behavior and core names no
    module:

    * ``ci_steps`` renders inside the test job's ``steps`` in
      ``.github/workflows/ci.yml``;
    * ``ci_jobs`` renders inside the workflow's ``jobs`` mapping;
    * ``make_targets`` and ``make_test_env`` render inside the generated
      ``Makefile``;
    * ``compose_env`` names options whose resolved environment-variable names
      pass through the backend service environment in ``docker-compose.yml``.

    ``serving_strip_env`` is the one field with no managed region: it names
    the privileged environment variables the generated ``start.sh`` removes
    before any Django import, so the module manifest is the one home of a
    serving-strip name.

    Text blocks may carry the project-context tokens
    ``{package_name}``, ``{postgres_version}``,
    ``{postgres_patch_version}``, ``{python_patch_version}``, and
    ``{django_ci_version}``; an unknown token fails generation.
    """

    ci_steps: str | None = None
    ci_jobs: str | None = None
    make_targets: tuple[MakeTarget, ...] = ()
    make_test_env: dict[str, str] = field(default_factory=dict)
    compose_env: tuple[str, ...] = ()
    ci_test_env: dict[str, str] = field(default_factory=dict)
    serving_strip_env: tuple[str, ...] = ()


@dataclass
class ModuleManifest:
    """Complete module manifest from module.yml"""

    name: str
    version: str
    description: str = ""
    ui_contract: str | None = None
    """The kit compatibility contract this module renders against.

    Declared as the top-level ``ui_contract: v1`` in ``module.yml``.  A shipped
    manifest must declare a supported value (:data:`SUPPORTED_UI_CONTRACTS`);
    generation refuses one that is missing or unsupported, because a module's
    templates may use only the kit contract the embedding release supports.
    ``None`` marks a manifest authored before the field or an embedded
    historical copy, which stays readable for status and upgrade."""
    mutable_options: dict[str, ConfigOption] = field(default_factory=dict)
    immutable_options: dict[str, ConfigOption] = field(default_factory=dict)
    required_modules: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    managed_files: dict[str, ManagedFileDeclaration] = field(default_factory=dict)

    operations: ModuleOperations | None = None
    """The module's operations declaration, or ``None`` when absent.

    The generated project's managed ``quickscale-operations.md`` page renders
    it; see :class:`ModuleOperations`."""

    frontend_resources: FrontendResources | None = None
    """The module's retired frontend resource contract, or ``None`` when absent.

    Retained for compatibility until the naming release removes it; see
    :class:`FrontendResources`."""

    islands: tuple[IslandDeclaration, ...] = ()
    """The module's declared custom-element islands.

    Empty when the manifest declares none.  Each declaration is the
    manifest's source for one Vite entry, and ``quickscale check`` proves each
    entry resolves inside the installed module and each tag is unique across
    modules; see :class:`IslandDeclaration`."""

    project_blocks: ProjectBlocks | None = None
    """The module's declared generated-project blocks, or ``None`` when absent.

    The generated Makefile, CI workflow, and Compose file carry one managed
    region per block; see :class:`ProjectBlocks`."""

    ci_env: dict[str, str] = field(default_factory=dict)
    """Non-live CI environment placeholders keyed by declaring option name.

    Populated from the top-level ``ci_env`` section: each key names a
    declared string option whose resolved value is the environment-variable
    name the module's startup check reads, and the value is the placeholder
    CI sets under that name.  The generated project's managed
    ``.github/quickscale-ci-env`` renders from these declarations, so the
    module owns its CI credential contract and a module release changes no
    user-owned file.
    """

    # ------------------------------------------------------------------ #
    # Derivation metadata
    #
    # These optional fields carry the derivation/validation rules that
    # instruct the resolver how to normalise, validate, project settings,
    # and wire the module from declarative ``module.yml`` data.  They are
    # populated when the loader encounters a ``derivation`` section in the
    # manifest YAML.  Existing ``module.yml`` files without a derivation
    # section leave these fields as their default empty values.
    # ------------------------------------------------------------------ #
    derivation_rules: list[dict[str, Any]] = field(default_factory=list)
    """Retained derivation metadata field; the loader refuses top-level
    ``normalization_rules`` authoring, so a loaded manifest leaves this empty."""
    validation_rules: list[dict[str, Any]] = field(default_factory=list)
    """Retained derivation metadata field; the loader refuses manifest
    ``validation_rules`` authoring, so a loaded manifest leaves this empty."""
    legacy_aliases: list[dict[str, Any]] = field(default_factory=list)
    """Retained derivation metadata field; the loader refuses manifest alias
    authoring (rule 6), so a loaded manifest leaves this empty."""
    derived_settings: list[dict[str, Any]] = field(default_factory=list)
    """Derived Django settings declared in the manifest derivation section."""
    wiring_projections: list[dict[str, Any]] = field(default_factory=list)
    """Wiring projections declared in the manifest derivation section."""
    option_derivations: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Per-option derivation metadata keyed by option name. Each value is a
    raw dict with optional ``normalization_rules``, ``derived_settings``, and
    ``wiring_projections`` sub-lists; the loader refuses a ``validation_rules``
    or ``legacy_aliases`` declaration.  Populated from the
    ``derivation.option_derivations`` section in the manifest YAML."""

    retired_options: dict[str, str] = field(default_factory=dict)
    """Retired option keys mapped to the message naming their removal.

    Populated when the loader encounters a top-level ``retired_options``
    section.  The option-validation engine reports every supplied retired
    key with its declared message, and ``sanitize_module_options`` refuses
    them on the config and state paths, so ``module.yml`` is the single home
    of a retired key's refusal."""

    retired_settings: dict[str, str] = field(default_factory=dict)
    """Retired Django setting names mapped to the message naming their replacement.

    Populated when the loader encounters a top-level ``retired_settings``
    section.  The generic startup settings check reads the map from the
    module's shipped manifest and refuses every retired name the project's
    settings still define, so ``module.yml`` is the single home of a retired
    setting's refusal."""

    throttle_scopes: dict[str, str] = field(default_factory=dict)
    """Declared DRF throttle scopes mapped to the option carrying their rate.

    Populated when the loader encounters a top-level ``throttle_scopes``
    section: each key is a ``quickscale_<module>_<purpose>`` DRF scope
    (Module Conventions rules 2 and 32) and each value names a declared
    string option whose resolved value is that scope's rate (rule 1's
    ``_RATE_LIMIT`` option).  The resolver projects the resolved rates into
    ``ModuleWiringSpec.throttle_scopes``, so no adapter writes the rate
    map and ``module.yml`` is the single home of a module's throttle
    scopes."""

    # ------------------------------------------------------------------ #
    # Contract-vintage metadata
    #
    # This optional field carries the module's contract-vintage step —
    # its id, minimum, and the manual-adoption steps an existing project
    # must follow when its generation contract predates the module's
    # current vintage.  Populated from the manifest's own
    # ``contract_vintage`` section when present (a shipped section must
    # carry a non-empty ``id`` — the loader refuses a missing one unless
    # the read is the explicit embedded-historical-copy opt-out, and
    # refuses any present id that is null, empty, or not a string);
    # otherwise a strict shipped read synthesizes it from the module's
    # release-file entry when one exists (a module with no entry keeps
    # ``None``), and an embedded historical copy without a section keeps
    # ``None`` as well.
    # ------------------------------------------------------------------ #
    contract_vintage: ContractVintage | None = None
    """Optional contract-vintage declaration for this module.
    ``None`` when the module has not declared a vintage boundary; a
    shipped section must carry a non-empty id.  A shipped manifest
    without a section synthesizes it from the module's release-file
    entry when one exists (a module with no entry stays ``None``); an
    embedded historical copy without one stays ``None``."""

    # ------------------------------------------------------------------ #
    # Readiness / lifecycle metadata
    # ------------------------------------------------------------------ #
    ready: bool = True
    """Whether the module is considered publicly ready.  Modules discovered
    from a valid ``module.yml`` default to ``True``."""

    def get_option(self, option_name: str) -> ConfigOption | None:
        """Get a config option by name from either mutable or immutable"""
        if option_name in self.mutable_options:
            return self.mutable_options[option_name]
        if option_name in self.immutable_options:
            return self.immutable_options[option_name]
        return None

    def is_option_mutable(self, option_name: str) -> bool:
        """Check if a specific option is mutable"""
        return option_name in self.mutable_options

    def get_all_options(self) -> dict[str, ConfigOption]:
        """Get all config options (mutable and immutable)"""
        return {**self.mutable_options, **self.immutable_options}

    def get_defaults(self) -> dict[str, Any]:
        """Get default values for all options"""
        defaults = {}
        for name, option in self.mutable_options.items():
            defaults[name] = option.default
        for name, option in self.immutable_options.items():
            defaults[name] = option.default
        return defaults

    def get_django_settings_mapping(self) -> dict[str, str]:
        """Get mapping from option names to Django settings keys (mutable only)"""
        mapping = {}
        for name, option in self.mutable_options.items():
            if option.django_setting:
                mapping[name] = option.django_setting
        return mapping
