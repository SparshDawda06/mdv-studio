# Super-MD syntax reference

mdv-studio renders standard markdown beautifully, and adds a few terminal-native
extensions for study material. Everything below renders in the viewer (and via
`mdv --print`).

## Standard markdown (upgraded)

- `# h1` / `## h2` → block markers with rules (`█`, `▌`), colorized
- `### h3+` → `▸` markers
- tables → drawn as rounded boxes (rich) or aligned columns
- `> quote` → `│` gutter
- `---` → `┄` rule
- fenced code → indented panel with a divider

## Callouts (GitHub-style)

```markdown
> [!NOTE] Title
> body lines...
```

Types: `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, `CAUTION` — rendered as bordered
boxes with a glyph and color.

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

Renders as a `▾` block that **actually folds** in the viewer. Details start
collapsed so you can self-test:

- `za` — toggle the fold under the cursor
- `<Space>o` — open all (reveal everything)
- `<Space>c` — close all (hide everything)

## Flashcards

```markdown
? What is the reactant of photosynthesis :: Carbon dioxide and water
```

Renders as a `?` question line with a `»` answer line. Pair with folding or
`<Space>o`/`<Space>c` to quiz yourself.

## Checklists

```markdown
- [x] done
- [ ] todo
```

Render as `☑` / `☐`.

## Progress bars

```markdown
%%progress: 65%%
```

Renders as `▰▰▰▰▰▰▱▱▱▱ 65%`.

## Tips for study material

- Use `:::details` for answers you want to hide until you've tried to recall them.
- Use flashcards (`? ... :: ...`) for spaced repetition inside a doc.
- Use `%%progress%%` to track how far through a chapter you are.
- Callouts (`> [!NOTE]`) highlight the things exam questions love.