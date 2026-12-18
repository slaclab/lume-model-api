#!/usr/bin/env bash
# Smoke test for the base image. Runs inside the container:
#   docker run --rm lume-model-api-base bash /etc/lume-image/smoke_base.sh
# Exits non-zero on the first failed check.
set -euo pipefail

pass() { printf 'PASS: %s\n' "$*"; }
fail() { printf 'FAIL: %s\n' "$*"; exit 1; }

[ "$(which python)" = /opt/conda/bin/python ] && pass "python is conda's" || fail "python is $(which python)"
[ ! -e /usr/local/bin/python ] && pass "no second python" || fail "/usr/local/bin/python exists"
[ "${MALLOC_ARENA_MAX:-}" = 2 ] && pass "MALLOC_ARENA_MAX=2" || fail "MALLOC_ARENA_MAX=${MALLOC_ARENA_MAX:-unset}"
[ -f /etc/lume-image/constraints.txt ] && pass "constraints at /etc/lume-image/" || fail "no /etc/lume-image/constraints.txt"
[ -f "${PYEPICS_LIBCA:-}" ] && pass "PYEPICS_LIBCA=$PYEPICS_LIBCA" || fail "PYEPICS_LIBCA=${PYEPICS_LIBCA:-unset} missing"

for tool in caget pvget softIocPVA; do
    command -v "$tool" >/dev/null || fail "$tool not on PATH"
done
caget -h >/dev/null 2>&1 && pvget -h >/dev/null 2>&1 && pass "caget, pvget, softIocPVA on PATH" || fail "caget -h or pvget -h"

python -m pip check >/dev/null && pass "pip check" || fail "pip check"

# Installed p4p matches the constraints, and pcaspy and pvua (DT-only) are absent.
python - <<'EOF' && pass "p4p pinned, pcaspy and pvua absent" || fail "package versions"
import importlib.metadata as md, re
pins = dict(re.findall(r"^([\w-]+)==(\S+)", open("/etc/lume-image/constraints.txt").read(), re.M))
for dist in ("p4p", "pvxslibs", "epicscorelibs"):
    assert md.version(dist) == pins[dist], f"{dist} {md.version(dist)} != {pins[dist]}"
for absent in ("pcaspy", "pvua"):
    try:
        md.version(absent)
        raise SystemExit(f"{absent} is installed")
    except md.PackageNotFoundError:
        pass
EOF

# p4p serves a PV and EPICS Base's pvget reads it, over loopback only.
export EPICS_PVA_AUTO_ADDR_LIST=NO EPICS_PVA_ADDR_LIST=127.0.0.1 EPICS_PVAS_INTF_ADDR_LIST=127.0.0.1
python -c "
import time
from p4p.nt import NTScalar
from p4p.server import Server
from p4p.server.thread import SharedPV
pv = SharedPV(nt=NTScalar('d'), initial=1.5)
with Server(providers=[{'SMOKE:BASE': pv}]):
    time.sleep(5)
" &
SRV_PID=$!
sleep 2
grep -q 1.5 <<<"$(pvget -w 3 SMOKE:BASE)" && pass "pvget reads a p4p PV" || fail "pvget against p4p server"
wait "$SRV_PID"

printf 'base smoke test passed\n'
