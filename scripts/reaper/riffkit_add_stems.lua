-- @description Riffkit: add stems to this project
--
-- Pick a song. Riffkit splits it in the background, and its stems, lyrics,
-- chords and click are added to the project you are in, as new tracks at the
-- edit cursor or at the start. Your own tracks, tempo and markers stay as they
-- are, and Undo takes the new tracks out in one step.
--
-- Install: riffkit setup-reaper, then load the script once from the action
-- list. It needs the "make practice projects" script beside it, which has the
-- code for both.

RIFFKIT_ADD = true
local _, script = reaper.get_action_context()
local folder = script:match("^(.*[/\\])") or ""
for _, name in ipairs({ "Riffkit - make practice projects.lua", "riffkit_make_practice_projects.lua" }) do
  if reaper.file_exists(folder .. name) then return dofile(folder .. name) end
end
reaper.ShowMessageBox("Part of Riffkit is missing beside this script.\n\nIn a terminal, run: riffkit setup-reaper",
  "Riffkit: add stems to this project", 0)
