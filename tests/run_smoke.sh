#!/usr/bin/env bash
# Run every country's smoke config and compare with tests/expected/.
# Needs only stock DSSAT in $TOKKI_DATA/dssat; all other inputs are in tests/fixtures/.
#   tests/run_smoke.sh            # all
#   tests/run_smoke.sh usa bra    # some
# Any engine change must pass this for every country before it is merged.
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
declare -A CFG=( [usa]=countries/usa/configs/smoke.yml
                 [usa-slot]=countries/usa/configs/smoke-slot.yml
                 [usa-split]=countries/usa/configs/smoke-split.yml
                 [usa-wheat]=countries/usa/configs/smoke-wheat.yml
                 [usa-wheat-1999]=countries/usa/configs/smoke-wheat-1999.yml
                 [bra]=countries/bra/configs/smoke.yml
                 [bra-scan]=countries/bra/configs/smoke-scan.yml
                 [bol]=countries/bol/configs/smoke.yml
                 [bol-rice]=countries/bol/configs/smoke-rice.yml
                 [bol-rice-paddy]=countries/bol/configs/smoke-rice-paddy.yml
                 [arg]=countries/arg/configs/smoke.yml
                 [aus]=countries/aus/configs/smoke.yml
                 [ukr]=countries/ukr/configs/smoke.yml )
NAMES=("$@"); [[ ${#NAMES[@]} -eq 0 ]] && NAMES=(usa usa-slot usa-split usa-wheat usa-wheat-1999 bra bra-scan bol bol-rice bol-rice-paddy arg aus ukr)
bin/tokki build >/dev/null || exit 1
fail=0; mkdir -p runs/_smoke/logs
for n in "${NAMES[@]}"; do
  [[ -n "${CFG[$n]:-}" ]] || { echo "unknown smoke test: $n"; fail=1; continue; }
  id="$n-$(date +%Y%m%d-%H%M%S)"
  echo "== $n (${CFG[$n]})"
  if ! bin/tokki "${CFG[$n]}" --run-id "$id" > "runs/_smoke/logs/$id.log" 2>&1; then
    echo "  FAILED: engine exit $? — log: runs/_smoke/logs/$id.log"; fail=1; continue
  fi
  out=$(ls runs/_smoke/*/"$id"/result/*.csv 2>/dev/null | head -1)
  python3 tests/compare_outputs.py "$out" "tests/expected/$n.csv" || fail=1
done
[[ $fail -eq 0 ]] && echo "ALL SMOKE TESTS PASSED" || echo "SMOKE TESTS FAILED"
exit $fail
