#!/usr/bin/env bash
# Local Pre-Deployment Verification
# Run locally before deploying to VPS

set -euo pipefail

PASS=0
FAIL=0

pass() { printf '\033[1;32m[PASS]\033[0m %s\n' "$*"; ((PASS++)); }
fail() { printf '\033[1;31m[FAIL]\033[0m %s\n' "$*"; ((FAIL++)); }
info() { printf '\033[1;36m[INFO]\033[0m %s\n' "$*"; }

echo "============================================================="
echo " M_P_A Local Pre-Deployment Verification"
echo "============================================================="

# 1. Check web build with default base path (/)
info "1. Testing web build with VITE_BASE_PATH=/"
cd /opt/mpa/M_P_A/apps/web 2>/dev/null || cd "$(dirname "$0")/../apps/web"
if npm run build 2>&1 | tail -5; then
  pass "Web build (base=/): successful"
else
  fail "Web build (base=/): failed"
fi

# 2. Check web build with subpath base path (/agents/)
info "2. Testing web build with VITE_BASE_PATH=/agents/"
VITE_BASE_PATH=/agents/ npm run build 2>&1 | tail -5
if [[ -d dist/assets ]]; then
  # Verify assets reference /agents/
  if grep -r '/agents/assets/' dist/index.html >/dev/null 2>&1; then
    pass "Web build (base=/agents/): assets reference /agents/"
  else
    fail "Web build (base=/agents/): assets don't reference /agents/"
  fi
else
  fail "Web build (base=/agents/): dist not created"
fi

# 3. Run control-plane tests
info "3. Running control-plane tests"
cd /opt/mpa/M_P_A/services/control-plane 2>/dev/null || cd "$(dirname "$0")/../services/control-plane"
if python -m pytest tests/ -v --tb=short 2>&1 | tail -20; then
  pass "Control-plane tests: passed"
else
  fail "Control-plane tests: failed"
fi

# 4. Validate .env with check_env.py
info "4. Validating .env with check_env.py"
cd /opt/mpa/M_P_A 2>/dev/null || cd "$(dirname "$0")/.."
if python scripts/check_env.py --profiles assistant,telegram,observability,evidence,backups; then
  pass ".env validation: passed"
else
  fail ".env validation: failed"
fi

# 5. Docker compose config validation
info "5. Validating docker compose config"
cd /opt/mpa/M_P_A/infra 2>/dev/null || cd "$(dirname "$0")/../infra"
if docker compose -f compose.yaml -f compose.hardened.yaml \
  --profile assistant --profile telegram --profile backups \
  --profile observability --profile evidence config >/dev/null 2>&1; then
  pass "Docker compose config: valid"
else
  fail "Docker compose config: invalid"
fi

echo ""
echo "============================================================="
echo " Local Verification Summary"
echo "   Passed: ${PASS}"
echo "   Failed: ${FAIL}"
echo "============================================================="

if [[ ${FAIL} -eq 0 ]]; then
  echo -e "\033[1;32mALL LOCAL CHECKS PASSED — Ready for VPS deployment\033[0m"
  exit 0
else
  echo -e "\033[1;31m${FAIL} CHECK(S) FAILED — Fix before deploying\033[0m"
  exit 1
fi