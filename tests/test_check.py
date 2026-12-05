import copy
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "fabric"))
sys.path.insert(0, str(root / "scripts"))
import check_fabric as c  # noqa: E402
import generate as g  # noqa: E402


def fixtures():
    f = g.load()
    d, l = g.plan(f)
    return f, d, l


def healthy(f, d, l, nodes=None):
    """Fake switch state shaped like FRR's JSON, for a fabric that matches fabric.yml."""
    exp = c.expected(f, d, l, nodes)
    state = {}
    for n, e in exp.items():
        peers = {p: {"hostname": peer, "state": "Established"} for p, peer in e["peers"].items()}
        s = {c.BGP_Q: {"ipv4Unicast": {"peers": copy.deepcopy(peers)}, "l2VpnEvpn": {"peers": copy.deepcopy(peers)}}}
        if e["role"] == "leaf":
            vni = {}
            for t in f["tenants"]:
                vni[str(t["vni"])] = {"type": "L2", "remoteVteps": sorted(e["vteps"])}
                vni[str(t["l3vni"])] = {"type": "L3", "tenantVrf": t["vrf"]}
            s[c.VNI_Q] = vni
        state[n] = s
    return state


def run(f, d, l, state, nodes=None):
    return c.run_all(f, d, l, nodes, lambda n, q: state[n][q])


def failures(results):
    return [m for r in results.values() for ok, m in r if not ok]


def test_healthy_fabric_passes():
    f, d, l = fixtures()
    assert failures(run(f, d, l, healthy(f, d, l))) == []


def test_idle_bgp_session_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    s["leaf02"][c.BGP_Q]["ipv4Unicast"]["peers"]["swp5"]["state"] = "Active"
    assert any("leaf02" not in m and "swp5" in m and "Active" in m for m in failures(run(f, d, l, s)))


def test_missing_evpn_session_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    del s["leaf01"][c.BGP_Q]["l2VpnEvpn"]["peers"]["swp6"]
    assert any("EVPN BGP: no session on swp6" in m for m in failures(run(f, d, l, s)))


def test_wrong_neighbour_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    s["leaf03"][c.BGP_Q]["ipv4Unicast"]["peers"]["swp5"]["hostname"] = "leaf04"
    assert any("expected spine01" in m for m in failures(run(f, d, l, s)))


def test_missing_l2_vni_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    del s["leaf04"][c.VNI_Q]["10020"]
    assert any("VNI 10020" in m and "missing" in m for m in failures(run(f, d, l, s)))


def test_missing_remote_vtep_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    s["leaf01"][c.VNI_Q]["10010"]["remoteVteps"].pop()
    fails = failures(run(f, d, l, s))
    assert any("VNI 10010" in m and "missing" in m for m in fails)


def test_wrong_vrf_on_l3_vni_fails():
    f, d, l = fixtures()
    s = healthy(f, d, l)
    s["leaf01"][c.VNI_Q]["4001"]["tenantVrf"] = "STOR"
    assert any("L3VNI 4001" in m for m in failures(run(f, d, l, s)))


def test_unreachable_switch_fails_instead_of_crashing():
    f, d, l = fixtures()

    def boom(n, q):
        raise RuntimeError("no route")
    res = c.run_all(f, d, l, ["leaf01"], boom)
    assert failures(res) and "no route" in failures(res)[0]


def test_partial_lab_only_expects_nodes_present():
    f, d, l = fixtures()
    nodes = ["leaf01", "leaf02", "spine01", "spine02"]
    s = healthy(f, d, l, nodes)
    res = run(f, d, l, s, nodes)
    assert failures(res) == []
    assert set(res) == set(nodes)
    assert s["leaf01"][c.VNI_Q]["10010"]["remoteVteps"] == ["10.10.10.2"]


def test_real_leaf01_capture_passes():
    """Output captured from a real Cumulus container (4-node free lab), not hand-built."""
    import json
    f, d, l = fixtures()
    real = json.loads((root / "tests" / "fixtures" / "leaf01_real.json").read_text())
    nodes = ["leaf01", "leaf02", "spine01", "spine02"]
    exp = c.expected(f, d, l, nodes)["leaf01"]
    res = c.check_node("leaf01", exp, f["tenants"], lambda n, q: real[q])
    assert [m for ok, m in res if not ok] == []
    assert len(res) == 8  # 4 BGP (2 peers x IPv4+EVPN) + 2 tenants x (L2 + L3 VNI)


def test_non_json_reply_is_a_clear_failure(monkeypatch):
    class R:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(c.subprocess, "run", lambda *a, **k: R())
    q = c.make_runner("echo {node} {query}", "lab")
    f, d, l = fixtures()
    res = c.run_all(f, d, l, ["leaf01"], q)
    assert any("no JSON from vtysh" in m for m in failures(res))
