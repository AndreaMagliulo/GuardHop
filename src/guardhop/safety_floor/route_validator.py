"""Pure rule enforcement; this module never trusts router overrides."""

from guardhop.core.models import GuardName


def enforce_required_guards(
    proposed: set[GuardName], required: set[GuardName]
) -> set[GuardName]:
    """Extend the proposal by mandatory guards; used by robust simulation only."""
    return proposed | required
