#!/bin/sh
# Brings the site up to date from GitHub. Safe to run as often as you like: it does nothing when there is nothing new.
# The pages are used as they are; the workbench is restarted only when the server program itself changed.
PATH=/usr/local/bin:/usr/bin:/bin:$PATH
cd "$(dirname "$0")/.." || exit 1
old=$(git rev-parse HEAD) || exit 1
git pull -q --ff-only || { echo "$(date '+%F %T') could not pull"; exit 1; }
new=$(git rev-parse HEAD)
[ "$old" = "$new" ] && exit 0
echo "$(date '+%F %T') updated to $(git log -1 --format='%h %s')"
if git diff --name-only "$old" "$new" | grep -q '^server/'; then
  docker compose -f server/docker-compose.yml restart && echo "$(date '+%F %T') workbench restarted"
fi
