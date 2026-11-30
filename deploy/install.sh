#!/usr/bin/env bash
# Install or update Open Tutor as user services on this machine (no root).
# Usage: deploy/install.sh [git-ref]   (run from the checkout; default: current branch)
#        deploy/install.sh --prune-timer-only
#   Links and enables only the 90-day session-log prune timer. No build and no
#   restart of web or agent, so it is safe while a lesson is running.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"
if [[ ${1:-} == --prune-timer-only ]]; then
  mkdir -p ~/.config/systemd/user
  ln -sf "$repo/deploy/open-tutor-prune.service" ~/.config/systemd/user/
  ln -sf "$repo/deploy/open-tutor-prune.timer" ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable -q --now open-tutor-prune.timer
  systemctl --user list-timers --no-pager open-tutor-prune.timer
  exit 0
fi
export PATH="$HOME/.local/bin:$PATH"  # uv and npm for non-interactive (ssh) shells
if [[ -n ${1:-} ]]; then git fetch -q origin && git checkout -q "$1" && git pull -q --ff-only || true; fi
(cd server && ~/.local/bin/uv sync -q --frozen --python 3.12)
(cd server && ~/.local/bin/uv run --frozen playwright install chromium --only-shell)
(cd web && npm ci --silent && npm run -s build)
[[ -f ~/.config/open-tutor/env ]] || { echo "Missing ~/.config/open-tutor/env (see server/README.md)" >&2; exit 1; }
mkdir -p ~/.config/systemd/user
ln -sf "$repo/deploy/open-tutor-web.service" ~/.config/systemd/user/
ln -sf "$repo/deploy/open-tutor-agent.service" ~/.config/systemd/user/
ln -sf "$repo/deploy/open-tutor-prune.service" ~/.config/systemd/user/
ln -sf "$repo/deploy/open-tutor-prune.timer" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable -q --now open-tutor-web.service open-tutor-agent.service
systemctl --user enable -q --now open-tutor-prune.timer
systemctl --user restart open-tutor-web.service open-tutor-agent.service
sleep 4
curl -fsS "http://${TUTOR_BIND:-127.0.0.1}:8710/api/health" && echo
