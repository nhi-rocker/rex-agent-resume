-- rex do ./lua/dashboard.lua --all
-- No commands, paths or conversation IDs are printed or retained.
local names = {codex="Codex", claude="Claude", pi="Pi", fx="fx",
               agy="agy", opencode="OpenCode"}
local colors = {ready=32, pending=33, missing=33, blocked=31, unknown=33}
local labels = {ready="✓ Ready", pending="○ Pending", missing="– Unregistered",
                blocked="× Untrusted", unknown="? Unavailable"}
local demo = rex.args.demo == "true" or rex.args.demo == true
local audit = rex.args.audit == "true" or rex.args.audit == true
local colored = not os.getenv("NO_COLOR") and os.getenv("TERM") ~= "dumb"
local function paint(code, text)
  if not colored then return text end
  return "\027[" .. code .. "m" .. text .. "\027[0m"
end

local function agent(raw)
  if type(raw) ~= "string" then return end
  local base = raw:lower():match("([^/]+)$") or ""
  base = base:gsub("%.js$", ""):gsub("%.mjs$", ""):gsub("%.exe$", "")
  if base:match("^opencode%-darwin%-") or base:match("^opencode%-linux%-") then
    return "OpenCode"
  end
  return names[base]
end

local function process_agent(p)
  if type(p) ~= "table" then return agent(p) end
  return agent(p.script) or agent(p.argv0) or agent(p.name) or agent(p.path)
end

-- Save the dashboard target before event handlers can change the default pane.
local own_session, own_block = rex.session_id, rex.block_id
local function dimensions()
  local ok, size = pcall(function()
    return rex.block.call("com.superlogical.terminal","size",{
      session_id=own_session, block_id=own_block,
    })
  end)
  local n = ok and type(size)=="table" and tonumber(size.columns or size.cols)
  local height = ok and type(size)=="table" and tonumber(size.rows)
  local width = math.min(240, n or tonumber(os.getenv("COLUMNS")) or 80)
  return math.max(1,width-1), height or tonumber(os.getenv("LINES"))
end

local function fit(label, width)
  if #label > width then return label:sub(1,width-1) .. "…" end
  return label .. string.rep(" ",width-#label)
end

local function summary(lines, counts, width)
  local line = "  "
  for _, name in ipairs({"Codex","Claude","agy","OpenCode","Pi","fx","Other"}) do
    local count = counts[name]
    if count then
      local text = name .. " " .. count.ready .. "/" .. count.total
      if #line + #text + 3 > width then
        lines[#lines+1] = line
        line = "  "
      end
      line = line .. (#line > 2 and "   " or "") .. text
    end
  end
  if #line > 2 then lines[#lines+1] = line end
end

local function classify(records, foreground)
  local program, pending
  for _, record in ipairs(records or {}) do
    local name = agent(record.program) or agent(record.rule)
    if record.chosen and record.trusted then return name or "Other", "ready" end
    program = program or name
    pending = pending or record.trusted
  end
  if pending then return program or "Other", "pending" end
  if records and #records > 0 then return program or "Other", "blocked" end
  if foreground then return foreground, records and "missing" or "unknown" end
  if not records then return "?", "unknown" end
end

-- Keep raw arguments and server error messages out of the dashboard.
local missing = {
  agy = "Resume via agy --conversation <id> with the launcher.",
  OpenCode = "Use the launcher with opencode --session <id>.",
  Codex = "Save the chat with /rename, then check again.",
  Claude = "Check the Rex session-start hook.",
  Pi = "Save the chat and check pi --version (newer than 1.6.1).",
  fx = "Check the fx resume rule with rex config check.",
}
local function hints(lines, rows, width)
  local seen = {}
  for _, item in ipairs(rows) do
    local name, state = item[3], item[4]
    local key = name .. state
    if state ~= "ready" and not seen[key] then
      seen[key] = true
      local message = state == "blocked" and "Review trust rules with rex config check."
        or state == "pending" and "Check again when startup finishes."
        or missing[name] or "Save the chat and check the launcher."
      local prefix = "  " .. fit(name,10) .. "  "
      local line = ""
      for word in message:gmatch("%S+") do
        if #prefix + #line + 1 + #word > width then
          lines[#lines+1] = paint(colors[state],prefix) .. line
          prefix, line = string.rep(" ",#prefix), ""
        end
        line = line == "" and word or line .. " " .. word
      end
      lines[#lines+1] = paint(colors[state],prefix) .. line
    end
  end
  lines[#lines+1] = ""
end

local last_frame
local function draw(lines)
  local frame = table.concat(lines,"\n")
  if frame == last_frame then return end
  last_frame = frame
  if demo then
    io.write(frame .. "\n")
  else
    -- Overwrite in place. A full-screen erase can put the old header into
    -- scrollback while the palette's new tab is still being sized.
    local body = table.concat(lines,"\027[K\n")
    io.write("\027[?2026h\027[H" .. body .. "\027[J\027[?2026l")
  end
  io.flush()
end

-- In narrow panes, share the status across a group to leave room for names.
local function compact(rows, ready, incomplete, unreadable, other, width, height)
  local lines = {}
  local function add(text, color)
    if #text > width then text = fit(text,width) end
    lines[#lines+1] = color and paint(color,text) or text
  end
  add(demo and "REX / RESUME   DEMO" or "REX / RESUME   LIVE","1;36")
  local check = #rows-ready
  add(ready .. " ready / " .. check .. " to check",check>0 and 33 or 32)
  if unreadable>0 then add(unreadable .. " unreadable",33) end
  if incomplete then add("Incomplete session list",33) end
  local function entry(item)
    local suffix = width >= 35 and ("  "..item[2]) or ""
    local available = width - #suffix - 10
    if available < 4 then return add(item[3]) end
    lines[#lines+1] = fit(item[3],8) .. "  " .. fit(item[1],available) .. paint("2",suffix)
  end
  local previous
  local headings = {}
  for _,item in ipairs(rows) do
    local state=item[4]
    if state ~= previous then
      headings[#lines+1] = true
      if width>=16 then
        lines[#lines+1] = paint(colors[state],labels[state])
      else
        add(labels[state]:match(" (%S+)$"),colors[state])
      end
      previous=state
    end
    entry(item)
  end
  if #rows==0 and unreadable==0 and not incomplete then add("No agents detected") end
  if audit and #other>0 then
    add("Other terminals",2)
    for _,item in ipairs(other) do entry(item) end
  end
  local footer = #other>0 and (#other .. " other / Ctrl-C") or "Ctrl-C to exit"
  if height and height > 0 and #lines >= height then
    -- Keep the totals and first issues on screen, even with the keyboard open.
    local keep = math.max(0,height-1)
    if headings[keep] then keep=keep-1 end
    local hidden = #lines-keep
    for i=#lines,keep+1,-1 do lines[i]=nil end
    footer = hidden .. " more lines / Ctrl-C"
  end
  add(footer,2)
  draw(lines)
end

local function render(rows, incomplete, unreadable, other)
  unreadable, other = unreadable or 0, other or {}
  local width,height = dimensions()
  local pane = width >= 55
  local session_width = width - (pane and 40 or 32)
  local function row(label, id, name, status)
    return "  " .. fit(label,session_width) .. "  " ..
      (pane and id .. "  " or "") .. fit(name,10) .. "  " .. status
  end
  local priority = {blocked=1,missing=2,pending=3,unknown=4,ready=5}
  table.sort(rows, function(a,b)
    if a[4] ~= b[4] then return priority[a[4]] < priority[b[4]] end
    if a[1] ~= b[1] then return a[1] < b[1] end
    return a[2] < b[2]
  end)
  local ready, counts = 0, {}
  for _, item in ipairs(rows) do
    local name = item[3]
    local count = counts[name] or {total=0,ready=0}
    count.total = count.total + 1
    if item[4]=="ready" then
      ready = ready + 1
      count.ready = count.ready + 1
    end
    counts[name] = count
  end
  if width < 39 then
    return compact(rows,ready,incomplete,unreadable,other,width,height)
  end
  local check = #rows-ready
  local lines = {
    paint("1;36","  REX  /  AGENT RESUME") .. paint("2",demo and "    DEMO" or "    LIVE"),
    "",
    paint("1;32","  " .. ready .. " ready") .. paint("2","   /   ") ..
      paint(check==0 and 2 or 33,check .. " to check"),
  }
  if unreadable > 0 then
    lines[#lines+1] = paint(33,"  ? Could not inspect " .. unreadable .. " pane(s).")
  end
  if incomplete then lines[#lines+1] = paint(33,"  ! Incomplete session list") end
  summary(lines,counts,width)
  if #rows > 0 then
    lines[#lines+1] = ""
    lines[#lines+1] = paint("2",row("SESSION","PANE  ","AGENT","RESUME"))
    lines[#lines+1] = paint("2","  " .. string.rep("─",width-2))
  elseif unreadable==0 and not incomplete then
    lines[#lines+1] = "  No recognized agents or reports."
  end
  for i, item in ipairs(rows) do
    if check > 0 and i == check+1 then lines[#lines+1] = "" end
    local session, id, name, state = unpack(item)
    lines[#lines+1] = row(session,id,name,paint(colors[state],labels[state]))
  end
  lines[#lines+1] = ""
  if check > 0 then hints(lines,rows,width) end
  local count = #other
  if audit and count > 0 then
    lines[#lines+1] = paint("2","  OTHER TERMINALS")
    for _, item in ipairs(other) do
      lines[#lines+1] = row(item[1],item[2],item[3],"–")
    end
  end
  local noun = count == 1 and " other pane" or " other panes"
  local prefix = count > 0 and (count .. noun .. "  ·  ") or ""
  lines[#lines+1] = paint("2","  " .. prefix .. "Ctrl-C to exit")
  if height and height > 0 and #lines > height then
    return compact(rows,ready,incomplete,unreadable,other,width,height)
  end
  draw(lines)
end

if demo then
  render({
    {"API review","2b61af","Codex","ready"},
    {"API review","17ac04","agy","missing"},
    {"Build pipeline","9dab47","agy","ready"},
    {"Search indexing","c30f25","fx","ready"},
    {"Mobile app","f45de2","OpenCode","ready"},
    {"Release notes","b6ae90","Pi","ready"},
    {"Web app","a954be","Claude","ready"},
    {"Web app","b2813c","OpenCode","blocked"},
  })
  return
end

-- Rex 1.0.1 exposes rex.block as a table, not a callable handle.
local function inspect(sid, id)
  local function call(method)
    return rex.block.call("com.superlogical.terminal", method, {
      session_id = sid, block_id = id,
    })
  end
  local report = call("program_resume_records")
  if not report then return nil, "unknown" end
  local records = report.records or {}
  -- Rex also returns detected commands here. Keep dashboards and rejected
  -- variations of the launch command out of the coding agent totals.
  local only = #records == 1 and records[1]
  if only and only.source == "detected" and only.program == "rex" then
    if only.rule == "agent_resume_dashboard" then return nil, "Dashboard" end
    if only.untrusted_reason == "extra_argument" then return nil, "Rex" end
  end
  if #records > 0 then return classify(records) end
  local process = call("process")
  if not process then return nil, "unknown" end
  local fg = process.foreground
  local name = process_agent(fg)
  for _, p in ipairs(type(fg)=="table" and fg or {}) do
    name = name or process_agent(p)
  end
  for _, p in ipairs(process.ancestors or {}) do
    name = name or process_agent(p)
  end
  name = name or process_agent(process.child)
  if not name then
    local status = call("program_status") or {}
    for _, r in ipairs(status.records or {}) do
      name = name or agent(r.effective_app) or agent(r.app) or process_agent(r.owner)
    end
  end
  if not name and not fg and not process.child then return nil, "unknown" end
  if name then return classify(records,name) end
  local process_name = type(fg)=="table" and (fg.name or (fg[1] and fg[1].name))
  local kinds = {bash="Shell",zsh="Shell",fish="Shell",sh="Shell",
                 node="Node",bun="Bun",login="Login",rex="Rex",python3="Python"}
  return nil, kinds[process_name] or "Other"
end

local function refresh(hold_empty)
  local result = rex.call("session.list")
  local sessions = result and (result.sessions or result)
  if not sessions or #sessions == 0 then
    if not hold_empty then render({},true) end
    return false
  end
  local rows, incomplete, unreadable, other = {}, false, 0, {}
  for _, session in ipairs(sessions) do
    local sid = session.session_id or session.id
    local listing = sid and rex.session.list_blocks{session_id=sid}
    local blocks = listing and (listing.blocks or listing)
    if not blocks or #blocks == 0 then incomplete = true end
    for _, item in ipairs(blocks or {}) do
      local block = item.block or item
      local id = block.block_id or block.id
      if not id then incomplete=true
      elseif not block.creator_name or block.creator_name == "com.superlogical.terminal" then
        local ok, name, state = pcall(inspect,sid,id)
        local label = tostring(session.label or "Session"):gsub("·","/"):gsub("[^ -~]+","?")
        if not ok or state == "unknown" then
          unreadable = unreadable + 1
        elseif name then
          rows[#rows+1] = {label,id:sub(-6),name,state}
        else
          other[#other+1] = {label,id:sub(-6),state}
        end
      end
    end
  end
  if not hold_empty or #rows > 0 then render(rows,incomplete,unreadable,other) end
  return #rows > 0 and not incomplete and unreadable == 0
end

-- Run the first scan on the same event loop as subsequent refreshes.
-- A new session may initially expose only the dashboard shell. Give Rex
-- a bounded startup window, then rely entirely on events.
local retry_delays = {0.5, 1.5, 3}
local attempt = 0
local scheduled = false
local function schedule(delay)
  if scheduled then return end
  scheduled = true
  rex.after(delay,function()
    scheduled = false
    -- Skip provisional empty frames, but still show a genuinely empty server.
    if refresh(attempt < 2 and not last_frame) then
      attempt = #retry_delays
    elseif attempt < #retry_delays then
      attempt = attempt + 1
      schedule(retry_delays[attempt])
    end
  end)
end
local function changed()
  schedule(0.2)
end
for _, event in ipairs({"terminal.program_resume_changed","terminal.process_changed",
                         "terminal.program_status_changed","terminal.program_status_removed",
                         "block_created","block_closed","session_label_changed",
                         "session_created","session_destroyed"}) do
  rex.on(event,changed)
end
rex.on("terminal.size_changed",function(ctx)
  if not own_block or ctx.block_id == own_block then changed() end
end)
changed()
