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

## Free alternative: no NVIDIA account

The same `fabric.yml` also generates a containerlab topology (`build/lab.clab.yml`) that runs Cumulus containers on any Linux machine with Docker. A free GitHub Codespace works (the container image is x86 only, so it is not meant for Apple-silicon Macs).

    # in a Codespace: install containerlab, then
    bash -c "$(curl -sL https://get.containerlab.dev)" && pip install pyyaml
    CLAB="sudo containerlab" scripts/try-free-lab.sh up
    CLAB="sudo containerlab" scripts/try-free-lab.sh check
    CLAB="sudo containerlab" scripts/try-free-lab.sh down

It starts four switches by default (`leaf01 leaf02 spine01 spine02`); set `NODES=` to change that. The image is about 1.3 GB and each switch needs roughly 400 MB of RAM once booted. Expect an `ebtables` warning and a failed `ifreload-nvue` service: the container kernel lacks some modules. Routing and the VXLAN devices still come up.

## Local NetBox (Lab 1, in progress)

Lab 1 moves the design from `fabric.yml` into [NetBox](https://netbox.dev) as the source of truth. Step one is a local NetBox: Docker on your machine (Apple-silicon Macs included), pinned to the versions in `netbox/versions.env`.

    netbox/lab.sh up       # first run downloads netbox-docker and the images
    netbox/lab.sh status   # confirms the API answers with the lab token
    netbox/lab.sh token    # prints NETBOX_URL and NETBOX_TOKEN for scripts
    netbox/lab.sh reset    # wipes NetBox back to empty
    netbox/lab.sh down     # stops it, keeping the data

It listens on 127.0.0.1:8000 only. The admin password and API token are generated on first run into `netbox/.env.local`, which is not committed. NetBox uses netbox-docker's default database secrets, so keep it on your machine and never publish the port.

## Check the fabric

`scripts/check_fabric.py` compares the running fabric with `fabric.yml` and exits non-zero on any mismatch: every fabric port has an Established BGP session (IPv4 and EVPN) to the right neighbour, every L2 VNI sees every other leaf as a remote VTEP, and every L3 VNI sits in the right VRF. For DSX Air pass a command template, for example `--via "ssh cumulus@{node} sudo vtysh -c {query}"` (not yet tested).

## Status

Verified in DSX Air on Cumulus Linux VX 5.11.0: configs apply automatically on boot, BGP unnumbered sessions establish with IPv4 and EVPN, and the overlay VNIs map. Only one leaf was inspected directly.

Verified in the free containerlab setup (Cumulus 5.3 container, 4 switches): BGP unnumbered sessions Established for IPv4 and EVPN, L2 VNIs 10010 and 10020 each with the other leaf as a remote VTEP, L3 VNIs 4001 and 4002 in their VRFs. The check script passes against real output from that lab.

Not verified:
- `ansible/deploy.yml` against live switches (the DSX Air path uses the topology file's per-node instructions instead).
- RoCEv2 lossless QoS (virtual switches do not support it, so `sim.skip_roce` is on for the simulation).
- The check script against DSX Air (only the containerlab path has run).
- Traffic between hosts and MAC/ARP learning. No hosts are cabled in the simulation, so `sim.skip_host_ports` is on.

## Roadmap

1. Run the check in CI against the free lab (needs a Linux runner with Docker)
2. Optical and cabling planner
3. Scale to a rail-optimized topology with a larger leaf count
