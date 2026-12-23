"""thebell's login page calls its local cert agent (127.0.0.1:9999) from the
browser, and Chromium gates that behind a 차단/허용 bar automation can't click.

The grant itself was verified on Edge 159 by whether the request to the agent
went through — not by the permission state, which reads "granted" even for the
wrong name. These tests pin down the wiring and the two traps that broke an
earlier version: the wrong permission name, and a CDP call that denies every
permission it doesn't list.
"""
from app.services import browser as b


class _Driver:
    """Fake CDP that knows a given set of permission names, like a real build."""
    def __init__(self, known=("loopbackNetwork", "localNetwork", "localNetworkAccess",
                              "notifications"), fail_cdp=False, script=None):
        self.known = set(known)
        self.calls = []
        self.fail_cdp = fail_cdp
        self._script = script

    def execute_cdp_cmd(self, cmd, params):
        if self.fail_cdp:
            raise RuntimeError("CDP unavailable")
        unknown = [n for n in params["permissions"] if n not in self.known]
        if unknown:   # Chromium rejects the whole call over one unknown name
            raise RuntimeError(f"Unknown permission type: {unknown[0]}")
        self.calls.append((cmd, params))
        return {}

    def execute_script(self, *_a, **_k):
        if isinstance(self._script, Exception):
            raise self._script
        return self._script

    def final_grant(self, origin):
        """CDP grants replace one another, so only the last per origin counts."""
        return [p["permissions"] for _, p in self.calls if p["origin"] == origin][-1]


def test_loopback_is_granted_for_every_thebell_origin():
    d = _Driver()
    assert b.grant_thebell_permissions(d) is True
    for origin in b.THEBELL_ORIGINS:
        assert "loopbackNetwork" in d.final_grant(origin)


def test_final_grant_carries_every_accepted_name_at_once():
    # Each call denies whatever it omits; a later single-name call would undo
    # the earlier ones. The last call must hold the whole accepted set.
    d = _Driver()
    b.grant_thebell_permissions(d)
    for origin in b.THEBELL_ORIGINS:
        assert set(d.final_grant(origin)) == {"loopbackNetwork", "localNetwork", "localNetworkAccess"}


def test_current_build_needs_one_call_per_origin():
    # Probing name by name briefly denies the others; only do it when the
    # combined call is rejected.
    d = _Driver()
    b.grant_thebell_permissions(d)
    assert len(d.calls) == len(b.THEBELL_ORIGINS)


def test_older_build_without_loopback_still_gets_what_it_knows():
    # One unknown name must not sink the whole grant.
    d = _Driver(known=("localNetworkAccess",))
    assert b.grant_thebell_permissions(d) is True
    for origin in b.THEBELL_ORIGINS:
        assert d.final_grant(origin) == ["localNetworkAccess"]


def test_notifications_are_no_longer_requested():
    d = _Driver()
    b.grant_thebell_permissions(d)
    assert all("notifications" not in p["permissions"] for _, p in d.calls)


def test_grant_targets_only_thebell():
    d = _Driver()
    b.grant_thebell_permissions(d)
    for _, params in d.calls:
        assert "thebell.co.kr" in params["origin"]


def test_grant_failure_is_reported_not_raised():
    # Login must still be reachable by hand when CDP isn't available.
    assert b.grant_thebell_permissions(_Driver(fail_cdp=True)) is False


def test_prefs_allow_thebell_only_never_profile_wide():
    # A profile-wide allow would let any origin in the profile — ad frames
    # included — reach the agent, which hands its key to anyone.
    prefs = b._LOCAL_ACCESS_PREFS
    for key, value in prefs.items():
        if key.startswith("profile.content_settings.exceptions."):
            assert value and all("thebell.co.kr" in pattern for pattern in value)
            assert all(v == {"setting": 1} for v in value.values())
        elif key.startswith("profile.default_content_setting_values."):
            assert value == 3, f"{key} must be 'ask', not allow"
    assert "profile.content_settings.exceptions.loopback_network" in prefs


def test_leftover_profile_wide_allow_is_reset_to_ask():
    # An earlier build persisted local_network_access=1 into the profile.
    assert b._LOCAL_ACCESS_PREFS[
        "profile.default_content_setting_values.local_network_access"] == 3


def test_permission_probe_reads_what_the_page_asked_for():
    assert b.permission_requests(_Driver(script=["notifications"])) == ["notifications"]


def test_permission_probe_tolerates_a_page_without_the_probe():
    assert b.permission_requests(_Driver(script=None)) == []
    assert b.permission_requests(_Driver(script=RuntimeError("no window"))) == []


def test_probe_script_records_notification_requests():
    # The injected script has to hook the call the site actually makes.
    assert "Notification.requestPermission" in b._PERMISSION_PROBE_JS
    assert "__permAsks" in b._PERMISSION_PROBE_JS
