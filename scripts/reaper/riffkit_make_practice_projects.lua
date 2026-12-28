-- @description Riffkit: make practice projects
--
-- Pick one or more songs. Riffkit makes a REAPER project for each one in the
-- background, and each finished project opens in a new tab. The project you
-- are in stays as it is and stays in front.
--
-- Install: riffkit setup-reaper, then load the script once from the action
-- list. scripts/reaper/README.md has the steps.
--
-- Song paths go to Riffkit in a file, never on a command line, so quotes,
-- spaces and non-English letters can't break anything. riffkit_batch.py
-- describes the files the two share.
--
-- riffkit_add_stems.lua runs this script too, with RIFFKIT_ADD set. Then one
-- song's tracks go into the project the user is in, and no tab is opened.

local r = reaper
local ADD = RIFFKIT_ADD == true
local TITLE = ADD and "Riffkit: add stems to this project" or "Riffkit: make practice projects"
local INSTALL_URL = "https://github.com/owencorpening/riffkit#quick-start"
local START_TIMEOUT = 90 -- seconds to wait for Riffkit's first line
local NEW_TAB = 41929    -- New project tab (ignore default template)

local M = {}
M.windows = r.GetOS():match("^Win") ~= nil
M.sep = package.config:sub(1, 1)

-- ── Text and commands ──────────────────────────────────────────────────────

local ESCAPES = { ["\\"] = "\\\\", ["\t"] = "\\t", ["\n"] = "\\n", ["\r"] = "\\r" }
local BACK = { ["\\"] = "\\", t = "\t", n = "\n", r = "\r" }

function M.join_fields(...)
  local out = {}
  for i, field in ipairs({ ... }) do out[i] = (field:gsub("[\\\t\n\r]", ESCAPES)) end
  return table.concat(out, "\t")
end

function M.split_fields(line)
  local out = {}
  for field in (line .. "\t"):gmatch("([^\t]*)\t") do
    out[#out + 1] = (field:gsub("\\(.?)", function(c) return BACK[c] or "" end))
  end
  return out
end

function M.quote(arg)
  if M.windows then return '"' .. arg:gsub("\\$", "\\\\") .. '"' end -- a Windows path can't hold a "
  return "'" .. arg:gsub("'", "'\\''") .. "'"
end

function M.command_line(args)
  local out = {}
  for i, arg in ipairs(args) do out[i] = M.quote(arg) end
  return table.concat(out, " ")
end

local function with(args, ...)
  local all = { table.unpack(args) }
  for _, extra in ipairs({ ... }) do all[#all + 1] = extra end
  return all
end

local function read_file(path)
  local f = io.open(path, "rb")
  if not f then return nil end
  local text = f:read("a")
  f:close()
  return text
end

-- Run a short command and wait. Returns its exit code (nil if it didn't
-- start) and what it printed.
function M.run_and_wait(args)
  local result
  if M.windows then
    result = r.ExecProcess(M.command_line(args), 20000)
  else
    local p = io.popen("{ " .. M.command_line(args) .. "; } 2>/dev/null </dev/null", "r")
    if p then
      local text = p:read("a")
      local _, _, code = p:close()
      result = code .. "\n" .. text
    end
  end
  if not result then return nil, "" end
  local code, text = result:match("^(%-?%d+)\r?\n(.*)$")
  return tonumber(code), ((text or ""):gsub("\r", ""))
end

function M.run_in_background(args)
  if M.windows then
    r.ExecProcess(M.command_line(args), -2) -- don't wait; minimized
  else
    os.execute(M.command_line(args) .. " >/dev/null 2>&1 </dev/null &")
  end
end

-- ── Finding Riffkit ────────────────────────────────────────────────────────

-- `riffkit setup-reaper` writes riffkit_command.txt beside this script: the
-- program and its arguments, one per line. REAPER started from a menu often
-- doesn't have the terminal's PATH. After that, the places uv and pipx use.
function M.find_riffkit(script_dir)
  local text = read_file(script_dir .. "riffkit_command.txt")
  if text then
    local args, found = {}, true
    for line in text:gmatch("[^\r\n]+") do
      args[#args + 1] = line
      found = found and r.file_exists(line)
    end
    if #args > 0 and found then return args end
  end
  local places
  if M.windows then
    places = { (os.getenv("USERPROFILE") or "") .. "\\.local\\bin\\riffkit.exe" }
  else
    places = { (os.getenv("HOME") or "") .. "/.local/bin/riffkit",
               "/usr/local/bin/riffkit", "/opt/homebrew/bin/riffkit" }
  end
  for _, path in ipairs(places) do
    if r.file_exists(path) then return { path } end
  end
  return nil
end

local function say(text) r.ShowMessageBox(text, TITLE, 0) end

function M.say_not_installed()
  say("Riffkit isn't installed, or REAPER can't find it.\n\n" ..
      "1. Install it: " .. INSTALL_URL .. "\n" ..
      "2. In a terminal, run: riffkit setup-reaper\n" ..
      "3. Run this action again.")
end

-- The usage notice, the same one the command shows on its first run. It is
-- recorded as accepted only after OK is pressed here.
function M.notice_accepted(riffkit)
  local code, text = M.run_and_wait(with(riffkit, "rights", "--status"))
  if code ~= 0 then
    say("Riffkit didn't start. In a terminal, run: riffkit doctor\n\n" .. M.command_line(riffkit))
    return false
  end
  if text:match("^accepted\n") then return true end
  local version, notice = text:match("^needed (%S+)\n(.*)$")
  if not version then
    say("This Riffkit is too old for this action. Update Riffkit, then run: riffkit setup-reaper")
    return false
  end
  if r.ShowMessageBox(notice .. "\nPress OK for \"I understand\".", TITLE, 1) ~= 1 then return false end
  if M.run_and_wait(with(riffkit, "rights", "--accept", version)) ~= 0 then
    say("Riffkit couldn't save your answer to the notice, so nothing was started.")
    return false
  end
  return true
end

-- ── A run ──────────────────────────────────────────────────────────────────

-- run = { dir, songs = {{name, state, detail}}, step, finished, code, error }
function M.new_run(dir)
  return { dir = dir, songs = {}, step = "Starting Riffkit", offset = 0, started = r.time_precise(), queue = {} }
end

local function new_job()
  local dir = table.concat({ r.GetResourcePath(), "Data", "Riffkit",
    os.date("%Y%m%d-%H%M%S") .. string.format("-%03d", math.floor(r.time_precise() * 1000) % 1000) }, M.sep)
  r.RecursiveCreateDirectory(dir, 0)
  return dir
end

function M.start(riffkit, songs, output)
  local dir = new_job()
  local f = io.open(dir .. M.sep .. "request.txt", "wb")
  if not f then return nil, "Couldn't write to " .. dir end
  f:write(M.join_fields("output", output), "\n")
  for _, song in ipairs(songs) do f:write(M.join_fields("song", song), "\n") end
  f:close()
  M.run_in_background(with(riffkit, "--job", dir))
  return M.new_run(dir)
end

-- One line of progress.txt.
function M.apply(run, line)
  local f = M.split_fields(line)
  local kind, n = f[1], tonumber(f[2])
  if kind == "song" then
    run.total = tonumber(f[3])
    run.songs[n] = { name = f[4], state = "working" }
    run.step = "Starting"
  elseif kind == "step" then
    run.step = f[2]
  elseif kind == "done" then
    run.songs[n].state = "done"
    run.queue[#run.queue + 1] = { song = run.songs[n], path = f[3] }
  elseif kind == "failed" then
    run.songs[n].state, run.songs[n].detail = "failed", f[4]
  elseif kind == "error" then
    run.error = f[2]
  elseif kind == "end" then
    run.finished, run.code = true, tonumber(f[2])
  end
end

function M.poll(run)
  if run.finished then return end
  local f = io.open(run.dir .. M.sep .. "progress.txt", "rb")
  if f then
    f:seek("set", run.offset)
    local text = f:read("a") or ""
    f:close()
    local whole = text:match("^.*\n") -- a half-written line waits for the next look
    if whole then
      run.offset = run.offset + #whole
      for line in whole:gmatch("([^\n]*)\n") do M.apply(run, line) end
    end
  end
  if run.offset == 0 and r.time_precise() - run.started > START_TIMEOUT then
    run.finished, run.code = true, 1
    run.error = "Riffkit didn't start. In a terminal, run: riffkit doctor"
  end
end

local function already_open(path)
  for i = 0, 10000 do
    local project, name = r.EnumProjects(i)
    if not project then return false end
    if name == path then return true end
  end
end

-- Open finished projects, each in its own tab, then come back to the tab the
-- user is in. Changing tabs can stop playback, so wait until it is stopped.
function M.open_finished(run)
  if #run.queue == 0 then return end
  run.waiting = r.GetPlayState() ~= 0
  if run.waiting then return end
  for _, item in ipairs(run.queue) do
    if already_open(item.path) then
      item.song.detail = "already open; close it and open it again to see the new version"
    else
      local mine = r.EnumProjects(-1)
      r.Main_OnCommand(NEW_TAB, 0)
      r.Main_openProject("noprompt:" .. item.path)
      r.SelectProjectInstance(mine)
      item.song.detail = "opened in a new tab"
    end
  end
  run.queue = {}
end

-- ── Adding to the project the user is in ───────────────────────────────────

local function project_name(path) return path:match("[^/\\]+$") or "the unsaved project" end

function M.show_time(seconds)
  local whole = math.floor(seconds * 100 + 0.5) / 100
  return string.format("%d:%05.2f", whole // 60, whole % 60)
end

-- Where the song goes: this project, at this time. Taken when the user presses
-- the button, so moving the cursor during the run changes nothing.
function M.target(at_cursor)
  local project, path = r.EnumProjects(-1)
  return { project = project, path = path, at = at_cursor and r.GetCursorPositionEx(project) or 0 }
end

-- A new song's files go beside a saved project, where they can move with it. In a
-- folder of their own, so that a project the user has of the song isn't made anew.
function M.output_for(path, otherwise)
  return (path:match("^(.*)[/\\][^/\\]*$") or otherwise) .. M.sep .. "Riffkit"
end

-- A song Riffkit has done already needs no run.
function M.start_adding(riffkit, song, output, target)
  local run, why
  if song:lower():match("%.rpp$") then
    run = M.new_run(new_job())
    run.total, run.finished, run.code, run.step = 1, true, 0, "Adding the tracks"
    run.songs[1] = { name = song:match("[^/\\]+$"), state = "done" }
    run.queue[1] = { song = run.songs[1], path = song }
  else
    run, why = M.start(riffkit, { song }, output)
  end
  if run then run.riffkit, run.target = riffkit, target end
  return run, why
end

local function tracks_of(project)
  local names = {}
  for i = 0, r.CountTracks(project) - 1 do
    local _, name = r.GetSetMediaTrackInfo_String(r.GetTrack(project, i), "P_NAME", "", false)
    names[#names + 1] = name
  end
  return names
end

-- The text of the new tracks. Riffkit names them, so that no name is taken twice.
local function ask_tracks(run, song_project)
  local f = io.open(run.dir .. M.sep .. "add.txt", "wb")
  if not f then return nil, "Couldn't write to " .. run.dir end
  f:write(M.join_fields("project", song_project), "\n", M.join_fields("at", string.format("%.6f", run.target.at)), "\n")
  for _, name in ipairs(tracks_of(run.target.project)) do f:write(M.join_fields("name", name), "\n") end
  local _, added = r.GetProjExtState(run.target.project, "riffkit", "added")
  f:write(M.join_fields("added", added or ""), "\n")
  f:close()
  local code, said = M.run_and_wait(with(run.riffkit, "--tracks", run.dir))
  if code ~= 0 then return nil, said:match("%S") and said:gsub("%s+$", "") or "Riffkit couldn't read the song's tracks" end
  local tracks = {}
  for line in (read_file(run.dir .. M.sep .. "tracks.txt") or ""):gmatch("([^\n]*)\n") do
    local field = M.split_fields(line)
    tracks[#tracks + 1] = { name = field[2], text = field[3] }
  end
  tracks.added = read_file(run.dir .. M.sep .. "added.txt")
  return tracks
end

-- After the last track, as one undo step. True if every track was made.
local function insert(tracks)
  local all = true
  r.Undo_BeginBlock2(0)
  r.PreventUIRefresh(1)
  for _, new in ipairs(tracks) do
    local at = r.CountTracks(0)
    r.InsertTrackAtIndex(at, false)
    all = r.SetTrackStateChunk(r.GetTrack(0, at), new.text, false) and all
  end
  -- Where the song is, for the TV and phone pages. Undo doesn't take this back, but
  -- they look for the song's tracks too.
  if tracks.added then r.SetProjExtState(0, "riffkit", "added", tracks.added) end
  r.PreventUIRefresh(-1)
  r.TrackList_AdjustWindows(false)
  r.UpdateArrange()
  r.Undo_EndBlock2(0, "Riffkit: add stems", -1)
  return all
end

-- What to say about the project the song was meant for, if it isn't as it was.
local function target_gone(target)
  if not r.ValidatePtr(target.project, "ReaProject*") then return "The project was closed, so nothing was added." end
  local _, now
  for i = 0, 10000 do
    local project, path = r.EnumProjects(i)
    if not project then break end
    if project == target.project then now = path end
  end
  -- Another project opened in the same tab, or this one saved under a new name.
  if now ~= target.path and r.ShowMessageBox("The stems are ready. The project in that tab is now " ..
      project_name(now or "") .. ".\n\nAdd them to it?", TITLE, 4) ~= 6 then
    return "Nothing was added."
  end
end

function M.add_finished(run)
  if #run.queue == 0 then return end
  run.waiting = r.GetPlayState() ~= 0
  if run.waiting then return end
  local item = table.remove(run.queue, 1)
  local files = "\n\nThe song's files are in\n" .. (item.path:match("^(.*)[/\\]") or item.path)
  local why, tracks = target_gone(run.target), nil
  if not why then tracks, why = ask_tracks(run, item.path) end
  if why then
    item.song.state, item.song.detail, run.result = "failed", why, why .. files
    return
  end
  local mine = r.EnumProjects(-1)
  if mine ~= run.target.project then r.SelectProjectInstance(run.target.project) end
  local all = insert(tracks)
  local names = {}
  for i, track in ipairs(tracks) do names[i] = track.name end
  local _, path = r.EnumProjects(-1)
  if mine ~= run.target.project then r.SelectProjectInstance(mine) end
  item.song.detail = #names .. " tracks added at " .. M.show_time(run.target.at)
  run.result = (all and "Added to " or "REAPER didn't take every track. Undo, then try again. Added to ") ..
    project_name(path) .. " at " .. M.show_time(run.target.at) .. ":\n" .. table.concat(names, ", ") ..
    ".\n\nYour own tracks are as they were. Undo takes the new ones out." .. files .. "\nKeep them there: the project plays them." ..
    (path == "" and "\n\nThis project isn't saved yet. Save it to keep the new tracks." or "")
end

function M.summary(run)
  if run.result then return run.result end
  local ok, lines = 0, {}
  for _, song in ipairs(run.songs) do
    if song.state == "done" then ok = ok + 1 end
    if song.state == "failed" then lines[#lines + 1] = song.name .. ": " .. song.detail end
  end
  if run.error then return run.error end
  local text = ok .. " of " .. (run.total or 0) .. " songs worked."
  if #lines > 0 then text = text .. "\n\n" .. table.concat(lines, "\n") end
  return text
end

function M.show_log(run)
  r.ShowConsoleMsg((read_file(run.dir .. M.sep .. "log.txt") or "There is no log.\n") ..
                   "\nLog: " .. run.dir .. M.sep .. "log.txt\n")
end

-- ── Choosing songs ─────────────────────────────────────────────────────────

-- JS_Dialog_BrowseForOpenFiles gives one path, or the folder and then the
-- names, separated by zero bytes. Newer versions repeat full paths.
function M.split_picked(text)
  local parts = {}
  for part in (text .. "\0"):gmatch("([^%z]*)%z") do
    if part ~= "" then parts[#parts + 1] = part end
  end
  if #parts < 2 then return parts end
  local folder, out = parts[1]:gsub("[/\\]$", ""), {}
  for i = 2, #parts do
    local full = parts[i]:match("^/") or parts[i]:match("^%a:[/\\]") or parts[i]:match("^\\\\")
    out[#out + 1] = full and parts[i] or folder .. M.sep .. parts[i]
  end
  return out
end

-- Several at once with the js_ReaScriptAPI extension, else one per press.
local function pick_songs()
  if r.APIExists("JS_Dialog_BrowseForOpenFiles") then
    local filter = "Audio\0*.wav;*.mp3;*.flac;*.m4a;*.ogg;*.opus;*.aif;*.aiff;*.aac;*.wma" .. (ADD and ";*.rpp" or "") .. "\0All files\0*.*\0\0"
    local ok, text = r.JS_Dialog_BrowseForOpenFiles("Songs for Riffkit", "", "", filter, true)
    return ok == 1 and M.split_picked(text) or {}
  end
  local ok, path = r.GetUserFileNameForRead("", "Song for Riffkit", "")
  return ok and { path } or {}
end

function M.add(list, paths)
  for _, path in ipairs(paths) do
    local known = false
    for _, have in ipairs(list) do known = known or have == path end
    if not known then list[#list + 1] = path end
  end
end

-- Adding is for one song at a time: the last one chosen.
function M.choose(list, paths)
  if ADD and #paths > 0 then
    for i = #list, 1, -1 do list[i] = nil end
    paths = { paths[#paths] }
  end
  M.add(list, paths)
end

local function default_output()
  local saved = r.GetExtState("riffkit", "output")
  if saved ~= "" then return saved end
  return (os.getenv(M.windows and "USERPROFILE" or "HOME") or r.GetProjectPath("")) .. M.sep .. "riffkit-projects"
end

local function change_output(now)
  local ok, folder
  if r.APIExists("JS_Dialog_BrowseForFolder") then
    ok, folder = r.JS_Dialog_BrowseForFolder("Where projects go", now)
    ok = ok == 1
  else
    ok, folder = r.GetUserInputs(TITLE, 1, "Folder for projects:,separator=\n,extrawidth=320", now)
  end
  if not ok or folder == "" then return now end
  r.SetExtState("riffkit", "output", folder, true)
  return folder
end

-- ── The window ─────────────────────────────────────────────────────────────

local ui = { songs = {}, scroll = 0, clicked = false, down = false }

local function text_at(x, y, text, width, shade)
  gfx.set(shade or 0.9, shade or 0.9, shade or 0.9)
  if gfx.measurestr(text) > width then
    local len = utf8.len(text)
    while len and len > 1 and gfx.measurestr(text .. "...") > width do
      len = len - 1
      text = text:sub(1, utf8.offset(text, len + 1) - 1)
    end
    text = text .. "..."
  end
  gfx.x, gfx.y = x, y
  gfx.drawstr(text)
end

local function button(label, x, y, enabled)
  local w, h = gfx.measurestr(label) + 24, 28
  local over = enabled and gfx.mouse_x >= x and gfx.mouse_x < x + w and gfx.mouse_y >= y and gfx.mouse_y < y + h
  local shade = over and 0.42 or 0.3
  gfx.set(shade, shade, shade)
  gfx.rect(x, y, w, h)
  text_at(x + 12, y + 6, label, w, enabled and 1 or 0.5)
  return over and ui.clicked, x + w + 8
end

local function rows(list, top, bottom, draw)
  local fit = math.max(1, (bottom - top) // 22)
  ui.scroll = math.max(0, math.min(ui.scroll, #list - fit))
  for i = 1, math.min(fit, #list) do draw(list[i + ui.scroll], top + (i - 1) * 22, i + ui.scroll) end
end

local function draw_add_buttons(x)
  local project, path = r.EnumProjects(-1)
  local cursor = "At the edit cursor (" .. M.show_time(r.GetCursorPositionEx(project)) .. ")"
  local hit
  hit, x = button(ui.at_start and "At the start" or cursor, x, gfx.h - 40, true)
  if hit then ui.at_start = not ui.at_start end
  if button("Add stems", x, gfx.h - 40, #ui.songs > 0) then
    ui.output = M.output_for(path, default_output())
    local run, why = M.start_adding(ui.riffkit, ui.songs[1], ui.output, M.target(not ui.at_start))
    if run then ui.run, ui.scroll = run, 0 else say(why) end
  end
end

local function draw_choosing()
  text_at(12, 12, ADD and "Choose a song, or drop it here. Or the .RPP of a song Riffkit has done already."
    or "Add songs, or drop them (or a folder of songs) here.", gfx.w - 24)
  local remove
  rows(ui.songs, 44, gfx.h - 84, function(path, y, i)
    text_at(12, y, path:match("[^/\\]+$") or path, gfx.w - 100)
    local over = gfx.mouse_x > gfx.w - 80 and gfx.mouse_y >= y and gfx.mouse_y < y + 22
    text_at(gfx.w - 74, y, "Remove", 70, over and 1 or 0.6)
    if over and ui.clicked then remove = i end
  end)
  if remove then table.remove(ui.songs, remove) end

  local _, path = r.EnumProjects(-1)
  text_at(12, gfx.h - 72, ADD and "New tracks go in " .. project_name(path) .. ", files in " .. M.output_for(path, default_output())
    or "Projects go to: " .. ui.output, gfx.w - 24, 0.7)
  local hit, x = button(ADD and "Choose song..." or "Add songs...", 12, gfx.h - 40, true)
  if hit then M.choose(ui.songs, pick_songs()) end
  if ADD then return draw_add_buttons(x) end
  hit, x = button("Folder for projects...", x, gfx.h - 40, true)
  if hit then ui.output = change_output(ui.output) end
  hit = button("Make projects", x, gfx.h - 40, #ui.songs > 0)
  if hit then
    local run, why = M.start(ui.riffkit, ui.songs, ui.output)
    if run then ui.run, ui.scroll = run, 0 else say(why) end
  end
end

local MARK = { working = "...", done = "ok", failed = "failed" }

local function draw_run(run)
  local head
  if run.finished then
    head = run.error or M.summary(run):match("^[^\n]*")
  else
    local spent = math.floor(r.time_precise() - run.started)
    head = string.format("%s  (song %d of %s, %d:%02d so far)", run.step, math.max(1, #run.songs),
                         run.total or "?", spent // 60, spent % 60)
  end
  text_at(12, 12, head, gfx.w - 24)
  rows(run.songs, 44, gfx.h - 84, function(song, y)
    local detail = song.detail and ("  -  " .. song.detail) or ""
    text_at(12, y, MARK[song.state], 50, song.state == "failed" and 1 or 0.6)
    text_at(64, y, song.name .. detail, gfx.w - 76)
  end)
  local note = "You can keep working in REAPER, or close this window; Riffkit carries on."
  if run.waiting then
    note = "Press Stop in REAPER to " .. (ADD and "add the stems." or "open the finished projects.")
  elseif run.finished then
    note = ADD and (run.result or ""):gsub("%s+", " ") or "Projects are in " .. ui.output
  end
  text_at(12, gfx.h - 72, note, gfx.w - 24, 0.7)
  local hit, x = button("Show log", 12, gfx.h - 40, true)
  if hit then M.show_log(run) end
  if button(ADD and "Another song" or "More songs", x, gfx.h - 40, run.finished and #run.queue == 0) then ui.run, ui.songs = nil, {} end
end

local function loop()
  local run = ui.run
  if run and r.time_precise() - (ui.looked or 0) > 0.25 then
    ui.looked = r.time_precise()
    M.poll(run)
    if ADD then
      local before = run.result
      M.add_finished(run)
      if run.result ~= before and not ui.closed then say(run.result) end
    else
      M.open_finished(run)
    end
  end
  if ui.closed then -- the window was closed during a run: finish quietly
    if run.finished and #run.queue == 0 then return say(M.summary(run)) end
    return r.defer(loop)
  end

  local down = gfx.mouse_cap & 1 == 1
  ui.clicked, ui.down = down and not ui.down, down
  if gfx.mouse_wheel ~= 0 then
    ui.scroll, gfx.mouse_wheel = ui.scroll - (gfx.mouse_wheel > 0 and 1 or -1), 0
  end
  local dropped = {}
  while true do
    local ok, path = gfx.getdropfile(#dropped)
    if ok ~= 1 and ok ~= true then break end
    dropped[#dropped + 1] = path
  end
  if #dropped > 0 then
    gfx.getdropfile(-1)
    if not run then M.choose(ui.songs, dropped) end
  end

  gfx.set(0.16, 0.16, 0.16)
  gfx.rect(0, 0, gfx.w, gfx.h)
  if run then draw_run(run) else draw_choosing() end
  gfx.update()
  if gfx.getchar() < 0 then
    if not run or (run.finished and #run.queue == 0) then return end
    ui.closed = true
  end
  r.defer(loop)
end

function M.main()
  local _, script = r.get_action_context()
  ui.riffkit = M.find_riffkit(script:match("^(.*[/\\])") or "")
  if not ui.riffkit then return M.say_not_installed() end
  if not M.notice_accepted(ui.riffkit) then return end
  ui.output = default_output()
  gfx.init(TITLE, 620, 420)
  gfx.setfont(1, "Arial", 16)
  M.choose(ui.songs, pick_songs())
  loop()
end

if RIFFKIT_TEST then return M, ui end
M.main()
