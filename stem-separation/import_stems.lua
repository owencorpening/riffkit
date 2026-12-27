-- import_stems.lua
-- Riffkit: Auto-import Demucs/UVR stems into a REAPER project
--
-- Usage:
--   1. Open stem_template.RPP (or any project with tracks named Vocals/Drums/Bass/Other;
--      Guitar, Keys and "Guitar 2"-style tracks are added when a stem needs one)
--   2. Actions > Show Action List > Load ReaScript > select this file > Run
--   3. Pick any one stem file from your stems folder when prompted
--      (the whole folder will be scanned automatically)

local r = reaper

-- Stem filename words -> target track, in track order. Same words as
-- riffkit's reaper_project.py. Bass comes before Guitar, so "bass guitar"
-- stays Bass. A file name's word nearest the end decides, so words in the
-- song's title don't ("Bass Player - vocals.wav" is Vocals).
local STEM_MAP = {
  { track = "Vocals", keywords = { "vocals", "vocal", "vox", "voice", "lead vocals" } },
  { track = "Drums",  keywords = { "drums", "drum", "percussion" } },
  { track = "Bass",   keywords = { "bass", "bass guitar" } },
  { track = "Guitar", keywords = { "guitar", "guitars", "gtr", "electric guitar", "acoustic guitar",
                                   "rhythm guitar", "lead guitar" } },
  { track = "Keys",   keywords = { "keys", "keyboard", "keyboards", "piano", "synth", "synths",
                                   "synthesizer", "organ" } },
  { track = "Other",  keywords = { "other", "melody" } },
}

-- Files that hold a mix without the vocals (or the whole mix): never a stem.
local NOT_A_STEM = {
  instrumental = "an instrumental",
  accompaniment = "an accompaniment",
  backing = "a backing track",
  karaoke = "a karaoke mix",
  original = "the original mix",
  click    = "a click track",
}
local NO_VOCALS = { no = true, without = true, minus = true }
local VOCAL_WORDS = { vocals = true, vocal = true, vox = true, voice = true }

local KEYWORD_TRACK = {}
for _, entry in ipairs(STEM_MAP) do
  for _, kw in ipairs(entry.keywords) do KEYWORD_TRACK[kw] = entry.track end
end

local AUDIO_EXTS = { wav = true, mp3 = true, flac = true, aiff = true, ogg = true }

-- Returns the track whose name matches (case-insensitive), or nil
local function find_track_by_name(name)
  for i = 0, r.CountTracks(0) - 1 do
    local track = r.GetTrack(0, i)
    local _, track_name = r.GetTrackName(track)
    if track_name:lower() == name:lower() then
      return track
    end
  end
  return nil
end

-- The words of a file name, lower case: "Song - Lead_Guitar (2)" -> song lead guitar 2
local function words_of(filename)
  local base = (filename:match("^(.+)%.[^%.]+$") or filename):lower()
  local words = {}
  for w in base:gmatch("[a-z0-9]+") do table.insert(words, w) end
  return words
end

-- Maps a bare filename (no path) to a track name, or nil and why it was skipped
local function resolve_track_name(filename)
  local words = words_of(filename)
  for i = #words, 1, -1 do
    local word, before = words[i], words[i - 1] or ""
    if NOT_A_STEM[word] then
      return nil, NOT_A_STEM[word]
    elseif VOCAL_WORDS[word] and NO_VOCALS[before] then
      return nil, "the mix without vocals"
    elseif (word == "vocals" or word == "vocal") and before == "backing" then
      return nil, "backing vocals"
    end
    local track = KEYWORD_TRACK[before .. " " .. word] or KEYWORD_TRACK[word]
    if track then return track end
  end
  return nil, "unrecognized name"
end

-- The track with this name, added at the end of the project if there is none
local function find_or_add_track(name)
  local track = find_track_by_name(name)
  if track then return track, false end
  local index = r.CountTracks(0)
  r.InsertTrackAtIndex(index, true)
  track = r.GetTrack(0, index)
  r.GetSetMediaTrackInfo_String(track, "P_NAME", name, true)
  return track, true
end

-- Insert a file at position 0 on the given track
local function insert_stem(filepath, track)
  r.SetOnlyTrackSelected(track)
  r.SetEditCurPos(0, false, false)
  r.InsertMedia(filepath, 0)
end

-- Returns a list of audio filenames in folder
local function scan_folder(folder)
  local files = {}
  local i = 0
  repeat
    local name = r.EnumerateFiles(folder, i)
    if name then
      local ext = name:match("%.([^%.]+)$")
      if ext and AUDIO_EXTS[ext:lower()] then
        table.insert(files, name)
      end
      i = i + 1
    end
  until not name
  return files
end

local function path_sep()
  return package.config:sub(1, 1) -- "/" on Unix, "\" on Windows
end

local function main()
  if r.CountTracks(0) == 0 then
    r.ShowMessageBox(
      "No tracks in the current project.\nOpen stem_template.RPP first, then run this script.",
      "Import Stems", 0)
    return
  end

  -- Ask user to pick one stem file; derive the folder from it
  local ok, filepath = r.GetUserFileNameForRead(
    "", "Select any stem file from your stems folder", "wav")
  if not ok or filepath == "" then return end

  local sep = path_sep()
  local folder = filepath:match("^(.*)" .. sep .. "[^" .. sep .. "]+$")
  if not folder then
    r.ShowMessageBox("Could not determine folder from:\n" .. filepath, "Import Stems", 0)
    return
  end

  local files = scan_folder(folder)
  if #files == 0 then
    r.ShowMessageBox("No audio files found in:\n" .. folder, "Import Stems", 0)
    return
  end

  local imported, skipped = {}, {}
  local count = {}  -- files per track so far: a second guitar goes on "Guitar 2"
  table.sort(files)

  r.Undo_BeginBlock()
  r.PreventUIRefresh(1)

  for _, filename in ipairs(files) do
    local track_name, why = resolve_track_name(filename)
    if track_name then
      count[track_name] = (count[track_name] or 0) + 1
      local name = count[track_name] == 1 and track_name or (track_name .. " " .. count[track_name])
      local track, added = find_or_add_track(name)
      insert_stem(folder .. sep .. filename, track)
      table.insert(imported, filename .. "  →  " .. name .. (added and "  (new track)" or ""))
    else
      table.insert(skipped, filename .. "  (" .. why .. ")")
    end
  end

  r.PreventUIRefresh(-1)
  r.UpdateArrange()
  r.Undo_EndBlock("Import Stems", -1)

  local lines = { "Imported " .. #imported .. " stem(s):" }
  for _, s in ipairs(imported) do table.insert(lines, "  " .. s) end
  if #skipped > 0 then
    table.insert(lines, "")
    table.insert(lines, "Skipped " .. #skipped .. ":")
    for _, s in ipairs(skipped) do table.insert(lines, "  " .. s) end
  end
  r.ShowMessageBox(table.concat(lines, "\n"), "Import Stems", 0)
end

main()