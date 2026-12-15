# Super-MD syntax reference

mdv-studio renders standard markdown beautifully, and adds a few terminal-native
extensions for study material. Everything below renders in the viewer (and via
`mdv --print`).

## Standard markdown (upgraded)

- `# h1` / `## h2` → block markers with rules (`█`, `▌`), colorized
- `### h3+` → `▸` markers
- `**bold**`, `*italic*` and `` `code` `` → styled text, with the markers hidden
  in the viewer (`mdv --print` shows plain text)
- `[text](other.md)` → shows `text`; `<Enter>` in the viewer opens `other.md`.
  A link to a folder (`[notes](../notes/)`) opens that folder's index.
- tables → drawn as rounded boxes (rich) or aligned columns
- `> quote` → `│` gutter
- `---` → `┄` rule
- fenced code → indented panel with a divider. Nothing inside a fence is
  rendered as markdown, so `:::`, `? ... ::` and `- [ ]` inside a fence stay as typed.

## Callouts (GitHub-style)

```markdown
> [!NOTE] Title
> body lines...
```

Types: `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION` — rendered as bordered
boxes with a glyph and color. Bullets, checklists and flashcards inside a callout
work too.

## Containers

```markdown
:::tip Memory trick
body...
:::
```

Types: `note`, `info`, `tip`, `success`, `warning`, `danger`, `caution`,
`important`, `question`, `spec`, `steps` — all render as bordered boxes.

## Collapsible details (real folding)

```markdown
:::details The Calvin Cycle step by step
1. Carbon fixation
2. Reduction
:::
```

Renders as a `▾` block that **actually folds** in the viewer. The body is fully
rendered (lists, tables, bold, flashcards and checklists all work inside it).
Details start collapsed so you can self-test:

- `za` — toggle the fold under the cursor
- `<Space>o` — open all (reveal everything)
- `<Space>c` — close all (hide everything)

## Flashcards

```markdown
? What is the reactant of photosynthesis :: Carbon dioxide and water
```

Renders as a `?` question line with a `»` answer line. The question and answer
form one fold, so the answer starts hidden: `za` or `<Space>o` shows it, and
`<Space>c` hides it again.

Cards can also be drilled outside the viewer with `mdv --quiz` (see the README).
Cards written inside a code fence are ignored by the quiz.

## Checklists

```markdown
- [x] done
- [ ] todo
```

Render as `☑` / `☐`. In the viewer, put the cursor on an item and press
`<Space>x` to tick or untick it. That changes the `[ ]` / `[x]` in the source
file. A page with checklists starts with a progress line, for example
`◆ Progress ▰▰▰▱▱▱▱▱▱▱ 30%  3/10 done`, counting every item on the page.

## Progress bars

```markdown
%%progress: 65%%
```

Renders as `▰▰▰▰▰▰▱▱▱▱ 65%`.

## Headings outline

`<Space>h` lists every heading in the page. Enter on an entry jumps to it, and
`q` closes the list.

## Tips for study material

- Use `:::details` for answers you want to hide until you've tried to recall them.
- Use flashcards (`? ... :: ...`) for spaced repetition, then run `mdv --quiz`.
- Use `- [ ]` checklists in your status file and tick them from the viewer with `<Space>x`.
- Use `%%progress%%` to track how far through a chapter you are.
- Callouts (`> [!NOTE]`) highlight the things exam questions love.
- Link related notes with `[Goodwill](02_Goodwill.md)` so `<Enter>` jumps between them.
