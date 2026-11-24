"""Find the PC's LAN addresses so the console can show the URL to type into the phone."""

from __future__ import annotations

import ipaddress
import socket


def lan_ipv4_addresses() -> list[str]:
    found: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    # The address the OS would use for outbound traffic (no packet is sent for a UDP connect).
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            found.add(s.getsockname()[0])
        except OSError:
            pass
    usable = []
    for addr in found:
        ip = ipaddress.ip_address(addr)
        if ip.is_loopback or ip.is_link_local:
            continue
        usable.append(addr)
    return sorted(usable, key=lambda a: (not ipaddress.ip_address(a).is_private, a))
