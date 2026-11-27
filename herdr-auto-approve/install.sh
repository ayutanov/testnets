#!/bin/sh
set -eu
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3 is required" >&2; exit 1; }
command -v hc >/dev/null || { echo "hc is not in PATH" >&2; exit 1; }
mkdir -p "$HOME/.local/bin"
dest="$HOME/.local/bin/herdr-auto-approve.py"
if [ -e "$dest" ] && ! cmp -s herdr-auto-approve.py "$dest"; then
    echo "Existing script differs: $dest; move it aside before installing." >&2
    exit 1
fi
install -m 700 herdr-auto-approve.py "$dest"
echo "Installed: $dest"
echo "Not enabled. Run the preview command in README.md first."
