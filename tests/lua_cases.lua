-- Run inside Rex's config evaluator. Each case gets fresh module state and
-- simulated terminal methods. No running Rex server is required.
local real_io, real_os = io, os
local function check(name, run)
  io, os = real_io, real_os
  package.loaded.dashboard = nil
  package.loaded.watch = nil
  package.loaded.agent_resume = nil
  local ok, err = pcall(run)
  if not ok then error(name .. ": " .. tostring(err), 0) end
end

check("status action with simulated terminal and palette", function()
  local run, result, shown
  rex.action = function(action) if action.name=="agent_resume_status" then run = action.run end end
  rex.block.call = function(creator, method)
    assert(creator == "com.superlogical.terminal" and method == "program_resume_records")
    if not result then error("private error") end
    return result
  end
  rex.ui.pick = function(menu)
    assert(menu.title=="Agent Resume · Check current pane")
    shown = menu.items[1].title
  end
  require("agent_resume").setup()
  local function state() return run({origin="cli"}).state end
  assert(state() == "unavailable")
  result = {records={}}
  assert(state() == "empty")
  result.records[1] = {chosen=true, trusted=false}
  assert(state() == "untrusted")
  result.records[2] = {trusted=true, program="/private/bin/codex", command={"private"}}
  assert(state() == "pending")
  result.records[2].chosen = true
  local summary = run({origin="palette"})
  assert(shown == "Selected by Rex: codex")
  assert(summary.state == "selected" and summary.command == nil)
  result.records[2].program = "private"
  assert(run({origin="cli"}).program == "other program")
  result.records[2].program = "rex"
  result.records[2].rule = "agent_resume_dashboard"
  assert(run({origin="palette"}).state == "selected")
  assert(shown == "Selected by Rex: Agent Resume Dashboard")
  result.records[2].rule = "private"
  assert(run({origin="cli"}).program == "other program")
end)

check("watch uses events without printing commands", function()
  local callback, output
  rex.on = function(name, handler)
    assert(name == "terminal.program_resume_changed")
    callback = handler
  end
  print = function(...) output = table.concat({...}, " ") end
  require("watch")
  local ctx = {block_id="block:test"}
  callback(ctx,{reason="report",records={{chosen=true,trusted=true,command={"private"}}}})
  assert(output == "block:test report trusted report selected")
  callback(ctx,{reason="clear"})
  assert(output == "block:test clear no selected report")
end)

check("dashboard refreshes on report and clear", function()
  rex.args = {}
  local calls, output, handlers = 0, "", {}
  os = {getenv=function() return "plain" end}
  io = {write=function(frame) output=frame end,flush=function() end}
  rex.on = function(name,fn) handlers[name]=fn end
  rex.after = function(delay,callback) callback() end
  rex.call = function(method)
    assert(method=="session.list")
    return {sessions={{session_id="demo",label="API review"}}}
  end
  rex.session.list_blocks = function(args)
    assert(args.session_id=="demo")
    return {blocks={{block_id="block:aaaaaa"},{block_id="block:bbbbbb"}}}
  end
  local reports = {}
  local fg = "agy"
  local failed = false
  rex.block.call = function(creator,method,args)
    assert(creator=="com.superlogical.terminal" and args.session_id=="demo")
    local id = args.block_id
    if failed then return nil, "unavailable" end
    if method=="program_resume_records" then
      return {records=id=="block:aaaaaa" and reports or {}}
    end
    if method=="program_status" then return {records={}} end
    assert(method=="process")
    return {foreground={name=id=="block:aaaaaa" and fg or "zsh"}}
  end
  require("dashboard")
  assert(output:find("Unregistered") and not output:find("bbbbbb"), output)
  assert(output:find("agy --conversation",1,true),output)
  reports = {{trusted=true,chosen=true,program="agy",command={"private"}}}
  handlers["terminal.program_resume_changed"]()
  assert(output:find("1 ready") and not output:find("private"),output)
  assert(not output:find("Resume via"),output)
  reports = {{trusted=false,program="agy"}}
  handlers["terminal.program_resume_changed"]()
  assert(output:find("Untrusted") and output:find("rex config check"),output)
  reports = {{trusted=true,chosen=false,program="agy"}}
  handlers["terminal.program_resume_changed"]()
  assert(output:find("Check again"),output)
  reports,fg = {}, "zsh"
  handlers["terminal.process_changed"]()
  assert(output:find("0 to check") and not output:find("aaaaaa"),output)
  assert(output:find("2 other panes  ·  Ctrl-C to exit",1,true),output)
  failed=true
  handlers["terminal.process_changed"]()
  assert(output:find("Could not inspect 2") and output:find("0 to check"),output)
end)

check("dashboard includes unregistered agents and adapts to width", function()
  rex.args = {}
  local output,handlers,width,height = "",{},96,40
  os = {getenv=function() return "plain" end}
  io = {write=function(frame) output=frame end,flush=function() end}
  rex.on = function(name,fn) handlers[name]=fn end
  rex.after = function(delay,callback) callback() end
  local label="A long session name for testing"
  rex.call = function() return {sessions={{session_id="demo",label=label}}} end
  local processes={
    aaaaaa={foreground={name="node",script="/bin/opencode.js"}},
    bbbbbb={foreground={name="zsh"},ancestors={{name="agy"}}},
    cccccc={foreground={name="bun"}},
    dddddd={foreground={name="zsh"}},
    eeeeee={foreground={name="opencode"}},
    ffffff={child={name="agy"}},
    gggggg={foreground={{name="node"},{argv0="/bin/opencode"}}},
  }
  rex.session.list_blocks = function()
    local list={}
    for k in pairs(processes) do list[#list+1]={block_id=k} end
    return {blocks=list}
  end
  rex.block.call = function(_,method,args)
    local id=args.block_id
    if method=="size" then return {columns=width,rows=height} end
    if method=="process" then return processes[id] end
    if method=="program_status" then
      if id=="cccccc" then return {records={{effective_app="OpenCode"}}} end
      return {}
    end
    if id=="eeeeee" then
      return {records={{program="opencode",chosen=true,trusted=true}}}
    end
    return {records={}}
  end
  require("dashboard")
  assert(output:find(label) and output:find("1 ready") and output:find("5 to check"),output)
  local _, hints = output:gsub("Use the launcher","")
  assert(hints==1,output)
  assert(output:find("OpenCode 1/4") and output:find("agy 0/2"),output)
  assert(output:find("Unregistered") < output:find("✓ Ready"),output)
  assert(output:find("1 other pane") and not output:find("dddddd"),output)
  width=48
  handlers["terminal.size_changed"]({})
  assert(output:find("…") and not output:find("PANE") and not output:find(label),output)
  width,height=32,7
  handlers["terminal.size_changed"]({})
  assert(output:find("more lines") and output:find("5 to check"),output)
  width,height=96,40
  handlers["terminal.size_changed"]({})
  assert(output:find(label) and output:find("PANE") and not output:find("more lines"),output)
end)

check("demo does not query live conversations", function()
  rex.args = {demo="true"}
  os = {getenv=function() return "plain" end}
  local output
  io = {write=function(frame) output=frame end,flush=function() end}
  rex.call = function() error("unexpected server call") end
  rex.block.call = function(_,method)
    assert(method=="size")
    return {columns=74}
  end
  require("dashboard")
  assert(output:find("Ctrl-C to exit",1,true) and not output:find("other pane"),output)
  assert(output:find("DEMO") and output:find("6 ready") and output:find("2 to check"),output)
  assert(output:find("agy 1/2") and output:find("OpenCode 1/2"),output)
end)

check("audit lists unidentified panes without raw process details", function()
  rex.args = {audit="true"}
  os = {getenv=function() return "plain" end}
  local output
  io = {write=function(frame) output=frame end,flush=function() end}
  rex.on = function() end
  rex.after = function(_,fn) fn() end
  rex.call = function() return {sessions={{session_id="example",label="demo"}}} end
  rex.session.list_blocks = function() return {blocks={{block_id="block:demo-abcdef"}}} end
  rex.block.call = function(_,method)
    if method=="size" then return {columns=74} end
    if method=="process" then return {foreground={name="private-process"}} end
    return {records={}}
  end
  require("dashboard")
  assert(output:find("OTHER TERMINALS") and output:find("abcdef"),output)
  assert(output:find("0 to check") and not output:find("private"),output)
end)

check("detected dashboards are other terminals and do not change agent totals", function()
  rex.args = {audit=true}
  os = {getenv=function() return "plain" end}
  local output
  io = {write=function(frame) output=frame end,flush=function() end}
  rex.on = function() end
  rex.after = function(_,fn) fn() end
  rex.call = function() return {sessions={{session_id="example",label="demo"}}} end
  rex.session.list_blocks = function()
    return {blocks={{block_id="dashboard"},{block_id="audit"},{block_id="agent"}}}
  end
  local records = {
    dashboard={source="detected",program="rex",rule="agent_resume_dashboard",trusted=true,chosen=true},
    audit={source="detected",program="rex",untrusted_reason="extra_argument"},
    agent={source="detected",program="agy",rule="agy",trusted=true,chosen=true},
  }
  rex.block.call = function(_,method,args)
    if method=="size" then return {columns=80} end
    assert(method=="program_resume_records")
    return {records={records[args.block_id]}}
  end
  require("dashboard")
  assert(output:find("1 ready") and output:find("0 to check") and output:find("agy 1/1"),output)
  assert(output:find("2 other panes") and output:find("Dashboard") and output:find("Rex"),output)
end)

check("new session discovers existing agents without a pane event", function()
  rex.args = {}
  os = {getenv=function() return "plain" end}
  local output, timers, handlers, frames = "", {}, {}, 0
  io = {write=function(frame) frames=frames+1; output=frame end,flush=function() end}
  rex.on = function(name,callback) handlers[name]=callback end
  rex.after = function(delay,callback)
    assert(delay>0)
    table.insert(timers,callback)
  end
  local scans = 0
  rex.call = function(method)
    assert(method=="session.list")
    scans = scans + 1
    if scans==1 then return {sessions={}} end
    local sessions={{session_id="new",label="Dashboard"}}
    if scans>=3 then table.insert(sessions,{session_id="old",label="Existing work"}) end
    return {sessions=sessions}
  end
  rex.session.list_blocks = function(args)
    return {blocks={{block_id=args.session_id}}}
  end
  rex.block.call = function(_,method,args)
    if method=="size" then return {columns=80} end
    if method=="process" then return {foreground={name="zsh"}} end
    if args.block_id=="old" then return {records={{program="codex",trusted=true,chosen=true}}} end
    return {records={}}
  end
  require("dashboard")
  for i=1,5 do
    if #timers==0 then break end
    table.remove(timers,1)()
  end
  assert(output:find("Existing work") and output:find("1 ready"),output)
  assert(#timers==0 and scans==3)
  assert(frames==1, "startup painted "..frames.." frames")
  assert(not output:find(string.char(27).."[2J",1,true))
  assert(output:find(string.char(27).."[?2026h",1,true)==1)
  assert(output:find(string.char(27).."[?2026l",1,true))
  handlers.block_created()
  handlers.block_created()
  assert(#timers==1)
  table.remove(timers,1)()
  assert(scans==4 and #timers==0)
  assert(frames==1,"unchanged event repainted the dashboard")
end)

check("empty server stops retrying and still handles events", function()
  rex.args = {}
  os = {getenv=function() return "plain" end}
  local output=""
  io = {write=function(s) output=s end,flush=function() end}
  local scans,handlers,timers=0,{},{}
  rex.on = function(name,callback) handlers[name]=callback end
  rex.after = function(_,callback) table.insert(timers,callback) end
  rex.call = function() scans=scans+1; return {sessions={}} end
  rex.block.call = function() return {columns=80} end
  require("dashboard")
  assert(scans==0 and #timers==1)
  for i=1,4 do table.remove(timers,1)() end
  assert(scans==4 and #timers==0)
  assert(output:find("Incomplete session list"),output)
  handlers.session_created()
  table.remove(timers,1)()
  assert(scans==5 and #timers==0)
end)

check("palette reuses dashboard per session until closed", function()
  local run, window, focused, visible
  local session, opened = 'first', 0
  local panes = {first={{label='Agent Resume Dashboard',block_id='unrelated',placement='placed'}},second={}}
  rex.action = function(action)
    if action.name=="agent_resume_dashboard" then run=action.run end
  end
  rex.block.call = function(creator,method,args)
    assert(creator=="com.superlogical.terminal" and method=="process" and args.block_id==session)
    return {child={name="rex"}}
  end
  rex.layout.block = function(layout) return layout end
  rex.session.list_blocks = function() return {blocks=panes[session]} end
  rex.session.focus_block = function(args) focused=args.block_id; return {} end
  rex.session.view = function()
    return {windows={{window_id="unrelated",focused_block_id="other"},
                     {window_id="tab-"..session,focused_block_id=session}}}
  end
  rex.client.queue = function(action,args)
    assert(action=="session.select" and args.session_id==session)
    visible=args.window_id
  end
  rex.session.new_window = function(spec)
    window=spec
    opened=opened+1
    table.insert(panes[session],{block={label=spec.layout.label,block_id=session},placement="placed"})
    return {window_id="tab-"..session}
  end
  require("agent_resume").setup()
  local function palette()
    visible="unrelated"
    run({origin="palette",session_id=session})
    assert(visible=="tab-"..session)
  end
  palette()
  assert(window.window_label=="Agent Resume Dashboard")
  assert(window.layout.flavor=="com.superlogical.terminal.shell")
  local cmd=window.layout.options.command
  assert(#cmd==4 and cmd[1]=="rex" and cmd[2]=="do" and cmd[4]=="--all")
  assert(cmd[3]:match("^/.*/agent_resume_dashboard%.lua$"))
  assert(opened==1 and not focused)
  palette()
  assert(opened==1 and focused=="first")
  session="second"
  run()
  assert(opened==2)
  panes.second[1].window_id="tab-second"
  rex.session.view=function() error("unexpected view lookup") end
  palette()
  assert(opened==2 and focused=="second")
  session="first"
  panes.first={}
  run()
  assert(opened==3)
  panes.first[1].placement="detached"
  run()
  assert(opened==4)
  rex.session.list_blocks=function() return nil,"offline" end
  assert(not pcall(run) and opened==4)
end)

check("palette skips both a restored shell and a watcher in an old dashboard pane", function()
  local run, focused, opened
  rex.action = function(action) if action.name=="agent_resume_dashboard" then run=action.run end end
  local function marked(id)
    return {label="agent_resume_dashboard",placement="placed",block_id=id}
  end
  local panes = {marked("old"),marked("watcher")}
  rex.session.list_blocks = function() return {blocks=panes} end
  rex.block.call = function(_,method,args)
    if method=="process" then
      if args.block_id=="old" then return {child={name="login"},foreground={name="zsh"}} end
      return {child={name="zsh"},foreground={name="rex"}}
    end
    assert(method=="program_resume_records")
    if args.block_id=="watcher" then return {records={}} end
    assert(args.block_id=="live")
    return {records={{program="rex",rule="agent_resume_dashboard",trusted=true,chosen=true}}}
  end
  rex.layout.block = function(layout) return layout end
  rex.session.new_window = function(spec)
    assert(not opened)
    opened=spec.layout.options.command
    return {window_id="new"}
  end
  rex.session.focus_block = function(args) focused=args.block_id; return {} end
  require("agent_resume").setup{resume_dashboard=true}
  run()
  assert(opened and not focused)
  panes[3]=marked("live")
  run()
  assert(focused=="live")
end)

check("dashboard fits phone widths without wrapping", function()
  rex.args={demo="true"}
  local output,width,height
  os={getenv=function() return nil end}
  io={write=function(s) output=s end,flush=function() end}
  rex.block.call=function() return {columns=width,rows=height} end
  local function check_size(w,h)
    width,height=w,h
    package.loaded["dashboard"]=nil
    require("dashboard")
    local plain=output:gsub("\027%[[%d;]*[A-Za-z]","")
    for line in plain:gmatch("[^\n]+") do
      local cells=line:gsub("[\128-\191]","")
      assert(#cells < width, tostring(w).." columns overflow: "..line)
    end
    local _,rows=plain:gsub("\n","")
    assert(rows<=height, tostring(h).." rows overflow: "..plain)
    assert(plain:find("Untrusted") and plain:find("Unregistered"),plain)
    if h<14 then assert(plain:find("more lines"),plain) end
    assert(plain:find("6 ready") and plain:find("2 to check"),plain)
  end
  for _,w in ipairs({24,28,32,36,39,40,42,48,55,56,74,80}) do
    for _,h in ipairs({8,12,16,24,40}) do check_size(w,h) end
  end
end)

check("dashboard restore menu saves an explicit choice and queues a reload", function()
  local run, choice, value, queued, writes = nil, nil, nil, 0, 0
  local palette = {origin="palette"}
  rex.action = function(action)
    if action.name=="agent_resume_restore" then run=action.run end
  end
  rex.ui.pick = function(menu)
    assert(menu.title=="Agent Resume · Reopen dashboard on restart")
    return choice
  end
  rex.client.queue = function(action)
    assert(action=="client.config.reload")
    queued=queued+1
  end
  io = {open=function(path,mode)
    assert(path:match("/agent_resume_dashboard%.restore$") and mode=="rb")
    if not value then return nil end
    return {read=function() return value end,close=function() end}
  end}
  rex.exec = function(argv)
    assert(argv[#argv-1]:match("/agent_resume_dashboard%.restore$"))
    writes=writes+1
    value=argv[#argv]
    return {ok=true}
  end
  os = {remove=function(path)
    assert(path:match("/agent_resume_dashboard%.restore$"))
    value=nil
    return true
  end}
  require("agent_resume").setup()
  run(palette,{}) -- Cancel.
  assert(queued==0 and writes==0 and not value)
  choice="enable"
  run(palette,{})
  assert(queued==1 and writes==1 and value=="enabled\n")
  run({origin="api"},{enabled=true})
  assert(queued==1 and writes==1)
  choice="disable"
  run(palette,{})
  assert(queued==2 and not value)
  value="unrelated"
  assert(not pcall(run,palette,{}) and value=="unrelated" and queued==2)
end)

check("an explicit dashboard restore option takes priority over menu changes", function()
  local run
  rex.action = function(action)
    if action.name=="agent_resume_restore" then run=action.run end
  end
  for _,enabled in ipairs({true,false}) do
    require("agent_resume").setup{resume_dashboard=enabled}
    local result=run({origin="api"},{})
    assert(result.pinned and result.enabled==enabled)
    local ok,err=pcall(run,{origin="api"},{enabled=not enabled})
    assert(not ok and tostring(err):find("init.lua",1,true))
  end
end)
