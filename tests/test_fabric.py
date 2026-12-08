import copy
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "fabric"))
import generate as g  # noqa: E402


def fixtures():
    f = g.load()
    d, l = g.plan(f)
    return f, d, l


def test_baseline_is_valid():
    f, d, l = fixtures()
    assert g.validate(f, d, l) == []


def test_full_mesh_uplinks():
    f, d, l = fixtures()
    assert len(l) == len(f["leaves"]) * len(f["spines"])


def test_leaf_asns_unique_and_spines_shared():
    f, d, l = fixtures()
    assert len({d[n]["asn"] for n in f["leaves"]}) == len(f["leaves"])
    assert len({d[n]["asn"] for n in f["spines"]}) == 1


def test_duplicate_vni_caught():
    f, d, l = fixtures()
    bad = copy.deepcopy(f)
    bad["tenants"][1]["vni"] = bad["tenants"][0]["vni"]
    assert "duplicate tenant vni" in g.validate(bad, d, l)


def test_l2_l3_vni_collision_caught():
    f, d, l = fixtures()
    bad = copy.deepcopy(f)
    bad["tenants"][1]["l3vni"] = bad["tenants"][0]["vni"]
    assert "L2 VNI collides with L3 VNI" in g.validate(bad, d, l)


def test_leaf_config_has_overlay_and_spine_does_not():
    f, d, l = fixtures()
    leaf = g.render("leaf01", f, d, l)[0]["set"]
    spine = g.render("spine01", f, d, l)[0]["set"]
    assert "nve" in leaf and "bridge" in leaf
    assert "nve" not in spine and "bridge" not in spine


def test_spine_peers_with_every_leaf():
    f, d, l = fixtures()
    nbrs = g.bgp_neighbors("spine01", l)
    assert len(nbrs) == len(f["leaves"])
    assert all(n["type"] == "unnumbered" for n in nbrs.values())


def test_topology_dot_has_every_node_and_link():
    f, d, l = fixtures()
    dot = g.topology_dot(f, d, l)
    for n in d:
        assert f'"{n}" [' in dot
    assert dot.count(" -- ") == len(l)


def test_topology_json_has_per_node_config_instructions():
    import json
    f, d, l = fixtures()
    cfgs = {n: f"cfg-{n}" for n in d}
    t = json.loads(g.topology_json(f, d, l, cfgs))
    assert t["format"] == "JSON" and t["ztp"] is None
    assert set(t["content"]["nodes"]) == set(d) and len(t["content"]["links"]) == len(l)
    ins = {i["node"]: i for i in t["content"]["instructions"]}
    assert set(ins) == set(d)
    assert ins["leaf03"]["data"]["files"][0]["content"] == "cfg-leaf03"
    assert "nv config apply -y" in ins["leaf03"]["data"]["post_commands"]


def _keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from _keys(v)


def test_all_nvue_keys_are_strings():
    f, d, l = fixtures()
    for n in d:
        assert all(isinstance(k, str) for k in _keys(g.render(n, f, d, l)))


def test_roce_skipped_in_sim_but_present_when_enabled():
    f, d, l = fixtures()
    assert "qos" not in g.render("leaf01", f, d, l)[0]["set"]
    f["sim"]["skip_roce"] = False
    assert "qos" in g.render("leaf01", f, d, l)[0]["set"]


def test_clab_topology_has_every_node_and_link():
    import yaml
    f, d, l = fixtures()
    topo = yaml.safe_load(g.clab_topology(f, d, l))["topology"]
    assert set(topo["nodes"]) == set(d) and len(topo["links"]) == len(l)
    assert all(n["kind"] == "cvx" for n in topo["nodes"].values())


def test_schema_accepts_baseline_model():
    f, _, _ = fixtures()
    g.validate_schema(f)


def test_schema_rejects_missing_required_section():
    f, _, _ = fixtures()
    bad = copy.deepcopy(f)
    del bad["underlay"]
    try:
        g.validate_schema(bad)
    except ValueError as exc:
        assert "underlay" in str(exc)
    else:
        raise AssertionError("missing underlay section was accepted")


def test_schema_rejects_vlan_out_of_range():
    f, _, _ = fixtures()
    bad = copy.deepcopy(f)
    bad["tenants"][0]["vlan"] = 5000
    try:
        g.validate_schema(bad)
    except ValueError as exc:
        assert "5000" in str(exc)
    else:
        raise AssertionError("out-of-range VLAN was accepted")


def test_schema_rejects_unknown_top_level_key():
    f, _, _ = fixtures()
    bad = copy.deepcopy(f)
    bad["untracked_setting"] = True
    try:
        g.validate_schema(bad)
    except ValueError as exc:
        assert "untracked_setting" in str(exc)
    else:
        raise AssertionError("unknown top-level key was accepted")
