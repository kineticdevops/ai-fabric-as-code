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
