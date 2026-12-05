# ai-fabric-as-code

A 2-spine / 4-leaf AI back-end fabric defined once in `fabric/fabric.yml` and generated into NVIDIA Cumulus Linux (NVUE) configs, an Ansible inventory and a topology file for the NVIDIA DSX Air simulator. Underlay is BGP unnumbered, overlay is EVPN-VXLAN, with a lossless RoCEv2 QoS profile for real hardware.

Build log: https://blog.kineticdevops.com

## Follow along

You need Python 3.10+ and a free NVIDIA DSX Air account (the trial includes compute hours).

    git clone https://github.com/kineticdevops/ai-fabric-as-code.git && cd ai-fabric-as-code
    make setup && make test && make generate

1. In DSX Air choose Create Simulation, type JSON, and upload `build/topology.json`. Start the simulation.
2. Wait about 10 minutes. Each switch receives its config after boot and applies it with `nv config detach`, `nv config patch`, `nv config apply`, `nv config save`.
3. Open the leaf01 console and log in (default Cumulus VX credentials are in NVIDIA's documentation; you are asked to change the password). Then run:

       nv show vrf default router bgp neighbor
       nv show evpn vni
       nv show vrf GPU evpn

   Expect two established sessions (swp5, swp6) carrying `ipv4-unicast` and `l2vpn-evpn`, VNIs 10010 and 10020, and L3VNI 4001 up.
4. Stop the simulation when finished, because a running one uses trial hours.

## Status

Verified in DSX Air on Cumulus Linux VX 5.11.0: configs apply automatically on boot, BGP unnumbered sessions establish with IPv4 and EVPN, and the overlay VNIs map. Only one leaf was inspected directly.

Not verified:
- `ansible/deploy.yml` against live switches (the DSX Air path uses the topology file's per-node instructions instead).
- RoCEv2 lossless QoS (virtual switches do not support it, so `sim.skip_roce` is on for the simulation).
- Traffic between hosts. No hosts are cabled in the simulation, so `sim.skip_host_ports` is on.

## Roadmap

1. Post-deploy checks that fail the pipeline when a BGP session or VNI is missing
2. Optical and cabling planner
3. Scale to a rail-optimized topology with a larger leaf count
