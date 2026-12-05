#!/usr/bin/env bash
# Try the fabric on free tools: containerlab + Cumulus container. Needs Docker and containerlab.
# Usage: scripts/try-free-lab.sh [up|check|down]
set -u
cd "$(dirname "$0")/.."
LAB=ai-fabric-lab
CLAB=${CLAB:-containerlab}   # in a Codespace use: CLAB="sudo containerlab"
case "${1:-up}" in
up)
  python3 fabric/generate.py || exit 1
  $CLAB deploy -t build/lab.clab.yml --reconfigure || exit 1
  for f in build/*.yml; do
    n=$(basename "$f" .yml); case "$n" in lab.clab|inventory) continue;; esac
    c=clab-$LAB-$n
    docker cp "$f" "$c:/tmp/fabric.yml"
    echo "== $n"
    docker exec "$c" sh -c 'nv config detach; nv config patch /tmp/fabric.yml && nv config apply -y' 2>&1 | tail -5
  done
  ;;
check)
  for n in leaf01 spine01; do
    echo "== $n"; docker exec clab-$LAB-$n nv show vrf default router bgp neighbor 2>&1 | head -20
  done
  ;;
down) $CLAB destroy -t build/lab.clab.yml --cleanup ;;
esac
