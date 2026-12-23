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
    name = "agent_resume_status",
    title = "Check Agent Resume",
    category = "Agent Resume",
    description = "Check the current pane's program resume report without showing arguments",
    run = status,
  }
end

return M
