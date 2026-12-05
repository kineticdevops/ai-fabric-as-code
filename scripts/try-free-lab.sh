#!/usr/bin/env bash
# Run the fabric on free tools: containerlab + a Cumulus container (needs Linux with Docker).
# On a Mac use a GitHub Codespace: the container image is x86 only.
# Usage: scripts/try-free-lab.sh [up|check|down]
#   NODES=leaf01,leaf02,spine01,spine02   which switches to start (default shown; all six needs more CPU)
#   CLAB="sudo containerlab"              in a Codespace
set -u
cd "$(dirname "$0")/.."
LAB=ai-fabric-lab
CLAB=${CLAB:-containerlab}
NODES=${NODES:-leaf01,leaf02,spine01,spine02}
case "${1:-up}" in
up)
  python3 fabric/generate.py || exit 1
  $CLAB deploy -t build/lab.clab.yml --node-filter "$NODES" --reconfigure || exit 1
  for n in ${NODES//,/ }; do
    c=clab-$LAB-$n
    echo "== $n"
    # Boot takes a while, and early on /tmp is replaced, which wipes a file copied in too soon.
    # So: wait for nvued, THEN copy the config in, THEN apply, and retry the whole thing if needed.
    for try in 1 2 3 4; do
      docker exec "$c" sh -c 'systemctl start nvued 2>/dev/null; for i in $(seq 1 40); do nv config show >/dev/null 2>&1 && break; sleep 3; done' >/dev/null 2>&1
      docker cp "build/$n.yml" "$c:/tmp/fabric.yml" >/dev/null
      out=$(docker exec "$c" sh -c 'nv config detach; nv config patch /tmp/fabric.yml && nv config apply -y' 2>&1)
      if echo "$out" | grep -q "^applied"; then echo "applied (try $try)"; break; fi
      echo "try $try failed: $(echo "$out" | tail -2 | tr '\n' ' ')"; sleep 10
    done
  done
  echo "Applied. Run: $0 check"
  ;;
check)
  python3 scripts/check_fabric.py --via clab --nodes "$NODES" --wait 120
  ;;
down) $CLAB destroy -t build/lab.clab.yml --cleanup ;;
esac
