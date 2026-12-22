# mdv-studio

A live-updating markdown study viewer for neovim with an integrated AI panel.
Fork/improvement of the original `mdv` (clean formatted pages in vim) — rebuilt
around neovim, real-time updates, and an AI that already knows what you're reading.

```
mdv FILE.md      # one note, formatted and live-updating
mdv DIR          # an index of every note in a folder (with progress and card counts)
```

The file opens as a clean formatted page (headings without `#`, bullets as dots,
tables drawn as boxes, bold and code shown without the raw markers) inside neovim.

## What makes it different

- **Real-time updates, no reload.** A background watcher re-renders the page the
  moment the source file changes on disk, and the viewer reloads in place while
  keeping your place on the page and which folds you had open. Edit the markdown in
  one window, watch the formatted page update live in the other.
- **Integrated AI panel.** Press `<Space>a` and a terminal split opens running
  [`pi`](https://github.com/earendil-works/pi) with the current document as its
  context. Press `<Space>a` again to close it.
- **Study tools built in.** Flashcard quiz with spaced repetition (`mdv --quiz`),
  checklist progress shown in the page header, ticking a checkbox in the page
  updates the source file, and a heading outline.
- **Full neovim setup** bundled (`nvim/init.lua`) — clean reading surface, no
  line-number noise, and the keymaps below.

## Keymaps (inside the viewer)

| key | action |
|---|---|
| `<Space>a` | toggle the integrated AI panel (pi, with this page as context) |
| `<Alt-a>` | close the AI panel from inside it (plain `<Space>a` is typing for pi) |
| `<Space>x` | tick or untick the checklist item under the cursor (writes the SOURCE file) |
| `<Space>h` | heading outline: a list you can jump from (Enter jumps, `q` closes it) |
| `<Enter>` | open the note or folder linked on this line (`[text](file.md)`) |
| `<Backspace>` | go back to the page you came from |
| `<Space>r` | force a re-render right now |
| `<Space>f` | file explorer of the document's folder |
| `<Space>o` / `<Space>c` | open / close all folds (reveal / hide details and flashcard answers) |
| `za` | toggle the fold under the cursor |
| `q` | quit |
| `j` `k` `/` `gg` `G` | normal vim navigation (the page is read-only) |

`<Space>x` changes only the `- [ ]` / `- [x]` marker in the file on disk. It
refuses any line that is not a checklist item, and the viewer shows the new state
within about a second.

## Study folder mode

```
mdv ~/study/01_Accountancy/notes
```

opens an index page listing each note in that folder (and its subfolders), with
its title, how many checklist items are done, and how many flashcards it has (and
how many are due). `<Enter>` on a line opens that note. `<Backspace>` goes back to
the index.

## Flashcard quiz

Write cards as `? Question :: Answer` (see [SUPERMD.md](SUPERMD.md)). Then from a
terminal:

```
mdv --quiz ~/study                 # quiz every card under the folder
mdv --quiz ~/study/01_Accountancy  # or just one subject
mdv --quiz notes/07_Debentures.md --new 10
mdv --due ~/study                  # counts only: due today, new, weak
```

The quiz shows the question, waits for Enter to show the answer, then asks
`y` (knew it) / `n` (missed it) / `q` (stop). Cards you know move to a longer
gap before you see them again (1, 2, 4, 8, 16, 32 days). Cards you miss come back
soon, and once more in the same session. Cards you have never seen come after the
due ones, capped by `--new` (default 20 per session). Progress is saved after
every card, so stopping at any point is safe.

Progress is kept in `~/.local/share/mdv-studio/srs.json`. Two environment
variables change that for testing: `MDV_SRS` sets another file, and `MDV_TODAY`
(for example `MDV_TODAY=2026-12-20`) pretends it is another day. `MDV_STUDY` sets
the default folder for `--quiz` and `--due` (default `~/study`).

## Install

```bash
./install.sh
```

This symlinks `mdv` into `~/.local/bin` and sets up a venv with `rich` for
pretty table rendering (optional — tables degrade gracefully without it).
Requires `nvim` (any recent version) and, for the AI panel, `pi` on your PATH.

## Command summary

```
mdv FILE.md | DIR           open the viewer (folder = index)
mdv --print FILE_OR_DIR     render to stdout, no viewer
mdv --quiz [PATH ...] [--new N]   flashcard quiz
mdv --due [PATH ...]        flashcard counts
mdv --toggle SRC LINE       tick/untick the checklist item on a line (used by <Space>x)
```

## Usage notes

- The viewer buffer is read-only. The only thing that writes to your notes is
  `<Space>x`, and it changes just the checkbox on the line you ticked.
- Live updates work in both directions of workflow: edit the source elsewhere
  (or have an AI edit it) and the page follows along.
- `mdv --print FILE.md` still works for piping/rendering to stdout.
- The watcher process exits automatically when you quit the viewer, and the
  temporary views are removed then.

## Tests

```bash
python3 -m unittest
```

These cover rendering, links, the quiz, ticking checkboxes and live updates. They use
temporary folders only, never your notes or your flashcard progress. The neovim side
(folds, keymaps, AI panel) is checked by hand.

## Repo layout

```
mdv-studio/
├── mdv              # the launcher (python, single file)
├── nvim/init.lua    # bundled neovim setup
├── SUPERMD.md       # Super-MD syntax reference
├── test_mdv.py      # tests
└── install.sh
```
