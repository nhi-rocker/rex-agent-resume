-- Optional Rex configuration module. Loading it does not change trust policy.
local M = {}
local terminal = "com.superlogical.terminal"
local agents = { codex=true, agy=true, opencode=true, pi=true, fx=true, claude=true }
local category = "Agent Resume"
local prefix = category .. " · "
local restore_title = prefix .. "Reopen dashboard on restart"
local status_title = prefix .. "Check current pane"
-- The marker belongs to the pane, so renaming a tab or splitting it is safe.
local dashboard_label = "agent_resume_dashboard"
local dashboard_title = "Agent Resume Dashboard"

-- Only return a known program name and state. Reports may contain private argv.
local function summarize(result)
  if type(result) ~= "table" or type(result.records) ~= "table" then
    return { state="unavailable", title="Could not read resume records" }
  end
  local trusted = false
  for _, record in ipairs(result.records) do
    if record.trusted and record.chosen then
      local name = type(record.program) == "string" and record.program:match("([^/]+)$")
      if name == "rex" and record.rule == dashboard_label then
        return { state="selected", program="rex", title="Selected by Rex: " .. dashboard_title }
      end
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
      title = status_title,
      items = {{ id="close", title=summary.title, detail="Dismiss" }},
    }
  end
  return summary
end

-- Resolve the installed script beside this module, even with a custom
-- config file. Never trust a script relative to a pane's working directory.
local dir = debug.getinfo(1, "S").source:match("^@?(/.*)/[^/]+$")
local function dashboard_command()
  assert(dir, "Load agent_resume from an absolute module path")
  return { "rex", "do", dir .. "/agent_resume_dashboard.lua", "--all" }
end

-- The preference is data only. Never edit init.lua or load a saved command.
local preference = dir and dir .. "/agent_resume_dashboard.restore"
local marker = "enabled\n"
local function saved_restore()
  if not preference then return false end
  local file = io.open(preference, "rb")
  if not file then return false end
  local value = file:read(#marker + 1)
  file:close()
  if value == marker then return true end
  return nil -- Leave unexpected files alone.
end

local function save_restore(enabled)
  assert(preference, "Load agent_resume from an absolute module path")
  local saved = saved_restore()
  if saved == nil then error("Unrecognized agent_resume_dashboard.restore file", 0) end
  if saved == enabled then return false end
  if enabled then
    -- Rex Lua lacks exclusive file creation. Pass the path as a single
    -- argument and use noclobber to avoid overwriting an existing file.
    local result = rex.exec({"/bin/sh", "-c", [[
      umask 077
      set -C
      [ ! -e "$1" ] && [ ! -L "$1" ] && printf '%s' "$2" > "$1"
    ]], "dashboard-restore", preference, marker}, {timeout=3})
    if not result or not result.ok then error("Could not save dashboard restore preference", 0) end
  elseif not os.remove(preference) then
    error("Could not remove dashboard restore preference", 0)
  end
  return true
end

local function restore_settings(ctx, args, enabled, pinned)
  local interactive = ctx.origin == "palette" or ctx.origin == "key"
  local wanted = args and args.enabled
  if wanted ~= nil and type(wanted) ~= "boolean" then error("Use enabled=true or enabled=false", 0) end
  if pinned then
    if wanted ~= nil and wanted ~= enabled then
      error("Change resume_dashboard in init.lua or remove it to use this setting", 0)
    end
    if interactive then
      rex.ui.pick {
        title = restore_title,
        items = {{id="close", title=enabled and "Enabled in init.lua" or "Disabled in init.lua",
                  subtitle="Remove resume_dashboard in init.lua to control it here."}},
      }
    end
    return {enabled=enabled, pinned=true}
  end
  if wanted == nil then
    if not interactive then return {enabled=enabled} end
    local choice = rex.ui.pick {
      title = restore_title,
      items = {
        {id="enable", title="Enable", detail=enabled and "Current" or nil,
         subtitle="Let Rex reopen the dashboard in its original pane after a restart."},
        {id="disable", title="Disable", detail=not enabled and "Current" or nil,
         subtitle="Leave the current dashboard running and stop restoring it."},
      },
    }
    if choice ~= "enable" and choice ~= "disable" then return end
    wanted = choice == "enable"
  end
  if not save_restore(wanted) and wanted == enabled then return {enabled=enabled} end
  if interactive then
    -- Rex forbids reloading the config while its action is running.
    -- Queued client actions run only after the palette closes.
    local ok, _, err = pcall(rex.client.queue, "client.config.reload", {})
    if not ok or err then error("Preference saved. Run rex config reload to apply it.", 0) end
  else
    return {saved=wanted, next_step="rex config reload"}
  end
end

-- Rex keeps the label even when a restart leaves a plain shell here.
-- A resumed dashboard may run under a shell instead of as the direct child.
local function dashboard_running(id, resume_dashboard)
  local process, err = rex.block.call(terminal, "process", { block_id = id })
  if not process then error(err or "Cannot inspect the dashboard pane", 0) end
  local current = process.foreground or process.child
  if not current or current.name ~= "rex" then return false end
  if not resume_dashboard then return true end

  -- A reused shell could be running a different "rex do" script.
  local report, read_err = rex.block.call(terminal, "program_resume_records", { block_id = id })
  if not report then error(read_err or "Cannot inspect the dashboard record", 0) end
  for _, record in ipairs(report.records or {}) do
    if record.trusted and record.chosen and record.rule == dashboard_label and record.program == "rex" then
      return true
    end
  end
  return false
end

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

local function open_dashboard(ctx, resume_dashboard)
  local listing, err = rex.session.list_blocks{}
  if not listing then error(err or "Cannot list panes in this session", 0) end
  for _, item in ipairs(listing.blocks or listing) do
    local block = item.block or item
    local id = block.block_id or block.id
    local placement = item.placement or block.placement
    if id and block.label == dashboard_label and placement == "placed"
        and dashboard_running(id, resume_dashboard) then
      local _, focus_err = rex.session.focus_block{ block_id = id }
      if focus_err then error(focus_err, 0) end
      show_dashboard(ctx, item.window_id or block.window_id, id)
      return
    end
  end
  local created, open_err = rex.session.new_window {
    window_label = dashboard_title,
    layout = rex.layout.block {
      label = dashboard_label,
      flavor = "com.superlogical.terminal.shell",
      options = { command = dashboard_command() },
    },
  }
  if open_err then error(open_err, 0) end
  show_dashboard(ctx, created.window_id)
end

function M.setup(options)
  options = options or {}
  local pinned = options.resume_dashboard ~= nil
  local resume_dashboard = options.resume_dashboard == true or (not pinned and saved_restore() == true)
  if resume_dashboard then
    rex.set("resume.trust." .. dashboard_label, { command = dashboard_command(), detect = true })
  end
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
    name = dashboard_label,
    title = prefix .. "Open dashboard",
    category = category,
    description = "Focus this session's dashboard or open it in a new tab",
    run = function(ctx) return open_dashboard(ctx, resume_dashboard) end,
  }
  rex.action {
    name = "agent_resume_restore",
    title = restore_title,
    category = category,
    description = "Choose whether to restore the dashboard in its original pane when the Rex server restarts",
    keywords = "dashboard restore automatic",
    args = { enabled = "boolean?" },
    run = function(ctx, args) return restore_settings(ctx, args, resume_dashboard, pinned) end,
  }
  rex.action {
    name = "agent_resume_status",
    title = status_title,
    category = category,
    keywords = "check agent resume",
    description = "Check the current pane's program resume report without showing arguments",
    run = status,
  }
end

return M
