# Pump Curve Digitizer (Multiplot)

A desktop tool for digitizing stacked pump performance charts, typically **head vs flow** on the bottom plot and **power vs flow** on the top plot, sharing a common flow (x) axis.

*Important acknowledgement: this project is based on https://github.com/sjgallagher2/PythonPlotDigitizer (original repo does not specify a license)*


<img width="90%" alt="Screenshot from 2026-05-28 14-11-22" src="https://github.com/user-attachments/assets/79d720ab-7473-4c47-9874-0ca1f3dd1dc2" />


## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Linux, if the app fails to start with a Qt `xcb` plugin error, install:

```bash
sudo apt install libxcb-xinerama0
```

## Run

From the project root:

```bash
python multiplotdigitizer.py
```

Supported formats: PNG, JPG, and PDF. For PDFs you choose which page to digitize when opening the file.


## Quick workflow

1. **Browse Image** — load a pump curve chart. Optionally set **Rotation (°)** and click **Apply** if the chart needs straightening (this resets calibration and datapoints).
2. **Calibrate axes** (6 steps) — the status bar guides you through:
   - Shared x-axis start and end (flow)
   - Bottom plot y-axis start and end
   - Top plot y-axis start and end  
   Click each point on the chart, then enter its known value. Right-click undoes the previous anchor.
3. **Digitize points** — click a point on a **bottom** plot curve (green marker), then click the matching point on the **top** plot at the same flow (red marker). A purple dashed vertical line links the two selections.
4. **Export** — use **Export to CSV** or **Add to Clipboard**.


## Configuration

| Setting | Description |
|---------|-------------|
| **Plot layout** | Which quantity is on top vs bottom (power/head or head/power). |
| **Speed (RPM)** | Applied to every exported row. Export prompts for confirmation if empty. |
| **Flow units** | Input flow axis units: `m³/h` (default), `l/s`, or custom. Output is always `m³/h`. `l/s` values are multiplied by 3.6. |
| **Power** | Mechanical (P2) or Electrical (P1) — determines which power column is filled on export. |
| **Log scale** | Optional log scaling for x, bottom y, and top y axes. |

Use **Recalibrate axes** to redo axis calibration without reloading the image. **Clear datapoints** removes all digitized points. **Rotation** lets you straighten a skewed scan; applying a new angle clears all datapoints and axis calibration.


## Export columns

| Column | Description |
|--------|-------------|
| `flow_m^3/h` | Flow, always in m³/h |
| `head_m` | Head value from whichever plot is configured as head |
| `electrical_power_kW` | Filled when Electrical (P1) is selected |
| `power_kW` | Filled when Mechanical (P2) is selected |
| `speed_RPM` | Speed from the RPM input field |

All numeric values are rounded to one decimal place. 

## Tips

- Hold **Ctrl** while moving the mouse to enable the magnifier inset.
- **Right-click** cancels an in-progress top-plot selection, or removes the last completed datapoint when picking on the bottom plot.
