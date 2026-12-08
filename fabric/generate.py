#!/usr/bin/env python3
"""Generate NVIDIA Cumulus Linux NVUE configs and an Ansible inventory from fabric.yml."""
import ipaddress
import pathlib
import sys

import yaml
from jsonschema import Draft202012Validator
import json

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "fabric" / "fabric.yml"
OUT = ROOT / "build"
SCHEMA = ROOT / "fabric" / "schema.json"


def validate_schema(data, schema_path=SCHEMA):
    """Reject malformed source data before planning or generating device configs."""
    schema = json.loads(pathlib.Path(schema_path).read_text())
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda err: list(map(str, err.absolute_path)))
    if errors:
        details = []
        for err in errors:
            location = ".".join(str(part) for part in err.absolute_path) or "<root>"
            details.append(f"{location}: {err.message}")
        raise ValueError("fabric model schema validation failed:\\n  " + "\\n  ".join(details))


def load(path=SRC):
    data = yaml.safe_load(pathlib.Path(path).read_text())
    validate_schema(data)
    return data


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


def strkeys(x):
    """NVUE requires every mapping key to be a string; YAML would emit 10 and 10010 as ints."""
    if isinstance(x, dict):
        return {str(k): strkeys(v) for k, v in x.items()}
    if isinstance(x, list):
        return [strkeys(v) for v in x]
    return x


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
            cfg["vrf"][t["vrf"]] = {"evpn": {"enable": "on", "vni": {t["l3vni"]: {}}},
                                    "router": {"bgp": {"enable": "on", "address-family": {
                                        "ipv4-unicast": {"enable": "on",
                                                         "redistribute": {"connected": {"enable": "on"}},
                                                         "route-export": {"to-evpn": {"enable": "on"}}}}}}}
        # Simulated leaves have no hosts cabled, so host swp ports do not exist there.
        host_ports = 0 if f["sim"].get("skip_host_ports", False) else f["underlay"]["host_ports_per_leaf"]
        for p in range(1, host_ports + 1):
            cfg["interface"][f"swp{p}"] = {"type": "swp", "bridge": {"domain": {"br_default": {
                "access": f["tenants"][0]["vlan"]}}}}
    # RoCE QoS needs real Spectrum hardware; virtual switches reject it, so skip it in simulation.
    if f["qos"]["roce_enabled"] and not f["sim"].get("skip_roce", False):
        cfg["qos"] = {"roce": {"enable": "on", "mode": "lossless"}}
    return [{"set": strkeys(cfg)}]


def inventory(devices):
    hosts = {n: {"ansible_host": d["loopback"], "role": d["role"]} for n, d in devices.items()}
    return {"all": {"vars": {"ansible_user": "cumulus", "ansible_network_os": "nvidia.nvue"},
                    "children": {"spines": {"hosts": {n: hosts[n] for n, d in devices.items() if d["role"] == "spine"}},
                                 "leaves": {"hosts": {n: hosts[n] for n, d in devices.items() if d["role"] == "leaf"}}}}}


def topology_dot(f, devices, links):
    """DSX Air topology.dot: nodes with resources, one edge per fabric link."""
    sim = f["sim"]
    out = [f'graph "{f["name"]}" {{']
    for name in devices:
        out.append(f'  "{name}" [ os="{sim["os"]}" cpu="{sim["switch_cpu"]}" memory="{sim["switch_memory"]}" ]')
    for l in links:
        out.append(f'  "{l["leaf"]}":"{l["leaf_port"]}" -- "{l["spine"]}":"{l["spine_port"]}"')
    out.append("}")
    return "\n".join(out) + "\n"


def topology_json(f, devices, links, configs):
    """DSX Air JSON topology. Each node gets its own NVUE config through a file instruction.
    ZTP cannot select by hostname because switches boot as 'cumulus' during ZTP."""
    import json
    sim = f["sim"]
    nodes = {n: {"os": sim["os"], "cpu": sim["switch_cpu"], "memory": sim["switch_memory"]} for n in devices}
    pairs = [[{"node": l["leaf"], "interface": l["leaf_port"]},
              {"node": l["spine"], "interface": l["spine_port"]}] for l in links]
    path = "/home/cumulus/fabric.yml"
    instr = [{"node": n, "name": "Deploy NVUE config", "executor": "file",
              "data": {"files": [{"path": path, "content": configs[n]}],
                       "post_commands": ["nv config detach", f"nv config patch {path}", "nv config apply -y", "nv config save"]}}
             for n in devices]
    return json.dumps({"format": "JSON", "name": f["name"], "ztp": None,
                       "content": {"nodes": nodes, "links": pairs, "instructions": instr}}, indent=2) + "\n"


def clab_topology(f, devices, links):
    """Containerlab topology for a free local lab (Docker, no NVIDIA account needed)."""
    import json
    image = f["sim"].get("clab_image", "networkop/cx:5.3.0")
    nodes = {n: {"kind": "cvx", "image": image} for n in devices}
    pairs = [{"endpoints": [f"{l['leaf']}:{l['leaf_port']}", f"{l['spine']}:{l['spine_port']}"]} for l in links]
    topo = {"name": f["name"], "topology": {"nodes": nodes, "links": pairs}}
    return yaml.safe_dump(topo, sort_keys=False)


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
    (OUT / "topology.json").write_text(topology_json(f, devices, links, {n: (OUT / f"{n}.yml").read_text() for n in devices}))
    (OUT / "topology.dot").write_text(topology_dot(f, devices, links))
    (OUT / "lab.clab.yml").write_text(clab_topology(f, devices, links))
    (OUT / "inventory.yml").write_text(yaml.safe_dump(inventory(devices), sort_keys=False))
    print(f"generated {len(devices)} device configs + inventory in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
