"""MQTT topics on which the PLC publishes the slow control status as JSON."""

MONITOR_PV = "monitor/pv"  # valve states
MONITOR_SENSOR = "monitor/sensor"  # pressure and flow readings
MONITOR_BPTP = "monitor/bptp"  # booster and turbo pump readings
