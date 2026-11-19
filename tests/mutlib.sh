# Shared mutant runner, sourced by comet_mutations.sh, review_mutations.sh, keep_bg_mutations.sh and
# padding_mutations.sh. One mutant = one exact-once anchor replacement in one file.
#
# Each mutant ends in exactly one of three outcomes:
#   KILLED         a named test FAILed on an assertion
#   SURVIVED       no test failed
#   HARNESS ERROR  the result proves nothing about the tests:
#                    - dead anchor (matched 0 or 2+ times),
#                    - type-only (the mutant does not typecheck: tsc would kill it, not a test),
#                    - build failure,
#                    - crash (every FAIL is an unexpected exception, tagged HARNESS-ERROR by the suite).
# Counters: MUT_KILLED, MUT_SURVIVED, MUT_HARNESS. mut_summary prints them and returns 1 unless
# survivors and harness errors are both 0.
MUT_KILLED=0; MUT_SURVIVED=0; MUT_HARNESS=0

mut_refuse_dirty() {
  [ -z "$(git status --porcelain -- src capabilities.json)" ] || { echo "REFUSE: src or capabilities.json is not clean"; exit 2; }
}

# mutrun NAME FILE SUITE_PY ONLY(comma list or empty) ANCHOR REPLACEMENT RESULT_JSON
mutrun() {
  local name="$1" file="$2" suite="$3" only="$4" anchor="$5" repl="$6" result="$7"
  if ! python3 - "$file" "$anchor" "$repl" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
if s.count(a) != 1:
    print(f'anchor matched {s.count(a)} times', file=sys.stderr)
    sys.exit(1)
open(p, 'w').write(s.replace(a, r))
PY
  then
    echo "== MUTATION $name: HARNESS ERROR dead anchor"; MUT_HARNESS=$((MUT_HARNESS + 1)); return
  fi
  if ! npx tsc --noEmit -p tsconfig.json > /dev/null 2>&1; then
    git checkout -- "$file"
    echo "== MUTATION $name: HARNESS ERROR type-only (the mutant does not typecheck)"; MUT_HARNESS=$((MUT_HARNESS + 1)); return
  fi
  if ! node "$HERE/build.cjs" > /dev/null 2>&1; then
    git checkout -- "$file"
    echo "== MUTATION $name: HARNESS ERROR build failed"; MUT_HARNESS=$((MUT_HARNESS + 1)); return
  fi
  local out
  out=$(NVT_ONLY="$only" python3 -B "$HERE/$suite" "$result" 2>&1)
  git checkout -- "$file"
  echo "== MUTATION $name${only:+ ($only)}"
  echo "$out" | grep -E '^FAIL|passed,' | cut -c1-240
  if echo "$out" | grep '^FAIL' | grep -vq 'HARNESS-ERROR'; then
    MUT_KILLED=$((MUT_KILLED + 1))
  elif echo "$out" | grep -q '^FAIL'; then
    echo "MUTATION $name: HARNESS ERROR crash (only unexpected exceptions, no assertion failed)"; MUT_HARNESS=$((MUT_HARNESS + 1))
  else
    echo "MUTATION $name: THE TESTS DID NOT NOTICE"; MUT_SURVIVED=$((MUT_SURVIVED + 1))
  fi
}

mut_summary() {
  local label="$1"
  node "$HERE/build.cjs" > /dev/null 2>&1
  local clean="src clean after mutations"
  [ -z "$(git status --porcelain -- src capabilities.json)" ] || { clean="SRC DIRTY"; MUT_HARNESS=$((MUT_HARNESS + 1)); }
  echo "$clean"
  echo "MUTANTS $label: $((MUT_KILLED + MUT_SURVIVED + MUT_HARNESS)) run, $MUT_KILLED killed, $MUT_SURVIVED survived, $MUT_HARNESS harness errors"
  [ "$MUT_SURVIVED" -eq 0 ] && [ "$MUT_HARNESS" -eq 0 ]
}
