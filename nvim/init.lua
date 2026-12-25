-- mdv-studio neovim setup
-- A clean, live-updating markdown study page with an integrated AI panel.
-- Loaded automatically by the `mdv` launcher via `nvim -u`.
-- Each viewer buffer keeps its own state (source path, line map, folds), so
-- several notes can be opened one after another from an index.

vim.g.mapleader = ' '

local bin = vim.env.MDV_BIN or 'mdv'   -- the launcher
local tmpdir = vim.env.MDV_DIR         -- holds the rendered views; removed on exit

-- ---------------------------------------------------------------- highlights

local function define_highlights()
  local hl = vim.api.nvim_set_hl
  hl(0, 'MDVh1', { bold = true, fg = '#7dd3fc' })          -- █ heading 1
  hl(0, 'MDVrule1', { fg = '#38bdf8' })                     -- ═ rule
  hl(0, 'MDVh2', { bold = true, fg = '#fcd34d' })          -- ▌ heading 2
  hl(0, 'MDVrule2', { fg = '#f59e0b' })                     -- ─ rule
  hl(0, 'MDVh3', { bold = true, fg = '#86efac' })          -- ▸ heading 3
  hl(0, 'MDVbox', { fg = '#64748b' })                       -- ╭ │ ╰ callout borders
  hl(0, 'MDVboxTitle', { bold = true, fg = '#a5b4fc' })    -- callout title line
  hl(0, 'MDVdone', { fg = '#4ade80' })                      -- ☑ checked
  hl(0, 'MDVtodo', { fg = '#94a3b8' })                      -- ☐ unchecked
  hl(0, 'MDVprog', { fg = '#22d3ee' })                      -- ▰▱ progress
  hl(0, 'MDVdetails', { bold = true, fg = '#c4b5fd' })     -- ▾ details header
  hl(0, 'MDVq', { bold = true, fg = '#fbbf24' })           -- ? question
  hl(0, 'MDVa', { fg = '#93c5fd' })                         -- » answer
  hl(0, 'MDVhr', { fg = '#475569' })                        -- ┄ rule
  hl(0, 'MDVbold', { bold = true, fg = '#f8fafc' })        -- **bold**
  hl(0, 'MDVitalic', { italic = true })                     -- *italic*
  hl(0, 'MDVcode', { fg = '#fde68a', bg = '#1e293b' })     -- `code`
end
define_highlights()

-- Markers written by the renderer around bold, italic and code spans. They are
-- hidden (concealed) in the viewer and only the styled text is shown.
local nr = vim.fn.nr2char
local BO, BC, IO, IC, CO, CC = nr(0xE000), nr(0xE001), nr(0xE002), nr(0xE003), nr(0xE004), nr(0xE005)
local SENTINEL_PAT = table.concat({ BO, BC, IO, IC, CO, CC }, '\\|')

-- per viewer buffer: { meta = sidecar data, open = folds open before a reload,
--                      cursor = cursor before a reload }
local state = {}

local function load_meta(buf)
  local f = io.open(vim.api.nvim_buf_get_name(buf) .. '.json', 'r')
  if not f then return nil end
  local txt = f:read('*a')
  f:close()
  local ok, meta = pcall(vim.fn.json_decode, txt)
  if not ok or type(meta) ~= 'table' then return nil end
  meta.checkset = {}
  for _, l in ipairs(meta.checks or {}) do meta.checkset[l] = true end
  return meta
end

local function highlight(win)
  vim.api.nvim_win_call(win, function()
    vim.fn.clearmatches()
    local function m(pat, group, extra)
      if extra then
        vim.fn.matchadd(group, pat, 10, -1, extra)
      else
        vim.fn.matchadd(group, pat, 10, -1, vim.empty_dict())
      end
    end
    m('^█ ', 'MDVh1')                              -- █ h1
    m('^═+$', 'MDVrule1')                           -- ═ rule
    m('^▌ ', 'MDVh2')                              -- ▌ h2
    m('^─+$', 'MDVrule2')                           -- ─ rule
    m('^▸ ', 'MDVh3')                              -- ▸ h3
    m('^╭─.*·.*$', 'MDVboxTitle')                  -- ╭─ ✦ TITLE · ...
    m('^[╭│╰]', 'MDVbox')                          -- box borders
    m('^☑', 'MDVdone')                             -- ☑
    m('^☐', 'MDVtodo')                             -- ☐
    m('^[▰▱]', 'MDVprog')                          -- ▰▱ progress
    m('^◆ Progress', 'MDVprog')                    -- checklist progress header
    m('^▾ ', 'MDVdetails')                         -- ▾ details
    m('^\\? ', 'MDVq')                              -- ? question
    m('^» ', 'MDVa')                               -- » answer
    m('^┄+$', 'MDVhr')                             -- ┄ hr
    m(SENTINEL_PAT, 'Conceal', { conceal = '' })   -- hide the span markers
    m(BO .. '\\zs.\\{-}\\ze' .. BC, 'MDVbold')
    m(IO .. '\\zs.\\{-}\\ze' .. IC, 'MDVitalic')
    m(CO .. '\\zs.\\{-}\\ze' .. CC, 'MDVcode')
  end)
end

-- ---------------------------------------------------------------- folds

-- Details blocks and flashcards are real folds, collapsed by default so you can
-- self-test. <leader>o opens all, <leader>c closes all, za toggles one.
local function snapshot_open(win, meta)
  local open = {}
  vim.api.nvim_win_call(win, function()
    for _, f in ipairs(meta.folds or {}) do
      if f[2] > f[1] and vim.fn.foldclosed(f[1]) == -1 then
        open[vim.fn.getline(f[1])] = true
      end
    end
  end)
  return open
end

local function apply_folds(win, meta, open_before)
  vim.api.nvim_win_call(win, function()
    vim.cmd('silent! normal! zE')
    local folds = {}
    for _, f in ipairs(meta.folds or {}) do table.insert(folds, f) end
    -- outer folds first, so inner ones nest inside them
    table.sort(folds, function(a, b)
      if a[1] ~= b[1] then return a[1] < b[1] end
      return a[2] > b[2]
    end)
    for _, f in ipairs(folds) do
      if f[2] > f[1] then vim.cmd(string.format('silent! %d,%dfold', f[1], f[2])) end
    end
    vim.cmd('silent! normal! zM')
    -- keep folds the reader had open before a live reload
    for _, f in ipairs(folds) do
      if open_before and open_before[vim.fn.getline(f[1])] then
        vim.cmd(string.format('silent! %dfoldopen', f[1]))
      end
    end
  end)
end

-- ---------------------------------------------------------------- viewer buffer

local function setup_window_options()
  vim.wo.wrap = true
  vim.wo.linebreak = true
  vim.wo.number = false
  vim.wo.relativenumber = false
  vim.wo.signcolumn = 'no'
  vim.wo.cursorline = false
  vim.wo.colorcolumn = ''
  vim.wo.spell = false
  vim.wo.conceallevel = 2       -- hide the bold/italic/code markers
  vim.wo.concealcursor = ''
  vim.wo.list = false
  vim.wo.foldmethod = 'manual'
  vim.wo.foldlevel = 0
  vim.wo.foldtext = 'getline(v:foldstart)." ⋯"'
  vim.opt_local.readonly = true
  vim.opt_local.modifiable = false
  vim.opt_local.autoread = true
  vim.opt_local.scrollbind = true
end

-- Current source file (or folder) of the page in this buffer.
local function current_src()
  local st = state[vim.api.nvim_get_current_buf()]
  if st and st.meta and st.meta.src then return st.meta.src end
  return vim.env.MDV_SOURCE
end

local function current_meta()
  local st = state[vim.api.nvim_get_current_buf()]
  return st and st.meta
end

local function open_view(target)
  if not tmpdir then
    vim.notify('mdv: no temp folder (start the viewer with `mdv`)', vim.log.levels.ERROR)
    return
  end
  vim.g.mdv_count = (vim.g.mdv_count or 0) + 1
  local clean = target:gsub('/+$', '')
  local base = vim.fn.fnamemodify(clean, ':t'):gsub('%.md$', '')
  local view = string.format('%s/%d-%s.view', tmpdir, vim.g.mdv_count, base)
  local out = vim.fn.system({ bin, '--spawn', target, view })
  if vim.v.shell_error ~= 0 then
    vim.notify('mdv: ' .. vim.trim(out), vim.log.levels.ERROR)
    return
  end
  local stack = vim.g.mdv_stack or {}
  table.insert(stack, vim.api.nvim_buf_get_name(0))
  vim.g.mdv_stack = stack
  vim.cmd('edit ' .. vim.fn.fnameescape(view))
end

vim.api.nvim_create_autocmd('BufWinEnter', {
  pattern = '*.view',
  callback = function(ev)
    local win = vim.api.nvim_get_current_win()
    setup_window_options()
    local st = state[ev.buf] or {}
    state[ev.buf] = st
    st.meta = load_meta(ev.buf)
    if st.meta then apply_folds(win, st.meta, nil) end
    highlight(win)
    -- keys that only make sense in a page (buffer-local, so they never leak)
    local o = { buffer = ev.buf, silent = true }
    vim.keymap.set('n', 'q', '<cmd>q<cr>', vim.tbl_extend('force', o, { desc = 'mdv: quit' }))
    vim.keymap.set('n', '<leader>r', function()
      local src = current_src()
      if src then vim.fn.system({ bin, '--render', src, vim.api.nvim_buf_get_name(0) }) end
    end, vim.tbl_extend('force', o, { desc = 'mdv: force re-render' }))
    vim.keymap.set('n', '<leader>f', function()
      local src = current_src()
      if src then
        local d = vim.fn.isdirectory(src) == 1 and src or vim.fn.fnamemodify(src, ':p:h')
        vim.cmd('leftabove 32vnew')
        vim.cmd('silent e ' .. vim.fn.fnameescape(d .. '/'))
      end
    end, vim.tbl_extend('force', o, { desc = 'mdv: file explorer of the folder' }))
    vim.keymap.set('n', '<leader>o', 'zR', vim.tbl_extend('force', o, { desc = 'mdv: open all folds' }))
    vim.keymap.set('n', '<leader>c', 'zM', vim.tbl_extend('force', o, { desc = 'mdv: close all folds' }))
    vim.keymap.set('n', '<leader>x', function() _G.mdv_toggle_check() end,
      vim.tbl_extend('force', o, { desc = 'mdv: tick/untick the checklist item in the source' }))
    vim.keymap.set('n', '<leader>h', function() _G.mdv_outline() end,
      vim.tbl_extend('force', o, { desc = 'mdv: heading outline (location list)' }))
    vim.keymap.set('n', '<CR>', function() _G.mdv_follow() end,
      vim.tbl_extend('force', o, { desc = 'mdv: open the link on this line' }))
    vim.keymap.set('n', '<BS>', function() _G.mdv_back() end,
      vim.tbl_extend('force', o, { desc = 'mdv: back to the previous page' }))
  end,
})

vim.api.nvim_create_autocmd('FileChangedShellPost', {
  pattern = '*.view',
  callback = function(ev)
    local win = vim.fn.bufwinid(ev.buf)
    if win < 0 then return end
    local st = state[ev.buf] or {}
    state[ev.buf] = st
    st.meta = load_meta(ev.buf) or st.meta
    if st.meta then apply_folds(win, st.meta, st.open) end
    highlight(win)
    if st.cursor then
      local last = vim.api.nvim_buf_line_count(ev.buf)
      pcall(vim.api.nvim_win_set_cursor, win, { math.min(st.cursor[1], last), st.cursor[2] })
    end
  end,
})

vim.api.nvim_create_autocmd('BufUnload', {
  pattern = '*.view',
  callback = function(ev) state[ev.buf] = nil end,
})

-- real-time updates: poll the rendered view; when the watcher rewrites it,
-- checktime reloads only the viewer buffers, and the cursor and open folds
-- are restored afterwards.
vim.fn.timer_start(300, function()
  for _, win in ipairs(vim.api.nvim_list_wins()) do
    local buf = vim.api.nvim_win_get_buf(win)
    local st = state[buf]
    if st and st.meta and vim.api.nvim_buf_get_name(buf):match('%.view$') then
      st.open = snapshot_open(win, st.meta)
      st.cursor = vim.api.nvim_win_get_cursor(win)
      vim.cmd('silent! checktime ' .. buf)
    end
  end
end, { ['repeat'] = -1 })

-- ---------------------------------------------------------------- AI panel (pi)

local function ai_open()
  local src = current_src()
  local prompt = 'The user is studying the document at ' .. (src or 'the current directory')
    .. '. Read it (and anything else in its folder) with your tools for full context. '
    .. 'Help them understand, summarize, cross-reference, and explore everything about it.'
  local cwd = src and (vim.fn.isdirectory(src) == 1 and src or vim.fn.fnamemodify(src, ':p:h')) or nil
  vim.cmd('belowright 15new')
  -- locked to the local qwen4 model (pi settings enabledModels=[forge/qwen4])
  vim.fn.termopen({ 'pi', '--model', 'qwen4', '--append-system-prompt', prompt }, { cwd = cwd })
  vim.b.mdv_ai = true
  vim.cmd('startinsert')
end

function _G.mdv_ai_toggle()
  for _, win in ipairs(vim.api.nvim_list_wins()) do
    local buf = vim.api.nvim_win_get_buf(win)
    if vim.bo[buf].buftype == 'terminal' and vim.b[buf].mdv_ai then
      vim.api.nvim_win_close(win, true)
      return
    end
  end
  ai_open()
end

-- ---------------------------------------------------------------- study agent and timer

-- Space s: the study agent (pi on qwen4 with the study brief; `mdv --agent`). It can read and
-- change notes and plan files, log time and mistakes, and tick chapters when told they are done.
function _G.mdv_agent_toggle()
  for _, win in ipairs(vim.api.nvim_list_wins()) do
    local buf = vim.api.nvim_win_get_buf(win)
    if vim.bo[buf].buftype == 'terminal' and vim.b[buf].mdv_agent then
      vim.api.nvim_win_close(win, true)
      return
    end
  end
  vim.cmd('belowright 18new')
  vim.fn.termopen({ bin, '--agent' })
  vim.b.mdv_agent = true
  vim.cmd('startinsert')
end

-- Space t: stop the running study timer, or start one (asks for the subject).
function _G.mdv_timer_toggle()
  local status = vim.fn.system({ bin, '--timer' })
  if status:match('^No timer running') then
    local subj = vim.fn.input('Start timer for (accounts, maths, english, eco, bst) and topic: ')
    if vim.trim(subj) == '' then return end
    local args = { bin, '--start' }
    for word in subj:gmatch('%S+') do table.insert(args, word) end
    local out = vim.fn.system(args)
    vim.notify(vim.trim(out), vim.v.shell_error == 0 and vim.log.levels.INFO or vim.log.levels.ERROR)
  else
    vim.notify(vim.trim(vim.fn.system({ bin, '--stop' })))
  end
end

-- ---------------------------------------------------------------- checklists, links, outline

-- Tick or untick the `- [ ]` item on the current line. The change is written to
-- the SOURCE file by the launcher (which checks the line first); the viewer
-- picks it up on its next live reload.
function _G.mdv_toggle_check()
  local meta = current_meta()
  if not meta then return end
  local l = vim.fn.line('.')
  if not meta.checkset[l] then
    vim.notify('mdv: this line is not a checklist item (- [ ] or - [x])', vim.log.levels.WARN)
    return
  end
  local srcline = meta.map[l]
  local out = vim.fn.system({ bin, '--toggle', meta.src, tostring(srcline) })
  if vim.v.shell_error ~= 0 then
    vim.notify(vim.trim(out), vim.log.levels.ERROR)
    return
  end
  vim.notify(string.format('mdv: %s (%s line %d)', vim.trim(out), vim.fn.fnamemodify(meta.src, ':t'), srcline))
end

-- Enter on a line that links to another note (or folder) opens it.
function _G.mdv_follow()
  local meta = current_meta()
  local target = meta and meta.links and meta.links[tostring(vim.fn.line('.'))]
  if not target then
    vim.cmd('normal! +')
    return
  end
  open_view(target)
end

function _G.mdv_back()
  local stack = vim.g.mdv_stack or {}
  local prev = table.remove(stack)
  vim.g.mdv_stack = stack
  if prev then
    vim.cmd('edit ' .. vim.fn.fnameescape(prev))
  else
    vim.notify('mdv: no earlier page', vim.log.levels.INFO)
  end
end

-- Heading outline in the location list. Enter jumps to the heading.
function _G.mdv_outline()
  local meta = current_meta()
  if not meta or #(meta.heads or {}) == 0 then
    vim.notify('mdv: no headings in this page', vim.log.levels.INFO)
    return
  end
  local items = {}
  for _, h in ipairs(meta.heads) do
    table.insert(items, {
      bufnr = vim.api.nvim_get_current_buf(),
      lnum = h[1],
      text = string.rep('  ', h[2] - 1) .. h[3],
    })
  end
  vim.fn.setloclist(0, items, 'r')
  vim.cmd('lopen')
end

-- ---------------------------------------------------------------- global keymaps

vim.keymap.set('n', '<leader>a', function() _G.mdv_ai_toggle() end, { desc = 'mdv: toggle AI panel (pi)' })
vim.keymap.set('n', '<leader>s', function() _G.mdv_agent_toggle() end, { desc = 'mdv: toggle the study agent' })
vim.keymap.set('n', '<leader>t', function() _G.mdv_timer_toggle() end, { desc = 'mdv: start or stop the study timer' })
-- inside the agent panel, Alt-s closes it
vim.keymap.set('t', '<A-s>', [[<C-\><C-n><cmd>lua _G.mdv_agent_toggle()<cr>]], { desc = 'mdv: close the study agent' })
-- inside the pi panel, Alt-a closes it (plain space-a is typing for pi)
vim.keymap.set('t', '<A-a>', [[<C-\><C-n><cmd>lua _G.mdv_ai_toggle()<cr>]], { desc = 'mdv: close AI panel' })

-- ---------------------------------------------------------------- cleanup

vim.api.nvim_create_autocmd('VimLeavePre', {
  callback = function()
    -- removes the rendered views; their watchers exit on their own
    if tmpdir and tmpdir ~= '' then
      pcall(vim.fn.delete, tmpdir, 'rf')
    end
  end,
})
