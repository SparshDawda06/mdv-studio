# mdv-studio

A live-updating markdown study viewer for neovim with an integrated AI panel.
Fork/improvement of the original `mdv` (clean formatted pages in vim) — rebuilt
around neovim, real-time updates, and an AI that already knows what you're reading.

```
mdv FILE.md
```

That's it. The file opens as a clean formatted page (headings without `#`, bullets
as dots, tables drawn as boxes) inside neovim.

## What makes it different

- **Real-time updates, no reload.** A background watcher re-renders the page the
  moment the source file changes on disk, and the viewer reloads in place while
  keeping your place on the page. Edit the markdown in one window, watch the
  formatted page update live in the other.
- **Integrated AI panel** — press `<Space>a` and a terminal split opens running
  [`pi`](https://github.com/earendil-works/pi) with the current document as its
  context. It can read, search, and explore the whole folder — no second terminal,
  no copy-pasting context. Press `<Space>a` again to close it.
- **Full neovim setup** bundled (`nvim/init.lua`) — clean reading surface, no
  line-number noise, scrollbind, and the keymaps below.

## Keymaps

| key | action |
|---|---|
| `<Space>a` | toggle the integrated AI panel (pi, with this doc as context) |
| `<Space>r` | force a re-render right now |
| `<Space>f` | file explorer of the document's folder |
| `<Space>o` / `<Space>c` | open / close all folds (reveal / hide details & answers) |
| `za` | toggle the fold under the cursor |
| `q` | quit |
| `j` `k` `/` `gg` `G` | normal vim navigation (page is read-only) |

## Super-MD

mdv-studio renders standard markdown beautifully *and* supports terminal-native
extensions for study material — callouts, collapsible flashcards with real
folding, checklists, progress bars, and more. See [SUPERMD.md](SUPERMD.md).

## Install

```bash
./install.sh
```

This symlinks `mdv` into `~/.local/bin` and sets up a venv with `rich` for
pretty table rendering (optional — tables degrade gracefully without it).
Requires `nvim` (any recent version) and, for the AI panel, `pi` on your PATH.

## Usage notes

- The viewer buffer is read-only (`-R`); the source file is never touched.
- Live updates work in both directions of workflow: edit the source elsewhere
  (or have an AI edit it) and the page follows along.
- `mdv --print FILE.md` still works for piping/rendering to stdout.
- The watcher process exits automatically when you quit the viewer.

## Repo layout

```
mdv-studio/
├── mdv              # the launcher (python, single file)
├── nvim/init.lua    # bundled neovim setup
└── install.sh
```