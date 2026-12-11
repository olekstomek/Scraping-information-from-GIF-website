"""The test suite itself must never reach the real GIF website (see conftest.no_real_network)."""

import socket

import pytest
import requests


def test_dns_lookup_of_external_host_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="DNS lookup"):
        socket.getaddrinfo("rdg.rejestrymedyczne.csioz.gov.pl", 443)


def test_requests_to_external_host_fail_before_any_packet_is_sent() -> None:
    with pytest.raises(RuntimeError, match="not allowed in tests"):
        requests.get("https://rdg.rejestrymedyczne.csioz.gov.pl/", timeout=1)


def test_localhost_is_allowed() -> None:
    assert socket.getaddrinfo("127.0.0.1", 80)
