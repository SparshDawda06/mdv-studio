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
| `<Space>s` | toggle the study agent (`mdv --agent`; `<Alt-s>` closes it from inside) |
| `<Space>t` | stop the study timer, or start one (asks for the subject) |
| `<Space>r` | force a re-render right now |
| `<Space>f` | file explorer of the document's folder |
| `<Space>o` / `<Space>c` | open / close all folds (reveal / hide details and flashcard answers) |
| `za` | toggle the fold under the cursor |
| `q` | quit |
| `j` `k` `/` `gg` `G` | normal vim navigation (the page is read-only) |

`<Space>x` changes only the `- [ ]` / `- [x]` marker in the file on disk. It
refuses any line that is not a checklist item, and the viewer shows the new state
within about a second.

## Study desk

```
mdv --desk            # open the desk; it keeps itself up to date while open
mdv --desk --print    # the same page as plain text
```

The desk is one page built from `~/study`:

- **Right now:** the running timer and the time studied today.
- **Board exam countdown:** the next board exam and the days left, then one row per subject
  in exam order: exam date, days left, groups left, finish-by date and a status. Under the
  table, one line per subject says the pace needed (hours a day from the plan's hours per
  group times the groups still unticked, over the days to finish-by), the days left to revise
  and the next paper. Statuses: *on track*, *later* (its study window has not started),
  *behind* (needs more hours a day than the plan's 3), *late* (past finish-by), *danger*
  (past the latest safe date), *today*, *over*. It also lists the gaps between exams.
  Exam dates come from the Exam column of `07_COMPLETION_PLAN.md`; the study-desk export is
  only a fallback, and the page warns when the two disagree. `mdv --board` prints this part alone.
- **Today:** the main work for today's window in `00_Plan/07_COMPLETION_PLAN.md`, the next
  unticked group in `00_Plan/02_STATUS.md`, today's study-desk plan if there is one, and drills
  (flashcards due, mistakes due for a redo, papers in the next 14 days).
- **Progress per subject:** groups ticked, finish-by date, days left, hours timed.
- **Time by subject, the last 7 days, mistakes.**
- **Recorded mocks:** test and mock marks, newest first, from `mdv --mock` and from the website.

Website numbers come from the study-desk export in `09_Study_Desk_Data/study_desk_export.json`.
When the export is more than a day old, or the last session in it is old, the page says so and
shows the refresh command (`python3 ~/study/_tools/export_study_desk.py`).

| Do this | Command |
|---|---|
| Start timing a subject | `mdv --start maths Ch 5` |
| Stop and log it | `mdv --stop` |
| What is running, time today | `mdv --timer` |
| Pomodoro blocks with breaks | `mdv --pomo accounts --work 50 --break 10 --rounds 3` |
| Log time you did not time | `mdv --log eco 40 Money and banking` |
| Log a mistake (redo in 3 days) | `mdv --mistake accounts concept "what went wrong" --chapter Goodwill` |
| See mistake patterns and drills | `mdv --mistakes` (or `mdv --mistakes accounts`) |
| A redo came out right | `mdv --fix-mistake 2` (number from the open list; adds a check a week later) |
| Record a test or mock mark | `mdv --mock accounts 2026-12-18 "Book 2 test" 31/40 --minutes 90` |
| List chapter groups and numbers | `mdv --chapters accounts` |
| Tick a finished chapter group | `mdv --tick-chapter accounts 2 --said "I finished Goodwill"` |

Subjects: `accounts`, `maths`, `english`, `eco`, `bst` (and `other` for time). Mistake types:
`concept`, `careless`, `time`, `reading`. Time on this PC is kept in
`09_Study_Desk_Data/mdv_timer.json`. Stopping a timer that ran more than 4 hours prints a warning,
in case it was left running; the full time is still logged. Mistakes are in
`00_Plan/MISTAKES.md`; test and mock marks in `00_Plan/MOCK_LOG.md` (also on the TUI Board and
History tabs); every chapter tick, with the words that asked for it, in `00_Plan/TICK_LOG.md`. A tick changes only that one checkbox.

### Mistake patterns and drills

`mdv --mistakes` reads every logged mistake: this PC's `00_Plan/MISTAKES.md`, the study-desk
mistakes table, wrong answers in study-desk practice and past-paper questions that lost marks
(all from the export). It prints:

- counts by subject, by type and by source;
- patterns: chapters with two or more mistakes (weak spots), overdue redos, a mistake that came
  back after it was fixed, one type that leads (40% or more and ahead of the rest), one subject
  with half the log, and words that keep coming up;
- drills, most urgent first, one per weak spot. A drill first asks for the redos that are due,
  then a set that fits the main type of mistake (concept: reread the notes and write the rule from
  memory; careless: slow redo with a check after each step; time: a timed set at board pace;
  reading: underline the ask first). It names the real notes and the chapter drill set in
  `question_bank/drills/` (the same set study-desk Practice shows), or the question bank, of that
  chapter, and gives the `mdv --start` line to time it. A habit drill closes the list when one
  type leads.

A mistake logged without `--chapter` gets its chapter guessed from its words (02_STATUS.md groups
first, then note headings); the report says how many were guessed. The report never changes the
log. With nothing logged it says so and suggests no drills. The desk page shows the first four
drills, and the TUI Practice tab shows the patterns and drills.

One right redo is not proof yet. `mdv --fix-mistake N` (or `f` on the TUI Practice tab) ticks the
line and adds a `check again:` line due a week later; ticking that one ends it. Check-again lines
show as drills when due but are not counted as new mistakes in the patterns.

## Study agent

```
mdv --agent                      # talk to it (or Space s inside the viewer)
mdv --agent --print "what now?"  # one answer, then exit
mdv --agent --dry-run            # show the pi command it would run
```

The agent is `pi` on the local qwen4 model, started in `~/study` with the brief in
[agent/STUDY_AGENT.md](agent/STUDY_AGENT.md) and a short "right now" summary of the desk. It can
read and change notes and plan files, log time and mistakes, start and stop the timer, and tick a
chapter group only when told in the chat that it is finished (through `mdv --tick-chapter`, with
the words quoted). It reads study-desk through its MCP server and writes there only when asked.
Before each session every `00_Plan/*.md` file is copied to
`~/.local/share/mdv-studio/backups/` (the newest 30 copies are kept).

`MDV_PI` picks the pi program (default `~/.local/bin/pi`, then `pi` on PATH).

All chats share one Qwen, so a question can stand in line for minutes. The agent waits up to
an hour. With `--print` a line on stderr says every minute that it still waits, and says why when no
answer comes. A time limit around it (`timeout 120 mdv --agent --print ...`) ends the wait, which is
no fault of pi or its add-ons. The agent always uses its own pi settings (`~/.pi/agent`), also when
it is started from inside another pi chat such as the orch home page. With `--print` and in the panel
of `mdv --tui` it asks back in its answer, because pi's question form needs pi's own screen.

## Terminal study desk (`mdv --tui`)

Six tabs, the same screens as the study-desk website: Study, Plan, Board, History, Practice and
Library. It is in colour: green for done, yellow for due, red for late, with coloured progress
bars. While a timer runs, the Study tab and the tab bar show a stopwatch counting every second.

| Keys | What they do |
|---|---|
| `h` `l`, arrows, Tab | previous and next tab |
| `j` `k`, arrows, PgUp PgDn | scroll (on Library: move the selection) |
| `g` `G` | top and bottom |
| `1`-`5` `x` `p` `L` | Study: start a subject, stop, pomodoro, log minutes |
| `t` / `f` `m` `c` | Plan: tick a group / Practice: fix or log a mistake, quiz |
| `s` `o` | Practice: start the timer for a drill, open its notes |
| `a` | open or close the AI panel |
| `A` | the full interactive agent, then back to the TUI |
| `?` `q` | all keys, quit |

The Board tab shows the same countdown as the desk (next exam, days left, gaps between
exams, pace and status per subject), a week-by-week strip from this week to the last exam
(━ chapters, · revision, P a paper, ◆ the exam) and the papers in the next 21 days.

The AI panel opens on the right of any tab. It runs the study agent (pi on qwen4, same brief)
with the text of the tab you are looking at, so "what should I do with this?" works. Type a
question after pressing `i` (or Enter) and send it with Enter. The answer streams in while the TUI keeps running. Commands the agent
runs show as `ran bash: ...`. Follow-ups stay in one conversation (kept in
`~/.local/share/mdv-studio/tui-sessions`, apart from `mdv --agent` chats). `K` stops an answer,
`N` starts a new conversation, `[` and `]` scroll the panel.

After 20 seconds without a word the panel says that Qwen is busy, and with which chat when that is
known. It keeps waiting; your question keeps its place in the line. When Qwen is away (its engine is
paused, or the gateway is off) or an answer breaks off, the panel shows the reason and puts your
question back in the input line: Enter opens it, Enter again sends it. A question you send while
another answer is running also stays there. When the agent had already run a command for the question,
the panel tells you to ask it to go on instead, so that nothing is logged twice.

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
mdv --desk [--print]        the study desk
mdv --board                 board exam countdown only
mdv --start SUBJECT [topic] | --stop | --timer
mdv --pomo SUBJECT [topic] [--work 50] [--break 10] [--rounds 4]
mdv --log SUBJECT MINUTES [topic]
mdv --mistake SUBJECT TYPE "text" [--chapter NAME]
mdv --mistakes [SUBJECT]
mdv --fix-mistake N
mdv --mock SUBJECT YYYY-MM-DD "title" MARKS/MAX [--minutes N]
mdv --chapters [SUBJECT]    list chapter groups (read only)
mdv --tick-chapter SUBJECT NUMBER_OR_TEXT --said "..."   (and --untick-chapter)
mdv --agent [--print] [--dry-run] [message]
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
temporary folders only, never your notes or your flashcard progress. `test_agent.py` runs the real pi
against a small stand-in for the model, so it never asks Qwen. The neovim side
(folds, keymaps, AI panel) is checked by hand.

## Repo layout

```
mdv-studio/
├── mdv              # the launcher (python, single file)
├── nvim/init.lua    # bundled neovim setup
├── agent/STUDY_AGENT.md  # the study agent's brief
├── SUPERMD.md       # Super-MD syntax reference
├── test_mdv.py      # tests
└── install.sh
```
