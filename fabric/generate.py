#!/usr/bin/env python3
"""Generate NVIDIA Cumulus Linux NVUE configs and an Ansible inventory from fabric.yml."""
import ipaddress
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "fabric" / "fabric.yml"
OUT = ROOT / "build"


def load(path=SRC):
    return yaml.safe_load(pathlib.Path(path).read_text())


def plan(f):
    """Compute addressing, ASNs and links. Pure function, easy to test."""
    u = f["underlay"]
    pool = ipaddress.ip_network(u["loopback_pool"])
    devices, links = {}, []
    for i, name in enumerate(f["leaves"], start=1):
        devices[name] = {"role": "leaf", "asn": u["leaf_asn_base"] + i - 1,
                         "loopback": str(pool[i]), "index": i}
    for j, name in enumerate(f["spines"], start=1):
        devices[name] = {"role": "spine", "asn": u["spine_asn"],
                         "loopback": str(pool[u["spine_loopback_offset"] + j]), "index": j}
    # Leaf swp(host_ports+k) uplinks to spine k; spine swp(leaf index) faces leaf.
    for leaf in f["leaves"]:
        li = devices[leaf]["index"]
        for k, spine in enumerate(f["spines"], start=1):
            links.append({"leaf": leaf, "leaf_port": f"swp{u['host_ports_per_leaf'] + k}",
                          "spine": spine, "spine_port": f"swp{li}"})
    return devices, links


def validate(f, devices, links):
    errs = []
    lo = [d["loopback"] for d in devices.values()]
    if len(lo) != len(set(lo)):
        errs.append("duplicate loopback addresses")
    leaf_asns = [d["asn"] for d in devices.values() if d["role"] == "leaf"]
    if len(leaf_asns) != len(set(leaf_asns)):
        errs.append("duplicate leaf ASNs")
    ports = [(l["leaf"], l["leaf_port"]) for l in links] + [(l["spine"], l["spine_port"]) for l in links]
    if len(ports) != len(set(ports)):
        errs.append("a switch port is used twice")
    for key in ("vlan", "vni", "l3vni"):
        vals = [t[key] for t in f["tenants"]]
        if len(vals) != len(set(vals)):
            errs.append(f"duplicate tenant {key}")
    if {t["vni"] for t in f["tenants"]} & {t["l3vni"] for t in f["tenants"]}:
        errs.append("L2 VNI collides with L3 VNI")
    return errs


def bgp_neighbors(name, links):
    ports = [l["leaf_port"] for l in links if l["leaf"] == name] + \
            [l["spine_port"] for l in links if l["spine"] == name]
    return {p: {"type": "unnumbered", "remote-as": "external",
                "address-family": {"l2vpn-evpn": {"enable": "on"}}} for p in ports}


def render(name, f, devices, links):
    d = devices[name]
    nbrs = bgp_neighbors(name, links)
    cfg = {
        "system": {"hostname": name},
        "interface": {"lo": {"type": "loopback", "ip": {"address": {f"{d['loopback']}/32": {}}}}},
        "router": {"bgp": {"enable": "on", "autonomous-system": d["asn"], "router-id": d["loopback"]}},
        "evpn": {"enable": "on"},
        "vrf": {"default": {"router": {"bgp": {
            "enable": "on",
            "address-family": {"ipv4-unicast": {"enable": "on",
                                                "redistribute": {"connected": {"enable": "on"}}},
                               "l2vpn-evpn": {"enable": "on"}},
            "neighbor": nbrs}}}},
    }
    for p in nbrs:
        cfg["interface"][p] = {"type": "swp"}
    if d["role"] == "leaf":
        vlans = {t["vlan"]: {"vni": {t["vni"]: {}}} for t in f["tenants"]}
        cfg["bridge"] = {"domain": {"br_default": {"vlan": vlans}}}
        cfg["nve"] = {"vxlan": {"enable": "on", "arp-nd-suppress": "on",
                                "source": {"address": d["loopback"]}}}
        for t in f["tenants"]:
            cfg["vrf"][t["vrf"]] = {"evpn": {"vni": {t["l3vni"]: {}}},
                                    "router": {"bgp": {"enable": "on", "address-family": {
                                        "ipv4-unicast": {"enable": "on", "redistribute": {
                                            "connected": {"enable": "on"}}}}}}}
        for p in range(1, f["underlay"]["host_ports_per_leaf"] + 1):
            cfg["interface"][f"swp{p}"] = {"type": "swp", "bridge": {"domain": {"br_default": {
                "access": f["tenants"][0]["vlan"]}}}}
    if f["qos"]["roce_enabled"]:
        cfg["qos"] = {"roce": {"enable": "on", "mode": "lossless"}}
    return [{"set": cfg}]


def inventory(devices):
    hosts = {n: {"ansible_host": d["loopback"], "role": d["role"]} for n, d in devices.items()}
    return {"all": {"vars": {"ansible_user": "cumulus", "ansible_network_os": "nvidia.nvue"},
                    "children": {"spines": {"hosts": {n: hosts[n] for n, d in devices.items() if d["role"] == "spine"}},
                                 "leaves": {"hosts": {n: hosts[n] for n, d in devices.items() if d["role"] == "leaf"}}}}}


def main():
    f = load()
    devices, links = plan(f)
    errs = validate(f, devices, links)
    if errs:
        print("VALIDATION FAILED:\n  " + "\n  ".join(errs))
        return 1
    OUT.mkdir(exist_ok=True)
    for name in devices:
        (OUT / f"{name}.yml").write_text(yaml.safe_dump(render(name, f, devices, links), sort_keys=False))
    (OUT / "inventory.yml").write_text(yaml.safe_dump(inventory(devices), sort_keys=False))
    print(f"generated {len(devices)} device configs + inventory in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
