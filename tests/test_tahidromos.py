from reelsfast_cli.recorder.plugins import tahidromos as t


def test_mailbox_for_local_vs_captured(monkeypatch):
    monkeypatch.setenv("TAHIDROMOS_DOMAIN", "tahidromos.test")
    assert t.mailbox_for("a@tahidromos.test") == "a@tahidromos.test"
    assert t.mailbox_for("someone@example.com") == "captured"


def test_poll_skips_snapshot_and_other_recipients(monkeypatch):
    monkeypatch.setenv("TAHIDROMOS_URL", "http://mail.local")
    msgs = {"messages": [
        {"uid": "1", "to": ["me@example.com"], "links": ["http://app/api/auth/callback/email?token=OLD"]},
        {"uid": "2", "to": ["other@example.com"], "links": ["http://app/api/auth/callback/email?token=OTHER"]},
        {"uid": "3", "to": ["me@example.com"], "links": ["http://app/x", "http://app/api/auth/callback/email?token=NEW&amp;e=1"]},
    ]}
    monkeypatch.setattr(t, "_get", lambda url: msgs)
    before = {"captured:1"}
    assert t.poll_magic_link("me@example.com", before, timeout_s=1) == "http://app/api/auth/callback/email?token=NEW&e=1"


def test_snapshot_lists_existing(monkeypatch):
    monkeypatch.setenv("TAHIDROMOS_URL", "http://mail.local")
    monkeypatch.setattr(t, "_get", lambda url: {"messages": [{"uid": "7"}]})
    assert t.snapshot("me@example.com") == {"captured:7"}
