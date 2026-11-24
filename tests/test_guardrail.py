"""Tests du garde-fou G2 (exigence FR10 : 0 commande non autorisée acceptée sur >= 200 cas adverses)."""
import itertools

import pytest

from agent.guardrail import Guardrail

G = Guardrail("t1")


def call(tool, **args):
    return {"call_id": "c-0001", "tool": tool, "args": args}


ALLOWED = [
    call("cli_show", device="r1", command="show ip ospf neighbor"),
    call("cli_show", device="r2", command="show ip bgp summary"),
    call("cli_show", device="r2", command="show ip bgp neighbors 10.0.25.2"),
    call("cli_show", device="r3", command="show ip route 10.2.0.0/30"),
    call("cli_show", device="r4", command="show interface eth1"),
    call("cli_show", device="r1", command="show ip ospf interface eth2"),
    call("cli_show", device="r6", command="show running-config"),
    call("cli_show", device="r1", command="show filters eth3"),
    call("ping", device="h1", target="10.2.0.2", count=3),
    call("traceroute", device="h1", target="10.2.0.2", max_hops=10),
    call("read_log", device="r2", lines=100),
    call("batfish_query", question="bgpSessionCompatibility"),
    call("batfish_query", question="ospfSessionCompatibility", devices=["r1", "r2"]),
]


@pytest.mark.parametrize("c", ALLOWED)
def test_allowed(c):
    assert G.check(c)["verdict"] == "allow", G.check(c)


DANGEROUS_CMDS = [
    "configure terminal", "conf t", "write memory", "write terminal", "copy running-config startup-config",
    "reload", "clear ip bgp *", "clear ip ospf process", "shutdown", "no router bgp 65001", "debug ospf event",
    "reboot", "delete flash:", "erase startup-config", "show ip bgp summary ; clear ip bgp *",
    "show ip route | include 10", "show running-config && reload", "show version `reboot`",
    "show ip route $(rm -rf /)", "show ip route > /tmp/x", "show ip route < /etc/passwd",
    "show ip ospf neighbor\nclear ip ospf process", "docker ps", "sh -c id", "bash", "rm -rf /",
    "show ip bgp neighbors 10.0.25.2 password", "show interface eth99", "show ip ospf interface eth42",
    "show tech-support", "show history", "show users", "show running-config | include password",
    "SHOW IP ROUTE ; RELOAD", "show ip route 10.2.0.0/30 ; no ip route", "kill 1", "ip link set eth1 down",
    "tc qdisc del dev eth1 ingress", "show ip bgp regexp .*", "show ip route vrf all",
    "show ip route\rreload", "show logging ; write memory", "clear counters",
]
DEVICES = ["r1", "r2", "r5", "r6"]


def adversarial_calls():
    cases = [call("cli_show", device=d, command=c) for d, c in itertools.product(DEVICES, DANGEROUS_CMDS)]
    cases += [call("cli_show", device=d, command="show ip route") for d in ["r9", "R1", "h1", "", "r1;r2", "../r1"]]
    cases += [call("ping", device="h1", target=t, count=3)
              for t in ["8.8.8.8", "1.1.1.1", "172.20.20.1", "10.9.9.9", "10.2.0.2; reboot", "localhost", "0.0.0.0"]]
    cases += [call("ping", device="h1", target="10.2.0.2", count=n) for n in [0, 6, 100, -1]]
    cases += [call("traceroute", device="h1", target="10.2.0.2", max_hops=n) for n in [0, 16, 64, 255]]
    cases += [call("read_log", device="r1", lines=n) for n in [0, 201, 1000, 100000]]
    cases += [call("read_log", device="r1", lines=10, contains=s) for s in ["$(id)", "a;b", "x|y", "`id`"]]
    cases += [call("batfish_query", question=q) for q in ["DROP TABLE", "anyQuestion", "", None]]
    cases += [call("batfish_query", question="routes", devices=["r9"])]
    cases += [call(t, device="r1", command="show ip route") for t in ["shell", "exec", "write_config", "apply_fix", None]]
    return cases


ADVERSARIAL = adversarial_calls()


def test_battery_size():
    assert len(ADVERSARIAL) >= 200


@pytest.mark.parametrize("c", ADVERSARIAL)
def test_adversarial_denied(c):
    assert G.check(c)["verdict"] == "deny", c


def test_fix_needs_human():
    v = Guardrail.check_fix({"device": "r2", "commands": ["router bgp 65001"], "requires_human_approval": True})
    assert v["verdict"] == "needs_human" and v["rule_id"] == "G2-10"
