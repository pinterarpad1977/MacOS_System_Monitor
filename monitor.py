"""
A small terminal-based system monitor for UNIX systems (macOS + Linux).

Features:
- Per-core CPU usage with colored bars
- RAM usage visualization
- Network upload/download speed + sparkline history
- Top CPU-consuming processes
- Top network-consuming processes (via macOS `nettop`)
- Long-term aggregated network usage per process
- Smooth, flicker-free terminal updates using buffered rendering
- Raw terminal mode for non-blocking keyboard input
"""

import psutil
import time
import os
import sys
import termios      # Controls terminal behavior (canonical mode, echo, etc.)
import tty          # Helper to switch stdin into raw mode
import select       # Allows non-blocking keyboard input
import subprocess   # Used to call `nettop` on macOS
import re

# ─────────────────────────────────────────────────────────────────────────────
# Configuration constants
# ─────────────────────────────────────────────────────────────────────────────

BAR_LENGTH = 25
FILLED = "█"
EMPTY  = "░"
RESET = "\033[0m"
REFRESH_INTERVAL = 1
SPARKS = "▁▂▃▄▅▆▇█"
ROWS = 5  # Number of rows shown in process lists

# Runtime state
max_net_down = 0
max_net_up = 0
cpu_process_cache = {}      # Cache of psutil process objects
total_net_history = {}      # Long-term aggregated network usage
last_seen_totals = {}       # Last snapshot from nettop for delta calculation

previous_net = psutil.net_io_counters()
down_history = []
up_history = []

# ─────────────────────────────────────────────────────────────────────────────
# Utility functions
# ─────────────────────────────────────────────────────────────────────────────

def show_net_history(history, net_bytes):
    """
    Draw a sparkline history graph for network speeds.
    Keeps a rolling window of BAR_LENGTH samples.
    """
    history.append(net_bytes)
    if len(history) > BAR_LENGTH:
        history.pop(0)

    if not history:
        return ""

    max_val = max(history)
    if max_val == 0:
        return SPARKS[0] * len(history)

    return "".join(
        SPARKS[int((v / max_val) * (len(SPARKS)-1))]
        for v in history
    )


def clear_screen():
    """Clear the terminal screen on macOS, Linux, or Windows."""
    os.system('cls' if os.name == 'nt' else 'clear')


def color_for_usage(pct):
    """Return ANSI color based on usage percentage."""
    if pct < 40:
        return "\033[92m"  # green
    elif pct < 75:
        return "\033[93m"  # yellow
    else:
        return "\033[91m"  # red


def make_bar(value):
    """Return a colored bar representing a percentage value."""
    filled = int(value / 100 * BAR_LENGTH)
    empty = BAR_LENGTH - filled
    color = color_for_usage(value)
    return color + (FILLED * filled) + RESET + (EMPTY * empty)


def format_bytes(n, per_second=False):
    """Human-readable byte formatting."""
    for unit in [" B", "KB", "MB", "GB", "TB"]:
        if n < 1024:
            return f"{n:6.1f} {unit}{'/s' if per_second else ''}"
        n /= 1024
    return f"{n:.1f} PB{'/s' if per_second else ''} "


# ─────────────────────────────────────────────────────────────────────────────
# CPU process sampling
# ─────────────────────────────────────────────────────────────────────────────

def get_cpu_processes(n=ROWS):
    """
    Return the top N CPU-consuming processes.
    Uses a cached list of psutil process objects for efficiency.
    """
    global cpu_process_cache
    procs = []

    # Update cache with new processes
    for p in psutil.process_iter(['pid', 'name']):
        if p.pid not in cpu_process_cache:
            cpu_process_cache[p.pid] = p

    # First CPU sample (baseline)
    for p in cpu_process_cache.values():
        try:
            p.cpu_percent(interval=None)
        except:
            pass

    # Allow psutil to measure CPU usage
    time.sleep(0.1)

    # Remove dead processes
    dead = [pid for pid in cpu_process_cache if not psutil.pid_exists(pid)]
    for pid in dead:
        del cpu_process_cache[pid]

    # Second CPU sample (actual measurement)
    for pid, p in cpu_process_cache.items():
        try:
            cpu = p.cpu_percent(interval=None)
            name = p.name()
            procs.append({"pid": pid, "name": name, "cpu_percent": cpu})
        except:
            continue

    procs.sort(key=lambda p: p['cpu_percent'], reverse=True)
    return procs[:n]


# ─────────────────────────────────────────────────────────────────────────────
# Network process sampling (macOS only)
# ─────────────────────────────────────────────────────────────────────────────

def get_top_network_processes(n=ROWS):
    """
    Returns top N processes by current network usage.
    Uses `nettop -P -L 1` which prints a single snapshot.
    """
    try:
        output = subprocess.check_output(
            ["nettop", "-P", "-L", "1"],
            text=True
        )
    except Exception:
        return []

    lines = output.splitlines()
    procs = []

    for line in lines:
        fields = line.split(",")
        if len(fields) < 6:
            continue

        name = fields[1].strip()
        if not name:
            continue

        try:
            bytes_in = int(fields[4])
            bytes_out = int(fields[5])
        except ValueError:
            continue

        total = bytes_in + bytes_out
        procs.append((name, total))

    procs.sort(key=lambda x: x[1], reverse=True)
    return procs[:n]


# ─────────────────────────────────────────────────────────────────────────────
# Long-term network aggregation
# ─────────────────────────────────────────────────────────────────────────────

def aggregate_nettraffic():
    """
    Accumulates long-term network usage per process.
    Uses deltas between snapshots to build a lifetime total.
    """
    global total_net_history, last_seen_totals

    try:
        output = subprocess.check_output(
            ["nettop", "-P", "-L", "1"],
            text=True
        )
    except Exception:
        return []

    lines = output.splitlines()

    for line in lines:
        fields = line.split(",")
        if len(fields) < 6:
            continue

        name = fields[1].strip()
        if not name:
            continue

        try:
            bytes_in = int(fields[4])
            bytes_out = int(fields[5])
        except ValueError:
            continue

        new_total = bytes_in + bytes_out

        # First time seeing this process
        if name not in last_seen_totals:
            last_seen_totals[name] = new_total
            total_net_history[name] = new_total
            continue

        # Compute delta
        old_total = last_seen_totals[name]
        delta = new_total - old_total
        last_seen_totals[name] = new_total

        # Only accumulate positive deltas
        if delta > 0:
            total_net_history[name] += delta

    return sorted(total_net_history.items(), key=lambda x: x[1], reverse=True)


# ─────────────────────────────────────────────────────────────────────────────
# Rendering of process columns
# ─────────────────────────────────────────────────────────────────────────────

def print_process_coluns(cpu_list, net_list, net_totals_list, rows=ROWS):
    """
    Render the three-column process table:
    - CPU usage
    - Current network usage
    - Long-term network totals
    """
    lines = []

    for i in range(rows):
        # CPU column
        if i < len(cpu_list):
            pname = cpu_list[i]["name"][:15]
            pcpu = cpu_list[i]["cpu_percent"]
            left = f"{pname:15} {pcpu:5.1f}%"
        else:
            left = " " * 22

        # Current network column
        if i < len(net_list):
            nname, ntotal = net_list[i]
            middle = f"{nname[:15]:15} {format_bytes(ntotal)}"
        else:
            middle = " "

        # Long-term totals column
        if i < len(net_totals_list):
            service, total = net_totals_list[i]
            right = f"{service[:15]:15} {format_bytes(total):>12}"
        else:
            right = " " * 22

        lines.append(f"{left}  |  {middle}  |  {right}")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Main loop (raw terminal mode + buffered rendering)
# ─────────────────────────────────────────────────────────────────────────────

# Save original terminal settings so we can restore them on exit
orig_settings = termios.tcgetattr(sys.stdin)

try:
    tty.setcbreak(sys.stdin)  # Switch terminal to raw mode (character-by-character)

    keystroke = ""
    while keystroke.lower() != "x":

        output = []  # Buffer for flicker-free rendering

        # CPU + RAM sampling
        cpu = psutil.cpu_percent(interval=0.2)
        per_core = psutil.cpu_percent(interval=0.2, percpu=True)
        mem = psutil.virtual_memory().percent

        half = len(per_core) // 2
        p_cores = per_core[:half]
        e_cores = per_core[half:]

        # Header
        output.append("=================================== System Monitor ==============================")
        output.append("=====P: performance cores ============= CPU ========== E: efficiency cores ======")
        output.append(f"                             Total CPU Usage: {cpu:>6.1f}%\n")

        # Per-core CPU bars
        for i, (p, e) in enumerate(zip(p_cores, e_cores)):
            p_bar = make_bar(p)
            e_bar = make_bar(e)
            output.append(f"P{i}: {p_bar} {p:>6.1f}%       E{i}: {e_bar} {e:>6.1f}%")

        # RAM
        mem_bar = make_bar(mem)
        output.append("\n==================================== RAM ======================================")
        output.append(f"Memory Usage: {mem_bar} {mem}%")

        # Network speeds
        current_net = psutil.net_io_counters()
        bytes_sent_speed = (current_net.bytes_sent - previous_net.bytes_sent) / REFRESH_INTERVAL
        bytes_received_speed = (current_net.bytes_recv - previous_net.bytes_recv) / REFRESH_INTERVAL
        previous_net = current_net

        # Track max speeds
        max_net_up = max(max_net_up, bytes_sent_speed)
        max_net_down = max(max_net_down, bytes_received_speed)

        output.append("\n================================== Network ====================================")
        output.append(f"Network Up:    {show_net_history(up_history, bytes_sent_speed)} {format_bytes(bytes_sent_speed, True)} Max Upload Speed:   {format_bytes(max_net_up, True)}")
        output.append(f"Network Down:  {show_net_history(down_history, bytes_received_speed)} {format_bytes(bytes_received_speed, True)} Max Download Speed: {format_bytes(max_net_down, True)} \n")

        # Process lists
        output.append("==================================== Processes =====================================")
        output.append("=========== CPU =============== Current Network ============ Historical Network ====")

        cpu_list = get_cpu_processes()
        net_list = get_top_network_processes()
        net_totals_list = aggregate_nettraffic()

        output.append(print_process_coluns(cpu_list, net_list, net_totals_list))

        output.append("\nPress 'x' to exit")

        # Non-blocking keyboard input
        if select.select([sys.stdin], [], [], 0)[0]:
            keystroke = sys.stdin.read(1)

        # Render everything at once
        clear_screen()
        print("\n".join(output))

        time.sleep(REFRESH_INTERVAL)

finally:
    # Restore terminal behavior on exit
    termios.tcsetattr(sys.stdin, termios.TCSADRAIN, orig_settings)
