"""MQTT topics on which the PLC publishes the slow control status as JSON."""

MONITOR_PV = "monitor/pv"  # valve states
MONITOR_PT = "monitor/pt"  # pressure readings
MONITOR_MFC = "monitor/mfc"  # mass flow controller setpoint and measurement
MONITOR_BPTP = "monitor/bptp"  # booster and turbo pump readings
MONITOR_TE = "monitor/te"  # temperature sensor readings
MONITOR_TC = "monitor/tc"  # cryocooler readings
MONITOR_TCSTS = "monitor/tcsts"  # cryocooler state
