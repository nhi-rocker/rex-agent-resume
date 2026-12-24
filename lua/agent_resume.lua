-- Optional Rex configuration module. Loading it does not change trust policy.
local M = {}
local terminal = "com.superlogical.terminal"
local agents = { codex=true, agy=true, opencode=true, pi=true, fx=true, claude=true }

-- Only return a known program name and state. Reports may contain private argv.
local function summarize(result)
  if type(result) ~= "table" or type(result.records) ~= "table" then
    return { state="unavailable", title="Could not read resume records" }
  end
  local trusted = false
  for _, record in ipairs(result.records) do
    if record.trusted and record.chosen then
      local name = type(record.program) == "string" and record.program:match("([^/]+)$")
      name = agents[name] and name or "other program"
      return { state="selected", program=name, title="Selected by Rex: " .. name }
    end
    trusted = trusted or record.trusted
  end
  if trusted then
    return { state="pending", title="Trusted report, none selected" }
  elseif #result.records > 0 then
    return { state="untrusted", title="No trusted report. Check the resume rule" }
  end
  return { state="empty", title="No program resume report" }
end

local function status(ctx)
  local ok, result = pcall(function()
    return rex.block.call(terminal, "program_resume_records", {})
  end)
  local summary = summarize(ok and result)
  if ctx.origin == "palette" or ctx.origin == "key" then
    rex.ui.pick {
      title = "Agent Resume",
      items = {{ id="close", title=summary.title, detail="Dismiss" }},
    }
  end
  return summary
end

local function dashboard_path()
  local config = os.getenv("REX_CONFIG")
  local dir = config and config:match("^(.*)/[^/]+$")
  if not dir then
    local root = os.getenv("XDG_CONFIG_HOME")
    if not root or root == "" then root = os.getenv("HOME") .. "/.config" end
    dir = root .. "/rex"
  end
  return dir .. "/agent_resume_dashboard.lua"
end

-- The marker belongs to the pane, so renaming a tab or splitting it is safe.
-- list_blocks and focus_block default to the session invoking the action.
local dashboard_label = "agent_resume_dashboard"
-- Server focus and the tab shown by the invoking client can differ.
-- Queue the client navigation so it runs after the palette dismisses.
local function show_dashboard(ctx, window_id, block_id)
  if not ctx or (ctx.origin ~= "palette" and ctx.origin ~= "key") then return end
  if not window_id and block_id then
    local view, err = rex.session.view{}
    if not view then error(err or "Cannot locate the dashboard tab", 0) end
    view = view.view or view
    for _, window in ipairs(view.windows or {}) do
      if window.focused_block_id == block_id then
        window_id = window.window_id
        break
      end
    end
  end
  if not window_id then error("Cannot identify the dashboard tab", 0) end
  rex.client.queue("session.select", {session_id=ctx.session_id, window_id=window_id})
end

local function open_dashboard(ctx)
  local listing, err = rex.session.list_blocks{}
  if not listing then error(err or "Cannot list panes in this session", 0) end
  for _, item in ipairs(listing.blocks or listing) do
    local block = item.block or item
    local id = block.block_id or block.id
    local placement = item.placement or block.placement
    if id and block.label == dashboard_label and placement == "placed" then
      local _, focus_err = rex.session.focus_block{ block_id = id }
      if focus_err then error(focus_err, 0) end
      show_dashboard(ctx, item.window_id or block.window_id, id)
      return
    end
  end
  local created, open_err = rex.session.new_window {
    window_label = "Agent Resume Dashboard",
    layout = rex.layout.block {
      label = dashboard_label,
      flavor = "com.superlogical.terminal.shell",
      options = { command = {"rex", "do", dashboard_path(), "--all"} },
    },
  }
  if open_err then error(open_err, 0) end
  show_dashboard(ctx, created.window_id)
end

function M.setup(options)
  options = options or {}
  -- Never infer an ID from the working directory. Detection can only
  -- reproduce an ID that is already part of the foreground command.
  if options.detect_agy == true then
    rex.set("resume.trust.agy", {
      command = { "agy", "--conversation", rex.match.uuid },
      detect = true,
    })
  end
  if options.detect_opencode == true then
    rex.set("resume.trust.opencode.detect", true)
  end
  if options.codex_no_daemon == true then
    rex.set("resume.trust.codex.flags.--no-daemon", "keep")
  end
  rex.action {
    name = "agent_resume_dashboard",
    title = "Agent Resume Dashboard",
    category = "Agent Resume",
    description = "Focus this session's dashboard or open it in a new tab",
    run = open_dashboard,
  }
  rex.action {
    name = "agent_resume_status",
    title = "Check Agent Resume",
    category = "Agent Resume",
    description = "Check the current pane's program resume report without showing arguments",
    run = status,
  }
end

return M
