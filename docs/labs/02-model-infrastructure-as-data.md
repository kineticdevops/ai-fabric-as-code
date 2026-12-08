# Lab 02 — Model Infrastructure as Data

## Purpose

Turn the existing fabric YAML into a governed source of truth. The model must be structurally valid before the planner or configuration generator can consume it.

This lab extends the existing `fabric/fabric.yml`; it does not introduce a second inventory or replace the Lab 01 topology.

## Learning outcomes

By the end of the lab, you will be able to:

1. Explain the difference between a source-of-truth model, a schema, semantic validation, and generated configuration.
2. Read the fabric's devices, addressing inputs, tenant networks, and simulation settings from YAML.
3. Validate the YAML structure and value types against JSON Schema.
4. Detect design conflicts that a structural schema cannot detect, such as duplicate VNIs or loopback collisions.
5. Generate device configurations and topology artifacts from the validated model.

## Repository map

| Path | Responsibility |
|---|---|
| `fabric/fabric.yml` | Human-maintained source of truth |
| `fabric/schema.json` | Formal structural contract for the YAML |
| `fabric/generate.py` | Schema validation, planning, semantic checks, and generation |
| `tests/test_fabric.py` | Positive and negative model tests |
| `build/` | Generated artifacts; do not hand-edit |

## Model layers

1. **Source data:** YAML expresses intended devices, underlay inputs, tenants, QoS intent, and simulator parameters.
2. **Structural validation:** JSON Schema checks required fields, types, allowed ranges, naming patterns, and unexpected top-level or section keys.
3. **Semantic validation:** Python checks relationships across fields, including unique loopbacks, unique leaf ASNs, port reuse, duplicate VLAN/VNI values, and L2/L3 VNI collisions.
4. **Planning:** The generator derives device ASNs, loopbacks, and physical links.
5. **Generation:** NVUE configs, Ansible inventory, DSX Air topology, and containerlab topology are written to `build/`.

A schema can prove that a VLAN is an integer between 1 and 4094. It cannot, by itself, prove that two tenants do not reuse the same VLAN in this design. That is why both validation layers are required.

## Exercise 1 — Establish the baseline

From the repository root:

```bash
make setup
make test
make generate
```

Review the source model:

```bash
cat fabric/fabric.yml
```

Inspect the generated files:

```bash
find build -maxdepth 1 -type f -print | sort
```

Expected baseline model: two spines, four leaves, two tenant networks, and generated artifacts for all six switches.

## Exercise 2 — Make a safe model change

Change a non-disruptive model value, such as a tenant's descriptive name, then run:

```bash
make test
make generate
git diff -- fabric/fabric.yml build/
```

Observe which generated outputs change. Revert the experiment after reviewing it.

## Exercise 3 — Prove the guardrails work

Make each invalid change separately, run `make generate`, and confirm the generator stops before writing configurations:

- Remove the `underlay` section — structural validation must fail.
- Set a tenant VLAN to `5000` — range validation must fail.
- Add an unknown top-level key — strict model validation must fail.
- Duplicate a tenant VNI — semantic validation must fail.

Restore `fabric/fabric.yml` after each experiment. Do not deploy an intentionally invalid model to the running lab.

## Acceptance criteria

- [ ] Baseline model passes schema validation.
- [ ] Missing required sections are rejected with a useful error.
- [ ] Out-of-range VLAN values are rejected.
- [ ] Unknown top-level settings are rejected.
- [ ] Duplicate VNIs and L2/L3 VNI collisions are rejected by semantic validation.
- [ ] Existing generator tests continue to pass.
- [ ] Generated topology and device configurations remain derived from the single YAML source.

## Important Lab 01 dependency

The local six-node containerlab had a BGP/EVPN recovery issue after restarting `leaf01`. Lab 02's model and schema work can be developed independently, but do not treat generated configuration tests as proof that the live six-node fabric is healthy. Before live deployment, complete the Lab 01 runtime checks and confirm BGP/EVPN sessions are Established.

## Next lab

Lab 03 will use the validated model as input to a repeatable configuration and deployment workflow, with a clear separation between planning, generating, reviewing, and applying changes.
