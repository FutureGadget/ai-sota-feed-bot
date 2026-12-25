#!/usr/bin/env bash
set -euo pipefail

msg=${1:-"chore(data): refresh runtime artifacts"}

# Stage generated runtime artifacts only
git add data web/models-data.json 2>/dev/null || true

if git diff --cached --quiet; then
  echo "No runtime data changes to commit"
  exit 0
fi

git commit -m "$msg"

branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" = "HEAD" ]; then
  branch="main"
fi

if ! git remote get-url origin >/dev/null 2>&1; then
  git push
  echo "runtime_commit_done=true"
  exit 0
fi

# A bot commit writes under web/ only files a pipeline script builds from data/,
# and the routines commit some of the same ones. On a conflict there, keep the
# version already on the branch: every deploy and the next feed run build the
# file again. A conflict in data/ is two writers of one source, so it fails.
rebase_onto_branch() {
  git pull --rebase origin "$branch" && return 0
  local conflicts file
  while mapfile -d '' -t conflicts < <(git diff --name-only --diff-filter=U -z) && [ "${#conflicts[@]}" -gt 0 ]; do
    for file in "${conflicts[@]}"; do
      if [[ "$file" != web/* ]]; then
        echo "runtime_rebase_conflict=true file=$file" >&2
        return 1
      fi
    done
    for file in "${conflicts[@]}"; do
      # In a rebase "ours" is the branch. No such version: the branch deleted it.
      if git checkout --ours -- "$file" 2>/dev/null; then
        git add -- "$file"
      else
        git rm -q --ignore-unmatch -- "$file"
      fi
      echo "runtime_rebase_kept_published=true file=$file"
    done
    GIT_EDITOR=true git rebase --continue && return 0
  done
  return 1
}

# main is busy with automated bot commits: rebase and retry the push.
pushed=false
for i in 1 2 3 4; do
  if rebase_onto_branch && git push origin "HEAD:$branch"; then
    pushed=true
    break
  else
    git rebase --abort 2>/dev/null || true
  fi
  sleep $((2 ** i))
done

if [ "$pushed" = false ]; then
  echo "runtime_push_failed=true" >&2
  exit 1
fi

echo "runtime_commit_done=true"
