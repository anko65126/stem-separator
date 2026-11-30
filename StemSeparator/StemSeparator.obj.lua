-- StemSeparator.obj.lua
-- AviUtl custom-object script: audio stem separation launcher.
--
-- What this script does / does NOT do:
--   * This Lua script does NOT perform the separation itself.
--     Separation is heavy AI work (Demucs) and is delegated to the
--     external Python program "backend/split.py" via os.execute.
--   * Lua scripts inside AviUtl cannot add objects to the timeline.
--     After separation finishes, drag the generated .exo file onto
--     the timeline yourself (see README / operation memo).
--   * UNVERIFIED on a real AviUtl installation: this file follows
--     the published AviUtl script parameter-comment format
--     (--file@ / --select@ / --check@), but it has not been run
--     inside AviUtl yet. Verify on a real machine before release.
--
-- Install:
--   Put this whole "StemSeparator" folder into AviUtl's script
--   folder (the "script" folder next to aviutl.exe) and restart
--   AviUtl. This script then appears in the custom-object list.
--
-- Folder layout assumed by this script:
--   script/StemSeparator/StemSeparator.obj.lua   (this file)
--   script/StemSeparator/setup.bat               (first-run auto setup)
--   script/StemSeparator/backend/split.py
--   script/StemSeparator/backend/app.py
--   script/StemSeparator/backend/settings.json
--   script/StemSeparator/backend/runtime/        (created by setup)
--
-- First run: if no usable Python runtime is found, this script
-- launches setup.bat instead of failing. The setup downloads a
-- portable Python + Demucs + ffmpeg INTO backend/runtime/ (no
-- system installs, no admin rights). After it finishes, tick
-- "Run separation now" again and separation starts normally.
--
-- Parameters (AviUtl script format):
--file@input_mp3: Input MP3 file
--select@preset: Preset, two_split=two_split, four_split=four_split, karaoke_plus_vocals=karaoke_plus_vocals, drums_only_rest=drums_only_rest
--check@run_exec: Run separation now, 0

-- Resolve this script's folder from the script path AviUtl provides.
-- obj.getinfo("script_path") is available in AviUtl ExEdit scripts;
-- fall back to a relative "StemSeparator" folder if unavailable.
local script_dir = ""
do
    local ok, path = pcall(function() return obj.getinfo("script_path") end)
    if ok and type(path) == "string" and path ~= "" then
        script_dir = path:match("^(.*)[/\\][^/\\]*$") or ""
    end
end
if script_dir == "" then
    script_dir = "StemSeparator"
end

local backend_dir = script_dir .. "\\backend"
local split_py    = backend_dir .. "\\split.py"
local settings    = backend_dir .. "\\settings.json"
local lock_file   = backend_dir .. "\\stemseparator_running.lock"
local portable_py = backend_dir .. "\\runtime\\python\\python.exe"
local setup_bat   = script_dir .. "\\setup.bat"

-- Double-run guard: the script body is evaluated repeatedly by
-- AviUtl while the object exists. A lock file makes os.execute
-- fire at most once per separation job; split.py removes the
-- lock when finished (and a stale lock older than the job is the
-- user's cue to delete it manually -- see the operation memo).
local function file_exists(p)
    local f = io.open(p, "r")
    if f then f:close() return true end
    return false
end

if run_exec == 1 then
    if input_mp3 == nil or input_mp3 == "" then
        obj.setfont("MS UI Gothic", 24, 0)
        obj.load("text", "StemSeparator: choose an MP3 file first")
    elseif file_exists(lock_file) then
        obj.setfont("MS UI Gothic", 24, 0)
        obj.load("text", "StemSeparator: separation already running")
    else
        -- Decide how split.py will run, in order of preference:
        --   1. The portable runtime inside this folder (created by
        --      the first-run auto setup) - the normal case.
        --   2. A system Python that already has Demucs installed
        --      (manual / advanced install). find_spec only locates
        --      the package, so this check is fast.
        --   3. Neither exists -> launch setup.bat (its own console
        --      window) instead of failing, and let the user tick
        --      "Run separation now" again once setup has finished.
        local py = nil
        if file_exists(portable_py) then
            py = portable_py
        elseif os.execute('python -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec(\'demucs\') else 1)" >nul 2>&1') == 0 then
            py = "python"
        end

        -- Create the lock first, so this fires at most once.
        -- split.py removes the lock when it exits, and
        -- setup-runtime.ps1 removes it when a setup run ends;
        -- a stale lock is deleted by hand (see the operation memo).
        local lf = io.open(lock_file, "w")
        if lf then lf:write("running\n") lf:close() end

        if py == nil then
            os.execute('start "" "' .. setup_bat .. '"')

            obj.setfont("MS UI Gothic", 24, 0)
            obj.load("text", "StemSeparator: first-run setup started. When it finishes, tick Run again.")
        else
            -- Launch split.py in the background (Windows "start /b")
            -- so AviUtl does not freeze while Demucs works.
            -- split.py performs: separation -> track MP3s per
            -- settings/preset -> .exo generation.
            local cmd = 'start "" /b "' .. py .. '" "' .. split_py .. '" "'
                .. input_mp3 .. '" --settings "' .. settings
                .. '" --preset ' .. tostring(preset)
            os.execute(cmd)

            obj.setfont("MS UI Gothic", 24, 0)
            obj.load("text", "StemSeparator: started. When finished, drag the .exo onto the timeline.")
        end
    end
else
    obj.setfont("MS UI Gothic", 24, 0)
    obj.load("text", "StemSeparator (launcher only - separation runs externally)")
end
