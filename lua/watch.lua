-- rex do ./lua/watch.lua --all --for 5m
-- Keep this in a script: Rex 1.0.1 ignores rex.on handlers in init.lua.
rex.on("terminal.program_resume_changed", function(ctx, event)
  local state = "no selected report"
  for _, record in ipairs(event.records or {}) do
    if record.chosen and record.trusted then
      state = "trusted report selected"
      break
    end
  end
  print(ctx.block_id, event.reason or "changed", state)
end)
