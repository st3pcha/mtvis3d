import pytest

from mtvis.callbacks.analysis_callbacks import auto_build_action

SHOWN = {"shown": "drawn", "stale": False}
STALE = {"shown": "drawn", "stale": True}
AUTO = {"shown": "auto", "stale": False}


def _action(build_state=None, **changes):
    kwargs = {
        "button": False,
        "profile_changed": False,
        "data_changed": False,
        "tick_changed": False,
        "has_data": True,
        "has_drawn_profile": True,
        "auto_build": True,
        "build_state": build_state,
    }
    kwargs.update(changes)
    return auto_build_action(**kwargs)


@pytest.mark.parametrize(
    ("build_state", "changes", "expected"),
    [
        # Needed data removed: cleared, whatever else happens.
        (SHOWN, {"has_data": False, "button": True}, "clear"),
        (SHOWN, {"has_data": False, "data_changed": True}, "clear"),
        # No drawn profile: hint; the button builds the automatic profile.
        (SHOWN, {"has_drawn_profile": False, "profile_changed": True}, "hint"),
        (None, {"has_drawn_profile": False}, "hint"),
        (None, {"has_drawn_profile": False, "button": True}, "build"),
        # The automatic figure follows settings and data, not a profile change.
        (AUTO, {"has_drawn_profile": False}, "build"),
        (AUTO, {"has_drawn_profile": False, "data_changed": True}, "build"),
        (AUTO, {"has_drawn_profile": False, "profile_changed": True}, "hint"),
        # Profile drawn/changed or data replaced: tick on -> build, off -> note.
        (None, {"profile_changed": True}, "build"),
        (SHOWN, {"data_changed": True}, "build"),
        (SHOWN, {"profile_changed": True, "auto_build": False}, "stale"),
        (None, {"data_changed": True, "auto_build": False}, "stale"),
        # Tick switched on rebuilds only a stale figure; switched off keeps it.
        (STALE, {"tick_changed": True}, "build"),
        (SHOWN, {"tick_changed": True}, "keep"),
        (STALE, {"tick_changed": True, "auto_build": False}, "keep"),
        # Display settings redraw a shown figure only.
        (SHOWN, {}, "build"),
        (STALE, {"auto_build": False}, "build"),
        (None, {}, "keep"),
        (SHOWN, {"button": True, "auto_build": False}, "build"),
    ],
)
def test_auto_build_action(build_state, changes, expected):
    assert _action(build_state, **changes) == expected
