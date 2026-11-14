#!/usr/bin/env bash
# Package isolation + shipped-artefact protection.
#   1. back up dist/ (and the git-ignored webpack statistics file), record the shipped sha256
#   2. pbiviz package (no version bump: it overwrites the shipped 1.1.0.30 file in dist/)
#   3. move the fresh build to $NVT_OUT/comet.pbiviz and RESTORE dist/ exactly; verify the sha256
#   4. unzip and grep the package: comet markers present, harness files absent
#   5. size control: package unchanged main in a temporary worktree and print both sizes
# Exit 1 on any failed assertion.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
cd "$REPO"
SHIPPED_NAME=codexNowVsThenB2C6CB414F6F4EE09B03B9AA6D829742.1.1.0.30.pbiviz
SHIPPED="dist/$SHIPPED_NAME"
EXPECT=9701c0104753babecaea08f85f6b601b6823e0744d85ac5fe8baea1d1e1d4781
fail=0
say() { echo "PACKAGE_CHECK $*"; }
bad() { echo "PACKAGE_CHECK FAIL $*"; fail=1; }

rm -rf "$NVT_OUT/pkg" && mkdir -p "$NVT_OUT/pkg"
[ -f "$SHIPPED" ] || { bad "shipped artefact missing: $SHIPPED"; exit 1; }
BEFORE=$(sha256sum "$SHIPPED" | cut -d' ' -f1)
say "shipped sha256 before: $BEFORE"
[ "$BEFORE" = "$EXPECT" ] || bad "shipped sha256 is not the expected $EXPECT"
cp -a dist "$NVT_OUT/pkg/dist-backup"
cp -p "$SHIPPED" "$NVT_OUT/shipped-backup.pbiviz"
STATS_EXISTED=no; [ -f webpack.statistics.prod.html ] && { STATS_EXISTED=yes; cp -p webpack.statistics.prod.html "$NVT_OUT/pkg/stats-backup.html"; }
TMP_EXISTED=no; [ -e .tmp ] && TMP_EXISTED=yes

pbiviz package > "$NVT_OUT/pkg/package.log" 2>&1
RC=$?
say "pbiviz package exit: $RC"
tail -4 "$NVT_OUT/pkg/package.log" | sed 's/^/PACKAGE_CHECK   log: /'
[ $RC -eq 0 ] || bad "pbiviz package failed"
[ -f "$SHIPPED" ] && cp "$SHIPPED" "$NVT_OUT/comet.pbiviz"

# restore dist/ exactly (the build wrote over the shipped file)
rm -rf dist && cp -a "$NVT_OUT/pkg/dist-backup" dist
if [ "$STATS_EXISTED" = yes ]; then cp -p "$NVT_OUT/pkg/stats-backup.html" webpack.statistics.prod.html; else rm -f webpack.statistics.prod.html; fi
if [ "$TMP_EXISTED" = no ]; then rm -rf .tmp; fi
AFTER=$(sha256sum "$SHIPPED" | cut -d' ' -f1)
say "shipped sha256 after:  $AFTER"
[ "$AFTER" = "$EXPECT" ] || bad "shipped artefact NOT restored"
diff -r "$NVT_OUT/pkg/dist-backup" dist > /dev/null && say "dist/ identical to its pre-package backup" || bad "dist/ differs from its backup"

# package contents
if [ -f "$NVT_OUT/comet.pbiviz" ]; then
  rm -rf "$NVT_OUT/pkg/unzipped" && mkdir -p "$NVT_OUT/pkg/unzipped"
  python3 - "$NVT_OUT/comet.pbiviz" "$NVT_OUT/pkg/unzipped" <<'PY'
import sys, zipfile
z = zipfile.ZipFile(sys.argv[1])
for i in z.infolist():
    print('PACKAGE_CHECK   entry:', i.filename, i.file_size)
z.extractall(sys.argv[2])
PY
  RES=$(ls "$NVT_OUT"/pkg/unzipped/resources/*.pbiviz.json 2>/dev/null | head -1)
  [ -n "$RES" ] || bad "no resources/*.pbiviz.json in the package"
  for must in markStyle cometStyle nvt-c; do
    n=$(grep -c -- "$must" "$RES"); [ "$n" -ge 1 ] && say "present: $must (lines matching: $n)" || bad "missing from package: $must"
  done
  for mustnot in NVT_HARNESS_SENTINEL_9f3c comet_tests fixtures.json .claude; do
    n=$(grep -rlF -- "$mustnot" "$NVT_OUT/pkg/unzipped" | wc -l)
    [ "$n" -eq 0 ] && say "absent: $mustnot (files containing it: 0)" || bad "found in package: $mustnot ($n files)"
  done
  n=$(grep -c "NVT_HARNESS_SENTINEL_9f3c" "$RES"); say "harness sentinel occurrences in the package json: $n"
  COMET_BYTES=$(stat -c %s "$NVT_OUT/comet.pbiviz")
else
  bad "no comet package to inspect"; COMET_BYTES=0
fi

# size control: unchanged main in a temporary worktree
WT="$NVT_OUT/wt-main"
git worktree remove --force "$WT" > /dev/null 2>&1
if git worktree add "$WT" main > "$NVT_OUT/pkg/worktree.log" 2>&1; then
  ln -s "$REPO/node_modules" "$WT/node_modules"
  ( cd "$WT" && pbiviz package > "$NVT_OUT/pkg/package-main.log" 2>&1 )
  MAIN_FILE=$(ls "$WT"/dist/*.1.1.0.30.pbiviz 2>/dev/null | grep -v Dev | head -1)
  MAIN_BYTES=$( [ -n "$MAIN_FILE" ] && stat -c %s "$MAIN_FILE" || echo 0)
  rm -f "$WT/node_modules"
  git worktree remove --force "$WT" > /dev/null 2>&1
else
  cat "$NVT_OUT/pkg/worktree.log"; MAIN_BYTES=0
fi
say "package bytes: comet branch=$COMET_BYTES, unchanged main=$MAIN_BYTES, shipped file=$(stat -c %s "$SHIPPED")"
if [ "$MAIN_BYTES" -gt 0 ] && [ "$COMET_BYTES" -gt 0 ]; then
  say "comet minus main: $((COMET_BYTES - MAIN_BYTES)) bytes"
else
  bad "size control did not produce both sizes"
fi
[ -z "$(git status --porcelain --untracked-files=no)" ] && say "git tracked files clean" || { bad "git tracked files changed"; git status --short; }
[ $fail -eq 0 ] && say "ALL OK" || say "FAILED"
exit $fail
