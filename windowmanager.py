import json
import os
import shlex
import subprocess

import monitors
import util
import virtualdesktops


# Returns true if the XDG session desktop is as expected
def check_desktop(expected):
    return os.getenv("XDG_SESSION_DESKTOP") == expected

def is_bspwm():
    return check_desktop("bspwm")

def is_hyprland():
    return check_desktop("hyprland")

def aerospace(args):
    """Runs an aerospace subcommand, returns its stripped stdout."""
    return subprocess.check_output(["aerospace"] + shlex.split(args)).decode().strip()

def get_focused_monitor():
    if util.is_mac():
        return aerospace("list-monitors --focused --format %{monitor-id}")
    if is_bspwm():
        return subprocess.check_output(shlex.split(
            "bspc query -M -d focused --names")).decode().strip()
    if is_hyprland():
        raw =  subprocess.check_output(shlex.split("hyprctl monitors")).decode().strip()
        current_monitor_id = None
        for line in raw.split("\n"):
            if line.startswith("Monitor "):
                current_monitor_id = line.split(" ")[1]
            line = line.strip()
            if "focused" in line and "yes" in line:
                return current_monitor_id

def get_monitor_ids():
    if util.is_mac():
        return aerospace("list-monitors --format %{monitor-id}").split("\n")
    if is_bspwm():
        # Faster than using xrandr
        return subprocess.check_output(shlex.split(
            "bspc query -M --names")).decode().strip().split("\n")
    connected_monitors = [m for m in monitors.get_monitors() if m.connected]
    return [m.input_id for m in connected_monitors]

def focus_monitor_with_id(monitor_id):
    if util.is_mac():
        subprocess.run(["aerospace", "focus-monitor", str(monitor_id)])
    elif is_bspwm():
        os.system("bspc monitor -f " + monitor_id)
    elif is_hyprland():
        cmd = "hyprctl dispatch focusmonitor " + monitor_id
        os.system(cmd)

def get_focused_workspace_name():
    if util.is_mac():
        return aerospace("list-workspaces --focused")
    if is_bspwm():
        return subprocess.check_output(shlex.split(
            "bspc query -D -d focused --names")).decode().strip()
    if is_hyprland():
        raw = subprocess.check_output(shlex.split(
            "hyprctl activeworkspace")).decode().strip()
        return raw.split("\n")[0].split(" ")[2]
    return "1"

def toggle_fullscreen():
    if util.is_mac():
        subprocess.run(["aerospace", "fullscreen"])
    elif is_bspwm():
        cmd = "bspc query -N -n 'focused.fullscreen'"
        is_fullscreen = False
        try:
            fullscreen_node = subprocess.check_output(shlex.split(cmd)).decode().strip()
            is_fullscreen = fullscreen_node != ""
        except subprocess.CalledProcessError as e:
            pass
        os.system("bspc node -t " + ("tiled" if is_fullscreen else "fullscreen"))
    elif is_hyprland():
        os.system("hyprctl dispatch fullscreen")

def focus_workspace_with_name(name):
    start = util.current_time_milliseconds()
    if util.is_mac():
        subprocess.run(["aerospace", "workspace", str(name)])
    elif is_bspwm():
        os.system("bspc desktop -f " + str(name))
    elif is_hyprland():
        # Name is actually a 1-based index
        name = int(name)
        # The workspace may not exist yet, ensure it lives
        cmd = "hyprctl dispatch workspace " + str(name)
        os.system(cmd)
        util.log_time(start, "Dispatched ws " + str(name))
        ensure_workspace(name, 3, 3) # TODO: configure
        util.log_time(start, "Ensured ws " + str(name))

def ensure_workspace(index, n_rows, n_cols):
    # index is 1-based
    square = n_rows * n_cols
    name = virtualdesktops.name_from_index(index, n_rows, n_cols)
    ms = monitors.get_monitors()
    corresponding_monitor = ms[(index - 1) // square].input_id
    if is_hyprland():
        cmd = f"hyprctl dispatch moveworkspacetomonitor {index} {corresponding_monitor}"
        os.system(cmd)
        cmd = f"hyprctl dispatch renameworkspace {index} {name}"
        os.system(cmd)
        # cmd = "hyprctl dispatch workspaceopt persistent"
        # os.system(cmd)

# Lua run inside Hammerspoon to show a popup. Canvases are kept in a global
# table (the "hs" IPC shares one Lua state) so that a notification with the
# same id replaces the previous one.
_HS_NOTIFY_LUA = """
_sak_notifications = _sak_notifications or {}
local text, icon, id, progress, seconds = __TEXT__, __ICON__, __ID__, __PROGRESS__, __SECONDS__
id = id or tostring(hs.timer.absoluteTime())

local old = _sak_notifications[id]
if old then old.timer:stop(); old.canvas:delete(0) end

local img = icon and hs.image.imageFromPath(icon)
local w, h, pad, icon_size = 300, 120, 12, 100
local f = hs.screen.mainScreen():frame()
local c = hs.canvas.new({x = f.x + (f.w - w) / 2, y = f.y + (f.h - h) / 2, w = w, h = h})
c:level(hs.canvas.windowLevels.overlay)
c:behavior({"canJoinAllSpaces", "stationary"})
c[1] = {type = "rectangle", action = "fill", fillColor = {white = 0.1, alpha = 0.92},
        roundedRectRadii = {xRadius = 12, yRadius = 12}}
local text_x = pad
if img then
  c[#c + 1] = {type = "image", image = img, imageScaling = "scaleProportionally",
               frame = {x = pad, y = (h - icon_size) / 2, w = icon_size, h = icon_size}}
  text_x = pad * 2 + icon_size
end
c[#c + 1] = {type = "text", text = text, textSize = 16, textColor = {white = 1},
             frame = {x = text_x, y = (h - 22) / 2, w = w - text_x - pad, h = 24}}
if progress then
  local p = math.max(0, math.min(100, progress)) / 100
  local bar_w = w - 2 * pad
  c[#c + 1] = {type = "rectangle", action = "fill", fillColor = {white = 0.35},
               frame = {x = pad, y = h - 10, w = bar_w, h = 4}}
  c[#c + 1] = {type = "rectangle", action = "fill", fillColor = {white = 1},
               frame = {x = pad, y = h - 10, w = bar_w * p, h = 4}}
end
c:show()

local entry = {canvas = c}
entry.timer = hs.timer.doAfter(seconds, function()
  c:delete(0.15)
  _sak_notifications[id] = nil
end)
_sak_notifications[id] = entry
"""

def notify(text, icon_path=None, replace_id=None, progress=None):
    time_ms = 500
    if util.is_mac():
        # Uses Hammerspoon (needs its "hs" CLI / IPC enabled): a transient
        # canvas popup, similar to the short-lived dunst notifications on Linux.
        def lua_value(v):
            # JSON strings are valid Lua strings (up to control characters).
            return "nil" if v is None else json.dumps(str(v), ensure_ascii=False)
        script = (_HS_NOTIFY_LUA
            .replace("__TEXT__", lua_value(text))
            .replace("__ICON__", lua_value(icon_path))
            .replace("__ID__", lua_value(replace_id))
            .replace("__PROGRESS__", "nil" if progress is None else str(float(progress)))
            .replace("__SECONDS__", str(time_ms / 1000)))
        subprocess.run(["hs", "-c", script])
    elif is_bspwm() or is_hyprland():
        # Should work for both as long as "dunst" is running.
        icon_option = "" if icon_path is None else "--icon " + icon_path
        replace_option = "" if replace_id is None else "--replace-id=\"" + str(replace_id) + "\""
        progress_option = "" if progress is None else f"--hint=int:value:{round(progress)}"
        # In BSPWM, the icon is enough, no need for text for now.
        cmd = (
            "notify-send "
            "--urgency=low "
            f"--expire-time={time_ms} "
            f"'{text}' "
            f"{icon_option} "
            f"{replace_option} "
            f"{progress_option}"
        )
        os.system(cmd)

# Returns a workspace index, 1-based
def select_target_workspace(n_rows, n_cols, current, direction):
    target = current
    if direction == "l":
        is_leftmost = current % n_cols == 1
        if not is_leftmost:
            target = current - 1
    if direction == "r":
        is_rightmost = current % n_cols == 0
        if not is_rightmost:
            target = current + 1
    if direction == "u":
        is_topmost = current <= n_cols
        if not is_topmost:
            target = current - n_cols
    if direction == "d":
        is_bottommost = current > (n_rows - 1) * n_cols
        if not is_bottommost:
            target = current + n_cols

    return target

def move_mouse_to_center_of_monitor(monitor_id):
    """Move the mouse to the center of the specified monitor."""
    if util.is_mac():
        # Not needed: AeroSpace's focus-follows-mouse / move-mouse handle it.
        return

    offset_x = 0
    connected_monitors = [m for m in monitors.get_monitors() if m.connected]

    monitor_to_focus = None
    for m in connected_monitors:
        if monitor_id == m.input_id:
            monitor_to_focus = m
            break
        else:
            offset_x += m.get_resolution().width
    if not monitor_to_focus:
        print("Could not find monitor " + monitor_id)
    res = monitor_to_focus.get_resolution()

    center_x = offset_x + res.width / 2
    center_y = res.height / 2
    try:
        subprocess.run(['xdotool', 'mousemove', str(center_x), str(center_y)])
    except subprocess.CalledProcessError as e:
        print("Error moving mouse:", e)

def focus_window_under_cursor():
    """Focus the window currently under the mouse pointer, if any."""
    if not is_hyprland():
        return

    def hyprctl_json(what):
        return json.loads(subprocess.check_output(["hyprctl", what, "-j"]))

    cursor = hyprctl_json("cursorpos")
    x, y = cursor["x"], cursor["y"]
    # Only windows on workspaces that are currently shown can be under the cursor.
    visible_ws_ids = set()
    special_ws_ids = set()
    for m in hyprctl_json("monitors"):
        visible_ws_ids.add(m["activeWorkspace"]["id"])
        if m["specialWorkspace"]["id"] != 0:
            special_ws_ids.add(m["specialWorkspace"]["id"])
    candidates = []
    for c in hyprctl_json("clients"):
        if not c["mapped"] or c["hidden"]:
            continue
        ws_id = c["workspace"]["id"]
        if ws_id not in visible_ws_ids and ws_id not in special_ws_ids and not c["pinned"]:
            continue
        (cx, cy), (w, h) = c["at"], c["size"]
        if cx <= x < cx + w and cy <= y < cy + h:
            candidates.append(c)
    if not candidates:
        return
    # Pick the topmost window: special workspace, then fullscreen, then
    # floating/pinned, then tiled. Ties go to the most recently focused.
    top = min(candidates, key=lambda c: (
        c["workspace"]["id"] not in special_ws_ids,
        not c["fullscreen"],
        not (c["floating"] or c["pinned"]),
        c["focusHistoryID"],
    ))
    # Focusing a window warps the cursor to it by default, which we don't want
    # here, so temporarily disable warps.
    no_warps = subprocess.check_output(
        ["hyprctl", "getoption", "cursor:no_warps", "-j"])
    no_warps = json.loads(no_warps)["int"]
    batch = (
        "keyword cursor:no_warps 1;"
        f" dispatch focuswindow address:{top['address']};"
        f" keyword cursor:no_warps {no_warps}"
    )
    subprocess.run(["hyprctl", "--batch", batch], stdout=subprocess.DEVNULL, check=False)
