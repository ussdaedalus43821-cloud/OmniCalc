#!/usr/bin/env bash
# Put a built site on the gh-pages branch (used by .github/workflows/pages.yml).
#
#   GH_TOKEN=... GITHUB_REPOSITORY=owner/repo GITHUB_SHA=... bash tools/publish_pages.sh web/dist
#   PUBLISH_REMOTE=/tmp/site.git bash tools/publish_pages.sh web/dist   # try it locally
#
# Adds one ordinary commit to gh-pages (creating the branch the first time),
# so unchanged files such as Pyodide's runtime are stored once. Nothing is
# force-pushed. Does nothing when the build is identical to what's live.
set -euo pipefail

dist="$(cd "$1" && pwd)"
test -f "$dist/manifest.json" || { echo "publish_pages: $dist is not a build (no manifest.json)"; exit 1; }
test -f "$dist/.nojekyll" || { echo "publish_pages: $dist has no .nojekyll"; exit 1; }

site="${RUNNER_TEMP:-/tmp}/omnicalc-gh-pages"
# PUBLISH_REMOTE overrides the target (a local bare repo, for trying it out).
remote="${PUBLISH_REMOTE:-https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git}"
test ! -e "$site" || { echo "publish_pages: $site already exists"; exit 1; }

if git ls-remote --exit-code --heads "$remote" gh-pages >/dev/null; then
  git clone --quiet --depth 1 --branch gh-pages "$remote" "$site"
  # Clear the old site, keeping the checkout's own .git folder.
  find "$site" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf -- {} +
else
  mkdir -p "$site"
  git -C "$site" init --quiet --initial-branch=gh-pages
  git -C "$site" remote add origin "$remote"
fi

cp -R "$dist/." "$site/"
cd "$site"
git add --all
if git diff --cached --quiet; then
  echo "publish_pages: the live site is already this build"
  exit 0
fi
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "Publish the website from ${GITHUB_SHA:-a local build}"
git push --quiet origin gh-pages
echo "publish_pages: published $(git rev-parse --short HEAD) to gh-pages"
