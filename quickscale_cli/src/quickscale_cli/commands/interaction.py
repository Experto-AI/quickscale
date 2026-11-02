"""Shared non-interactive mode and cancellation contract for CLI commands.

Every prompt reached by ``plan``, ``apply``, ``update`` and ``remove`` goes
through this module so that one flag (``--yes`` / ``--non-interactive``) and
one cancellation path cover the whole automation surface.  Non-interactive
mode never guesses: it returns each prompt's declared default, so a new prompt
with a default cannot change an unattended run, and a prompt without a default
is a code defect the CLI tests refuse.

Exit codes follow Click's mapping and are the CLI's stable contract:

* ``EXIT_SUCCESS`` (0) - the command completed.
* ``EXIT_ABORTED`` (1) - the operator cancelled a prompt, or the command failed
  (``click.Abort`` and ``click.ClickException`` both map here).
* ``EXIT_USAGE`` (2) - the invocation itself was invalid.

A cancellation is never reported as success: the shared helper raises
``click.Abort`` after printing one cancellation message.
"""

from __future__ import annotations

from typing import NoReturn

import click

EXIT_SUCCESS = 0
EXIT_ABORTED = 1
EXIT_USAGE = 2

CANCELLED_MESSAGE = "❌ Cancelled"


class NoChangesRequired(click.Abort):
    """Stop apply without error: desired and applied state already match.

    It subclasses ``click.Abort`` so callers that only need the control-flow
    stop keep working; the ``apply`` call sites translate it to the success
    exit code.
    """


#: One option object shared by every command that owns prompts.  The explicit
#: parameter name keeps the Click callback keyword stable across commands.
non_interactive_option = click.option(
    "--yes",
    "--non-interactive",
    "-y",
    "non_interactive",
    is_flag=True,
    help=(
        "Run without prompting: accept each prompt's declared default. "
        "Removal still requires --force."
    ),
)


def confirm(
    prompt: str,
    *,
    default: bool,
    non_interactive: bool = False,
) -> bool:
    """Return the operator's answer, or the declared default without asking."""
    if non_interactive:
        return default
    return click.confirm(prompt, default=default)


def prompt_value(
    prompt: str,
    *,
    default: str,
    non_interactive: bool = False,
    show_default: bool = True,
) -> str:
    """Return the entered value, or the declared default without asking."""
    if non_interactive:
        return default
    return str(click.prompt(prompt, default=default, show_default=show_default))


def cancelled(message: str = CANCELLED_MESSAGE) -> NoReturn:
    """Print one cancellation message and exit through Click's abort path."""
    click.echo(message)
    raise click.Abort()


def exit_success() -> NoReturn:
    """Stop the command with the success code (an idempotent no-op)."""
    raise click.exceptions.Exit(EXIT_SUCCESS)


def confirm_or_cancel(
    prompt: str,
    *,
    default: bool,
    non_interactive: bool = False,
    cancelled_message: str = CANCELLED_MESSAGE,
) -> None:
    """Confirm a proceed gate; a declined answer uses the shared cancellation."""
    if not confirm(prompt, default=default, non_interactive=non_interactive):
        cancelled(cancelled_message)
