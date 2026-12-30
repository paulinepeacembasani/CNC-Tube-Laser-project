"""The seven faults and the readings each one moves (SRS Table 10).

Only the structure is here. Every number comes from the calibration file.

shape:
  drift        random walk with a steady trend (Wiener process)
  exponential  slow at first, then faster
  events       warnings become more frequent as the fault develops
primary:   the reading or count that raises the alarm at its trip value
secondary: other readings that move while the fault develops
defect:    what the fault does to cut quality, if anything
"""

FAULTS = {
    "F1": dict(name="Chiller overheating / low flow", shape="drift",
               primary="water_temp_c", secondary=["water_flow_lpm"],
               inspect="Condenser, water filter and pump"),
    "F2": dict(name="Cutting-head optics contamination", shape="exponential",
               primary="window_temp_c", secondary=[], defect="POOR_CUT",
               inspect="Protective window and lens"),
    "F3": dict(name="Head collision / height sensing", shape="events",
               primary="tip_touch_count", secondary=[],
               inspect="Nozzle, height sensor and tube straightness"),
    "F4": dict(name="Assist-gas supply", shape="drift",
               primary="gas_pressure_bar", secondary=[], defect="DROSS",
               inspect="Gas supply, regulator and lines"),
    "F5": dict(name="Chuck / clamping", shape="exponential",
               primary="clamp_pressure_bar", secondary=["clamp_time_s"],
               inspect="Air lines, claws and compressor"),
    "F6": dict(name="Motion-axis servo", shape="drift",
               primary="following_error_mm", secondary=["motor_load_pct"],
               inspect="Lubrication, guides, motor and drive"),
    "F7": dict(name="Laser source (fiber back-reflection)", shape="events",
               primary="back_reflection_count", secondary=[],
               inspect="Laser source, material reflectivity"),
}

# Continuous readings: unit and the decimals an operator would read.
SIGNALS = {
    "water_temp_c": ("degC", 1),
    "water_flow_lpm": ("L/min", 1),
    "window_temp_c": ("degC", 1),
    "gas_pressure_bar": ("bar", 1),
    "clamp_time_s": ("s", 1),
    "clamp_pressure_bar": ("bar", 1),
    "following_error_mm": ("mm", 3),
    "motor_load_pct": ("%", 0),
}
# These exist only while the machine is working on a tube.
ONLY_WHEN_RUNNING = {"clamp_time_s", "following_error_mm", "motor_load_pct"}

# Counts per shift, and the event that adds one.
COUNTERS = {"tip_touch_count": "TIP_TOUCH", "back_reflection_count": "BACK_REFLECTION"}
