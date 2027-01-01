"""Tests of the config flow."""

import pytest
from eiscp import eISCP
from eiscp.core import parse_info

from custom_components.onkyo.config_flow import ReceiverUnknown, _probe_receiver


def test_probe_rejects_malformed_answer(monkeypatch) -> None:
    """A UDP answer that is not eISCP is an unknown receiver, not a crash."""
    monkeypatch.setattr(eISCP, "info", property(lambda _: parse_info(b"garbage")))
    with pytest.raises(ReceiverUnknown):
        _probe_receiver("receiver.invalid")
