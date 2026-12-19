"""Shared fixtures for synthetic counter tests."""


def activity_v2(*, periodic_changes=0, write_evictions=0, load_delay_x4=0,
                overlapped_divides=0, bounded_hops=0):
    """Return the version and extra fields to add to a v1 activity sample."""
    return dict(version=2, periodic_changes=periodic_changes, write_evictions=write_evictions,
                load_delay_x4=load_delay_x4, overlapped_divides=overlapped_divides, bounded_hops=bounded_hops)
