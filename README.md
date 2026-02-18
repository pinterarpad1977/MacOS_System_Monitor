# UNIX Terminal System Monitor  
A lightweight, flicker‑free, terminal‑based system monitor for macOS and Linux.

This tool provides a clean, real‑time overview of:

- **Per‑core CPU usage** (with colored bars)
- **RAM usage**
- **Network upload/download speed**
- **Network speed history** (sparkline graph)
- **Top CPU‑consuming processes**
- **Top network‑consuming processes** (via `nettop` on macOS)
- **Long‑term aggregated network usage per process**

All updates are rendered using a **buffered, full‑screen refresh**, resulting in a smooth, stable display without flicker.

---

## Features

### CPU
- Per‑core usage bars  
- Performance vs efficiency cores (Apple Silicon)  
- Total CPU usage  

### Memory
- RAM usage bar with color coding  

### Network
- Upload/download speed  
- Max observed speeds  
- Sparkline history graphs  
- Top network processes  
- Long‑term aggregated network usage  

### Processes
- Top CPU processes  
- Top network processes  
- Historical network usage per process  

---

## Requirements

### macOS
- Python 3.8+
- `psutil`
- `nettop` (built into macOS)

### Linux
- Python 3.8+
- `psutil`
- Network process list will be empty (Linux does not have `nettop`)

Install dependencies:

```bash
pip install psutil
```

---

## Usage

Run the monitor:

```bash
python monitor.py
```

Exit with:

```
x
```

---

## Notes

- On macOS, network process data comes from `nettop -P -L 1`.
- On Linux, the network process columns will be empty (future support planned).
- Terminal is placed into **raw mode** for non‑blocking input and restored on exit.

---

## Roadmap

- Curses-based UI  
- Scrollable process lists  
- Color themes  
- Linux network process support  
- Configurable refresh rate  

---

## License

This project is licensed under the MIT License.  
See `LICENSE.md` for details.
