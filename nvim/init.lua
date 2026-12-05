-- mdv-studio neovim setup
-- A clean, live-updating markdown study page with an integrated AI panel.
-- Loaded automatically by the `mdv` launcher via `nvim -u`.

vim.g.mapleader = ' '

local src = vim.env.MDV_SOURCE
local view = vim.env.MDV_VIEW
local mdv_bin = vim.env.MDV_BIN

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
end
define_highlights()

-- foldexpr: `▾ ` details blocks fold; indented lines stay inside the fold;
-- any column-0 line closes it. Headings (█ ▌ ▸) are column-0 so they never fold.
_G._MDV_foldexpr = function()
  local l = vim.fn.getline(vim.v.lnum)
  if l:match('^▾ ') then return '>1' end
  if l:match('^%s') then return 1 end
  return 0
end

-- ---------------------------------------------------------------- viewer buffer

vim.api.nvim_create_autocmd('BufWinEnter', {
  pattern = '*.view',
  callback = function()
    vim.wo.wrap = true
    vim.wo.linebreak = true
    vim.wo.number = false
    vim.wo.relativenumber = false
    vim.wo.signcolumn = 'no'
    vim.wo.cursorline = false
    vim.wo.colorcolumn = ''
    vim.wo.spell = false
    vim.wo.conceallevel = 0
    vim.wo.list = false
    vim.opt_local.readonly = true
    vim.opt_local.modifiable = false
    vim.opt_local.autoread = true
    vim.opt_local.scrollbind = true
    -- folding for collapsible details/flashcard blocks (collapsed by default
    -- so you can self-test; <Space>o opens all, <Space>c closes all)
    vim.wo.foldmethod = 'expr'
    vim.wo.foldexpr = 'v:lua._MDV_foldexpr()'
    vim.wo.foldlevel = 0
    vim.wo.foldtext = 'getline(v:foldstart)'
    -- colorize the super-md markers
    vim.schedule(function()
      local b = vim.api.nvim_get_current_buf()
      local function m(pat, group)
        vim.fn.matchadd(group, pat, 10, -1, { window = vim.api.nvim_get_current_win() })
      end
      m('^█ ', 'MDVh1')                             -- █ h1
      m('^═+$', 'MDVrule1')                          -- ═ rule
      m('^▌ ', 'MDVh2')                             -- ▌ h2
      m('^─+$', 'MDVrule2')                          -- ─ rule
      m('^▸ ', 'MDVh3')                             -- ▸ h3
      m('^╭─.*·.*$', 'MDVboxTitle')                 -- ╭─ ✦ TITLE · ...
      m('^[╭│╰]', 'MDVbox')                         -- box borders
      m('^☑', 'MDVdone')                            -- ☑
      m('^☐', 'MDVtodo')                            -- ☐
      m('^[▰▱]', 'MDVprog')                         -- ▰▱ progress
      m('^▾ ', 'MDVdetails')                        -- ▾ details
      m('^\\? ', 'MDVq')                             -- ? question
      m('^» ', 'MDVa')                              -- » answer
      m('^┄+$', 'MDVhr')                            -- ┄ hr
    end)
  end,
})

-- real-time updates: poll the rendered view file; when the background watcher
-- rewrites it, checktime() reloads the buffer in place (autoread is on) and the
-- cursor is restored to the same line so the reader keeps their place.
vim.fn.timer_start(300, function()
  local l = vim.fn.line('.')
  local c = vim.fn.col('.')
  vim.cmd('silent! checktime')
  if l > 0 then
    vim.schedule(function()
      if vim.api.nvim_get_current_buf() then
        vim.fn.cursor(math.min(l, vim.fn.line('$')), c)
        vim.cmd('normal! zt')
      end
    end)
  end
end, { ['repeat'] = -1 })

-- ---------------------------------------------------------------- AI panel (pi)

local function ai_open()
  local prompt = 'The user is studying the document at ' .. (src or 'the current directory')
    .. '. Read it (and anything else in its folder) with your tools for full context. '
    .. 'Help them understand, summarize, cross-reference, and explore everything about it.'
  vim.cmd('belowright 15new')
  -- locked to the local qwen4 model (pi settings enabledModels=[forge/qwen4])
  vim.fn.termopen({ 'pi', '--model', 'qwen4', '--append-system-prompt', prompt },
    { cwd = (src and vim.fn.fnamemodify(src, ':p:h') or nil) })
  vim.b.mdv_ai = true
  vim.cmd('startinsert')
end

local function ai_toggle()
  for _, win in ipairs(vim.api.nvim_list_wins()) do
    local buf = vim.api.nvim_win_get_buf(win)
    if vim.bo[buf].buftype == 'terminal' and vim.b[buf].mdv_ai then
      vim.api.nvim_win_close(win, true)
      return
    end
  end
  ai_open()
end

-- ---------------------------------------------------------------- keymaps

vim.keymap.set('n', '<leader>a', ai_toggle, { desc = 'mdv: toggle AI panel (pi)' })
vim.keymap.set('n', '<leader>r', function()
  if src and view then
    vim.fn.jobstart({ mdv_bin or 'mdv', '--render', src, view }, { detach = true })
  end
end, { desc = 'mdv: force re-render' })
vim.keymap.set('n', '<leader>f', function()
  if src then
    local dir = vim.fn.fnamemodify(src, ':p:h')
    vim.cmd('leftabove 32vnew')
    vim.cmd('silent e ' .. vim.fn.fnameescape(dir .. '/'))
  end
end, { desc = 'mdv: file explorer of the document folder' })
vim.keymap.set('n', 'q', '<cmd>q<cr>', { desc = 'mdv: quit' })
vim.keymap.set('n', '<leader>o', 'zR', { desc = 'mdv: open all folds (reveal details/answers)' })
vim.keymap.set('n', '<leader>c', 'zM', { desc = 'mdv: close all folds (hide details/answers)' })
-- note: fold toggle under cursor is built-in `za` (leader is Space, so a bare
-- <Space> map would swallow <leader>a/<leader>r/etc.)
vim.keymap.set('t', '<leader>a', '<C-\\><C-n>:lua ai_toggle()<cr>', { desc = 'mdv: close AI panel' })

-- ---------------------------------------------------------------- cleanup

vim.api.nvim_create_autocmd('VimLeavePre', {
  callback = function()
    if view then
      pcall(os.remove, view)  -- signals the watcher process to exit
      pcall(vim.fn.delete, vim.fn.fnamemodify(view, ':h'), 'd')
    end
  end,
})