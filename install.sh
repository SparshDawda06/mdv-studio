#!/usr/bin/env bash
# install mdv-studio: symlink the launcher into ~/.local/bin and prep the rich venv.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin"
ln -sf "$HERE/mdv" "$HOME/.local/bin/mdv"
chmod +x "$HERE/mdv"

# optional: venv with rich for pretty table rendering
VENV="$HOME/.local/share/mdv-studio-venv"
if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV" 2>/dev/null || true
fi
if [ -x "$VENV/bin/pip" ]; then
  "$VENV/bin/pip" install -q rich 2>/dev/null || true
fi

echo "mdv-studio installed."
echo "  launcher: $HOME/.local/bin/mdv -> $HERE/mdv"
echo "  rich venv: $VENV (optional pretty tables)"
echo "try it:  mdv path/to/anything.md"