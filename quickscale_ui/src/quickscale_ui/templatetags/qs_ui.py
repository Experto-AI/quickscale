"""The ``qs_ui`` template tag library.

Every component is rendered through a tag, never by writing the component
classes in a module template.  Tags validate variant and size names and fail
loudly, so a typo is a template error instead of an unstyled control.

The library covers the kit v1 component set: button, badge, card, alert,
input, select, textarea, checkbox, radio, pagination, header, footer and the
flash-message region; the interactive widgets (dialog, dropdown, tabs, toast);
and the app set (table, empty state, loading indicator, avatar, breadcrumb).
It also inlines the vendored Lucide icon set through ``{% qs_icon %}``, renders
the document head through ``{% qs_head %}``, applies the page classification
policy through ``{% qs_page_metadata %}``, the kit-owned page-shell wiring
through ``{% qs_shell_head %}``, ``{% qs_shell_scripts %}`` and
``{% qs_shell_banner %}``, the installed modules' public JSON config blocks
through ``{% qs_public_config %}``, and the dark-mode toggle through
``{% qs_theme_toggle %}``.
Widgets express state through Radix's attributes (``data-state``,
``aria-selected``, …); their keyboard behavior lives in the kit's Alpine
components.

This module stays the public library: ``{% load qs_ui %}`` and every existing
tag, filter and signature keep working, while the tags themselves live in private
sibling modules so no source file exceeds the quality gate's large-file limit.
"""

from __future__ import annotations

from quickscale_ui.templatetags._app import (
    qs_avatar as qs_avatar,
    qs_breadcrumb as qs_breadcrumb,
    qs_breadcrumb_link as qs_breadcrumb_link,
    qs_breadcrumb_page as qs_breadcrumb_page,
    qs_breadcrumb_separator as qs_breadcrumb_separator,
    qs_empty as qs_empty,
    qs_empty_actions as qs_empty_actions,
    qs_empty_description as qs_empty_description,
    qs_empty_icon as qs_empty_icon,
    qs_empty_title as qs_empty_title,
    qs_loading as qs_loading,
    qs_messages as qs_messages,
    qs_table as qs_table,
    qs_table_body as qs_table_body,
    qs_table_cell as qs_table_cell,
    qs_table_footer as qs_table_footer,
    qs_table_head as qs_table_head,
    qs_table_header as qs_table_header,
    qs_table_row as qs_table_row,
    serialize_messages as serialize_messages,
)
from quickscale_ui.templatetags._controls import (
    qs_alert as qs_alert,
    qs_alert_description as qs_alert_description,
    qs_alert_title as qs_alert_title,
    qs_badge as qs_badge,
    qs_button as qs_button,
    qs_card as qs_card,
    qs_card_content as qs_card_content,
    qs_card_description as qs_card_description,
    qs_card_footer as qs_card_footer,
    qs_card_header as qs_card_header,
    qs_card_title as qs_card_title,
    qs_checkbox as qs_checkbox,
    qs_input as qs_input,
    qs_label as qs_label,
    qs_pagination as qs_pagination,
    qs_pagination_ellipsis as qs_pagination_ellipsis,
    qs_pagination_link as qs_pagination_link,
    qs_radio as qs_radio,
    qs_radio_group as qs_radio_group,
    qs_select as qs_select,
    qs_textarea as qs_textarea,
)
from quickscale_ui.templatetags._core import (
    ALERT_ROLES as ALERT_ROLES,
    ALERT_VARIANTS as ALERT_VARIANTS,
    BADGE_VARIANTS as BADGE_VARIANTS,
    BUTTON_MODIFIERS as BUTTON_MODIFIERS,
    BUTTON_SIZES as BUTTON_SIZES,
    BUTTON_TYPES as BUTTON_TYPES,
    BUTTON_VARIANTS as BUTTON_VARIANTS,
    COMPONENT_CONTRACTS as COMPONENT_CONTRACTS,
    ComponentContract as ComponentContract,
    DROPDOWN_ALIGNMENTS as DROPDOWN_ALIGNMENTS,
    INPUT_TYPES as INPUT_TYPES,
    TABLE_SCOPES as TABLE_SCOPES,
    TOAST_ROLES as TOAST_ROLES,
    configured_extra_variants as configured_extra_variants,
    extra_variants as extra_variants,
    register as register,
)
from quickscale_ui.templatetags._head import (
    ICON_DIR as ICON_DIR,
    qs_head as qs_head,
    qs_icon as qs_icon,
    vendored_icons as vendored_icons,
)
from quickscale_ui.templatetags._islands import qs_island as qs_island
from quickscale_ui.templatetags._layout import (
    qs_dialog as qs_dialog,
    qs_dialog_body as qs_dialog_body,
    qs_dialog_footer as qs_dialog_footer,
    qs_dropdown as qs_dropdown,
    qs_dropdown_item as qs_dropdown_item,
    qs_footer as qs_footer,
    qs_header as qs_header,
    qs_header_actions as qs_header_actions,
    qs_header_brand as qs_header_brand,
    qs_header_link as qs_header_link,
    qs_header_nav as qs_header_nav,
    qs_main as qs_main,
    qs_tabs as qs_tabs,
    qs_tabs_content as qs_tabs_content,
    qs_tabs_list as qs_tabs_list,
    qs_tabs_trigger as qs_tabs_trigger,
    qs_toast as qs_toast,
    qs_toast_region as qs_toast_region,
)
from quickscale_ui.templatetags._shell import (
    qs_page_metadata as qs_page_metadata,
    qs_public_config as qs_public_config,
    qs_shell_banner as qs_shell_banner,
    qs_shell_head as qs_shell_head,
    qs_shell_scripts as qs_shell_scripts,
)
from quickscale_ui.templatetags._theme import qs_theme_toggle as qs_theme_toggle
