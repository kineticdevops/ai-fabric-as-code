#!/usr/bin/env python3
"""Post-deploy check: does the running fabric match fabric.yml?

Asserts, per switch, using FRR's JSON output (vtysh):
  * a BGP session on every fabric port, Established, to the expected neighbour
    (IPv4 unicast and the EVPN address family)
  * leaves: every tenant L2 VNI present and seeing every other leaf as a remote VTEP,
    every tenant L3 VNI present in the right VRF
Exits 1 on any miss, so a pipeline can fail on it.

Usage:
  scripts/check_fabric.py --via clab --nodes leaf01,leaf02,spine01,spine02 --wait 120
  scripts/check_fabric.py --via "ssh cumulus@{node} sudo vtysh -c {query}"   # DSX Air (not yet tested)
"""
import argparse
import json
import pathlib
import shlex
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "fabric"))
import generate as g  # noqa: E402

CLAB_CMD = "docker exec clab-{lab}-{node} vtysh -c {query}"
BGP_Q, VNI_Q = "show bgp summary json", "show evpn vni json"


def expected(f, devices, links, nodes=None):
    """What each switch should look like. nodes limits the check to a partial lab."""
    nodes = set(nodes or devices)
    exp = {n: {"role": devices[n]["role"], "peers": {}, "vteps": set()} for n in nodes}
    for l in links:
        if l["leaf"] in nodes and l["spine"] in nodes:
            exp[l["leaf"]]["peers"][l["leaf_port"]] = l["spine"]
            exp[l["spine"]]["peers"][l["spine_port"]] = l["leaf"]
    leaves = [n for n in nodes if devices[n]["role"] == "leaf"]
    for n in leaves:
        exp[n]["vteps"] = {devices[o]["loopback"] for o in leaves if o != n}
    return exp


def check_node(name, exp, tenants, query):
    """Return a list of (ok, message) for one switch. query(node, vtysh_cmd) -> parsed JSON."""
    out = []
    try:
        bgp = query(name, BGP_Q)
    except Exception as e:  # noqa: BLE001 - any failure to query is a failed check
        return [(False, f"cannot read BGP state: {e}")]
    for af, label in (("ipv4Unicast", "IPv4"), ("l2VpnEvpn", "EVPN")):
        peers = bgp.get(af, {}).get("peers", {})
        for port, peer in sorted(exp["peers"].items()):
            p = peers.get(port)
            if p is None:
                out.append((False, f"{label} BGP: no session on {port} (expected {peer})"))
            elif p.get("state") != "Established":
                out.append((False, f"{label} BGP: {port} to {peer} is {p.get('state')}"))
            elif p.get("hostname") and p["hostname"] != peer:
                out.append((False, f"{label} BGP: {port} peers with {p['hostname']}, expected {peer}"))
            else:
                out.append((True, f"{label} BGP: {port} to {peer} Established"))
    if exp["role"] != "leaf":
        return out
    try:
        vni = query(name, VNI_Q)
    except Exception as e:  # noqa: BLE001
        return out + [(False, f"cannot read EVPN VNIs: {e}")]
    for t in tenants:
        v = vni.get(str(t["vni"]))
        if not v or v.get("type") != "L2":
            out.append((False, f"VNI {t['vni']} ({t['name']}): missing"))
        else:
            seen = set(v.get("remoteVteps", []))
            miss = exp["vteps"] - seen
            out.append((not miss, f"VNI {t['vni']} ({t['name']}): remote VTEPs "
                        + ("all present" if not miss else f"missing {sorted(miss)}")))
        v3 = vni.get(str(t["l3vni"]))
        ok = bool(v3) and v3.get("type") == "L3" and v3.get("tenantVrf") == t["vrf"]
        out.append((ok, f"L3VNI {t['l3vni']} in VRF {t['vrf']}: " + ("present" if ok else "missing or wrong VRF")))
    return out


def run_all(f, devices, links, nodes, query):
    exp = expected(f, devices, links, nodes)
    return {n: check_node(n, exp[n], f["tenants"], query) for n in sorted(exp)}


def make_runner(template, lab):
    tokens = shlex.split(template)

    def query(node, q):
        cmd = [t.format(node=node, lab=lab, query=q) for t in tokens]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or f"exit {r.returncode}")
        try:
            return json.loads(r.stdout)
        except json.JSONDecodeError:
            raise RuntimeError("no JSON from vtysh (is bgpd running? was the config applied?)") from None
    return query


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--via", default="clab", help='"clab" or a command template with {node} and {query}')
    ap.add_argument("--nodes", help="comma-separated subset of switches (partial lab)")
    ap.add_argument("--wait", type=int, default=0, help="keep retrying for this many seconds until all checks pass")
    a = ap.parse_args(argv)
    f = g.load()
    devices, links = g.plan(f)
    nodes = a.nodes.split(",") if a.nodes else None
    unknown = set(nodes or []) - set(devices)
    if unknown:
        print(f"unknown nodes: {sorted(unknown)}")
        return 2
    query = make_runner(CLAB_CMD if a.via == "clab" else a.via, f["name"])
    deadline = time.time() + a.wait
    while True:
        results = run_all(f, devices, links, nodes, query)
        failed = sum(1 for r in results.values() for ok, _ in r if not ok)
        if not failed or time.time() >= deadline:
            break
        time.sleep(5)
    for n, r in results.items():
        print(f"== {n}")
        for ok, msg in r:
            print(f"  {'PASS' if ok else 'FAIL'}  {msg}")
    total = sum(len(r) for r in results.values())
    print(f"\n{total - failed}/{total} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
