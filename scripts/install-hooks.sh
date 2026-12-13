#!/bin/bash
# Installs the git hooks: pre-commit refuses a commit on main, and pre-push
# runs the root gate (scripts/gate.py) before every push.
set -e

hooks=$(git -C "$(dirname "$0")" rev-parse --path-format=absolute --git-common-dir)/hooks
mkdir -p "$hooks"

cat > "$hooks/pre-commit" << 'EOF'
#!/bin/bash
if [ "$(git branch --show-current)" = main ]; then
  echo "main takes changes only through a pull request. Commit on a branch from origin/main." >&2
  exit 1
fi
EOF

cat > "$hooks/pre-push" << 'EOF'
#!/bin/bash
set -e
echo "Running the root gate (scripts/gate.py) before the push."
python3 "$(git rev-parse --show-toplevel)/scripts/gate.py"
EOF

chmod +x "$hooks/pre-commit" "$hooks/pre-push"
echo "Hooks installed: $hooks/pre-commit, $hooks/pre-push"
