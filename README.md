# ai-fabric-as-code

A 2-spine / 4-leaf AI back-end fabric defined once in `fabric/fabric.yml` and generated into NVIDIA Cumulus Linux (NVUE) configs plus an Ansible inventory. Underlay is BGP unnumbered, overlay is EVPN-VXLAN, with a lossless RoCEv2 QoS profile.

## Use

    make test       # validation + unit tests
    make generate   # writes build/*.yml and build/inventory.yml

## Status

Phase 1: generator, validation and tests are done. Not yet verified: the generated NVUE against a live Cumulus node. Next step is loading the topology into NVIDIA DSX Air and running `ansible/deploy.yml` there, then fixing any schema differences the real `nv config` reports.

## Roadmap

1. Verify in DSX Air (Phase 2: DSX Air topology file + deploy job)
2. Post-deploy checks via NetQ / `nv show` (BGP established, EVPN routes, ECN/PFC counters)
3. Scale to rail-optimized topology with a larger leaf count
