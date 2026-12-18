# RGA-ETL

[![pre-commit.ci status](https://results.pre-commit.ci/badge/github/dachengx/rga-etl/main.svg)](https://results.pre-commit.ci/latest/github/dachengx/rga-etl/main)

Extract, transform, and load the data from an [SRS RGA200](https://www.thinksrs.com/products/rga.htm) to a MySQL database. Residual Gas Analyzer (RGA) is a mass spectrometer to measure the residual gas pressure in vacuum systems.

There is a huge caveat about serial communication settings of the RGA-200. Although the [SRS RGA manual](https://thinksrs.com/downloads/pdfs/manuals/RGAm.pdf) says that the number of stop bit of the RS-232 is 2, it actually should be 1. So in the settings of adapters and programmable logic controller (PLC), be aware of this.

## PLC used

The PLC used in this repo is [BRX Do-more PLC BX-DM1E-10ER3-D](https://www.automationdirect.com/adc/shopping/catalog/programmable_controllers/brx_plcs_(stackable_micro_brick)/plcs_-a-_cpus/bx-dm1e-10er3-d). Using [Do-more Designer](https://www.automationdirect.com/support/software-downloads?itemcode=Do-more%20Designer), the PLC can be restarted (set to `Program` then `Run` mode) if the PLC mode switch position is at `Terminal`.

### Cryocooler commands

The `TC` program of the PLC reads the cryocooler (Lihan CT5544 controller, Modbus RTU on `@SERIO_003_C`) every 2 s and, between two readings, runs at most one command. A command is requested by setting its bit, which the PLC clears when the command is done. All request bits, of the TC, the MFC, the MKS gauges and the pumps, are cleared by the system task `$tFirstScan` when the PLC starts (power-up or `Program` to `Run`), so a request left on before a power cut or a program download is not run:

| Bit | Command |
|---|---|
| `C30` `TC2001TnOffReq` | Stop the cryocooler (coil 32 off); runs first if several bits are set |
| `C36` `TC2001ClrFltReq` | Clear the fault flags and error code (coil 48); runs before the start, and the fault comes back if its cause is still there |
| `C29` `TC2001TnOnReq` | Start the cryocooler (coil 32 on) |
| `C31` `TC2001SetTmpReq` | Write the target temperature `R22` `TC2001TmpSetKCmd` (K, rounded to whole K) to holding register 2 |
| `C32` `TC2001SetVltReq` | Write the set voltage `R23` `TC2001VltSetVCmd` (V) to holding register 3 |
| `C33` `TC2001TglModeReq` | Switch between temperature control mode and power mode: read Configuration Parameter A (holding register 30), flip only bit 0 and write it back |

Set `R22` or `R23` before its bit. Both manuals give holding register 2 one decimal (770 for 77.0 K), but the controller takes a written value as whole K (writing 750 set 750.0 K) while it reads back with one decimal, so the PLC writes `R22` unscaled; the set voltage (register 3) does take one decimal. The commands that write a holding register then save the holding registers in the controller (coil 64), so the values survive a power cycle. `C35` `ErrTC2001Cmd` is set when the last command failed and cleared when one succeeds; `C27` `ErrTC2001IO` is set when a read of the last cycle failed. Both are published in `monitor/tcsts`. The new values show up in `monitor/tc` and `monitor/tcsts` at the next reading.

### MFC setpoint

The `MFC` program reads the mass flow controller (Modbus RTU on `@IntSerModbusClient`) every 1 s: the measured flow (`R4` `MFCFMsrSLPM`) and the setpoint read back from the MFC (`R2` `MFCFSetSLPM`). To change the setpoint, set `R0` `MFCFSetSLPMCmd` (SLPM), then `C0` `MFCSetReq`; between two readings the PLC writes `R0` to the MFC and clears `C0`. The PLC never writes a setpoint on its own, so the MFC keeps its setpoint when the PLC restarts. `C37` `ErrMFCCmd` is set when the last write failed and cleared when one succeeds; `C1` `ErrMFCIO` is set when a read of the last cycle failed. Both are published in `monitor/mfc`, and the new setpoint shows up there at the next reading.

### MKS gauges

The `PT` program reads the MKS gauges PT2003 and PT2104 (both on `@SERIO_003_D`) every 2 s (`R5` `PT2003Torr`, `R6` `PT2104Torr`) and, between two readings, runs at most one command. A command is requested by setting its bit, which the PLC clears when the command is done:

| Bit | Command |
|---|---|
| `C40` `PT2003TnOffReq` | Turn PT2003 off (`FP!OFF`); the off commands run first if several bits are set |
| `C42` `PT2104TnOffReq` | Turn PT2104 off (`FP!OFF`) |
| `C39` `PT2003TnOnReq` | Turn PT2003 on (`FP!ON`) |
| `C41` `PT2104TnOnReq` | Turn PT2104 on (`FP!ON`) |
| `C52` `PTSetAddrReq` | Set the address of the gauge on the bus to `V27` `PTAddrToSet` (see [Device addresses](#device-addresses)) |

The PLC never turns a gauge on or off on its own, also not when it starts. `C38` `ErrPTCmd` is set when the last command got no reply and cleared when one gets a reply; `C2` `ErrPTIO` is set when a read of the last cycle got no reply. Both are published in `monitor/pt`. The PLC does not check the gauge's reply for `ACK`, so a refused command (`NAK`) counts as done.

### Pumps

The `BPTP` program reads the booster pumps BP2001 and BP2102 (Pfeiffer protocol on `@SERIO_003_A`) and the turbo pumps TP2001 and TP2102 (on `@SERIO_003_B`) every 2 s: speed, drive current and motor temperature, published in `monitor/bptp`. Between two readings it runs at most one command. A command is requested by setting its bit, which the PLC clears when the command is done; the off commands run first, the turbo pumps before the boosters, then the on commands, the boosters before the turbo pumps:

| Bit | Command |
|---|---|
| `C43` `BP2001TnOnReq` | Turn BP2001 on (parameter 010 `PumpgStatn` on) |
| `C44` `BP2001TnOffReq` | Turn BP2001 off (parameter 010 off) |
| `C45` `BP2102TnOnReq` | Turn BP2102 on (parameter 010 on) |
| `C46` `BP2102TnOffReq` | Turn BP2102 off (parameter 010 off) |
| `C47` `TP2001TnOnReq` | Turn TP2001 on (parameter 010 `PumpgStatn` on, then 023 `MotorPump` on) |
| `C48` `TP2001TnOffReq` | Turn TP2001 off (parameter 023 off) |
| `C49` `TP2102TnOnReq` | Turn TP2102 on (parameters 010 and 023 on) |
| `C50` `TP2102TnOffReq` | Turn TP2102 off (parameter 023 off) |
| `C53` `BPSetAddrReq` | Set the address of the booster pump on `@SERIO_003_A` to `V28` `BPAddrToSet` (see [Device addresses](#device-addresses)) |
| `C54` `TPSetAddrReq` | Set the address of the turbo pump on `@SERIO_003_B` to `V29` `TPAddrToSet` |

The PLC never turns a pump on or off on its own, also not when it starts. `C51` `ErrBPTPCmd` is set when the last command got no reply and cleared when one gets a reply; `C8` `ErrBP2001IO`, `C7` `ErrBP2102IO`, `C9` `ErrTP2001IO` and `C6` `ErrTP2102IO` are set when the last read of that pump failed. These bits are not published: `monitor/bptp` is already close to the 256-character limit of a PLC string.

### Device addresses

The PLC talks to each gauge and pump at the address in a register, set by `$tFirstScan` when the PLC starts:

| Device | Register | Address |
|---|---|---|
| PT2003 | `V21` `PT2003Addr` | 3 |
| PT2104 | `V22` `PT2104Addr` | 104 |
| BP2001 | `V23` `BP2001Addr` | 1 |
| BP2102 | `V24` `BP2102Addr` | 102 |
| TP2001 | `V25` `TP2001Addr` | 1 |
| TP2102 | `V26` `TP2102Addr` | 102 |

To give a new device its address, connect it alone to its bus, set the address to give in `V27` `PTAddrToSet`, `V28` `BPAddrToSet` or `V29` `TPAddrToSet`, then set the request bit `C52` `PTSetAddrReq`, `C53` `BPSetAddrReq` or `C54` `TPSetAddrReq`. The address is sent to the address every device answers (254 for the MKS gauges, 0 for the Pfeiffer pumps), then the device is asked for its address at the new one; the command fails, and sets `C38` `ErrPTCmd` or `C51` `ErrBPTPCmd`, when it does not answer there. To use a different address for a device, change its `MOVE` in `$tFirstScan`.

## Docker services

Unless otherwise specified, run all commands in PowerShell from the root directory of this repository.

Install docker from [Docker Website](https://www.docker.com/). The MySQL and Grafana data are kept in the Docker volumes `rga-etl_mysql-data` and `rga-etl_grafana-data`.

The containers reach the Mosquitto broker by its service name `mosquitto`, so no IP address is needed in `docker-compose.yml`. Only the PLC needs the PC's IP address: the PLC's `@MQTT_Broker` device points to `169.254.1.106:1883`, the address of the PC's Ethernet adapter connected to the PLC (`Ethernet 2`). Check it by `Get-NetIPAddress | Format-Table InterfaceAlias,IPAddress` (or `ipconfig` in `cmd`), and set it as a static IP so that it does not change after a reboot.

The services are split into two groups. `mosquitto`, `mysql`, `adminer`, `grafana`, the monitor (`monitor_recorder`, `monitor_web`) and the slow control recorder (`sc_recorder`) always start. The RGA control service `rga_control` belongs to the `rga` profile and starts only when it is enabled; the RGA dashboards in Grafana that send commands need it.

The MySQL server holds two databases: `rga` for the RGA scans and `slow_control` for the PLC status, see [Slow control database](#slow-control-database).

To start the default services without RGA control, run

```powershell
docker compose up -d
```

To start the same services with RGA control, run

```powershell
docker compose --profile rga up -d
```

To stop and remove all service containers, including `rga_control`, run

```powershell
docker compose --profile rga down
```

Test mosquito sub/pub model

```
docker run -it --rm --network rga-etl_default eclipse-mosquitto mosquitto_sub -h mosquitto -p 1883 -t '#' -v
docker run -it --rm --network rga-etl_default eclipse-mosquitto mosquitto_pub -h mosquitto -p 1883 -t rga/test -m 1
```

To connect to grafana, visit `http://localhost:3000/`. To connect to adminer, visit `http://localhost:8090/` with `"server"` set to `mysql`, e.g. [http://localhost:8090/?server=mysql&username=rga_user&db=rga](http://localhost:8090/?server=mysql&username=rga_user&db=rga) or `db=slow_control`.

To view the monitor, visit `http://localhost:8000/`, or double-click `start_monitor.bat`, which starts the services without a profile (including the slow control recording) and opens the page. The `monitor_recorder` service subscribes to the `monitor/pv`, `monitor/pt`, `monitor/mfc`, `monitor/bptp`, `monitor/te`, `monitor/tc` and `monitor/tcsts` topics published by the PLC and saves them as JSON files in `monitor`, which the `monitor_web` service serves. On the page, the TC box is outlined green while the cryocooler runs, red while it is stopped, orange on a fault and grey when its state is unknown; its output power is shown next to it, and the cold head temperature next to TE2001.

To follow the logs for `rga_control`, run

```powershell
docker compose --profile rga logs -f rga_control
```

To rebuild the `rga_control` image without using the build cache, run

```powershell
docker compose --profile rga build --no-cache rga_control
```

To setup ES-246 Ethernet to serial adapter, it can be used in two modes:

1. The protocol type should be Telnet. After the adapter connects to the PC by Ethernet cable, the RGA is equivalently connected to a new serial port. This mode needs a [Windows installed software](https://www.brainboxes.com/faq/where-can-i-find-the-windows-drivers-for-my-ethernet-to-serial). The software installs the adapter's driver each time it connects to the PC.
2. The protocol type should be Raw TCP. After the adapter connects to the PC or PLC by Ethernet cable, set the protocol type by via [http://192.168.127.254/serialport1.html](http://192.168.127.254/serialport1.html). Then send and receive data via TCP sockets.

## srsinst.rga

The repo is based on the python wrapped interface for RGA communication. The RGA controlled directly by PC is built on top of it. It is also a good reference of data handling even for PC-PLC setup. Reference: [srsinst.rga](https://github.com/thinkSRS/srsinst.rga) (commit `d02992b68e527aabeea0a8e2f5486bdc4589f438`).

## RGA Operation Controlled Directly from PC

Related codes are in `rga_etl\pc`.

In a nominal operation, the RGA should be controlled by a PLC, but directly connecting the RGA to the PC reduces the complexity of communication and helps with understanding how the RGA works. The PC communicates with the RGA either over RS-232 (serial mode) or via the ES-246 adapter in Raw TCP mode (tcpip mode), both handled by `srsinst.rga`.

```
PC
    │ RS-232 (serial mode)  or  TCP port 9001 via ES-246 adapter (tcpip mode)
    ▼
RGA (SRS RGA200)
```

### Installation

After installing the package by `pip install -e ./ --user`, make sure that `.local/bin` is in your `PATH` by running `export PATH="$HOME/.local/bin:$PATH"` on Linux, or by adding the corresponding directory to `PATH` on Windows.

### Commands

| Command | Description |
|---|---|
| `rga_test` | Self-test of RGA connection and MySQL database integrity |
| `rga_analog_scan` | Run an analog scan and save the result to the database |
| `rga_p_vs_t_scan` | Run a pressure-vs-time scan of one or multiple masses and save to the database |

Run any command with `--help` for full usage, e.g. `rga_p_vs_t_scan --help`. The `rga_p_vs_t_scan` command also accepts a `--masses` flag to override `RGA_MASSES` from the command line.

During each scan the filament is turned on automatically at the start and turned off at the end. If an unexpected error occurs mid-scan, the filament is turned off before the exception is re-raised.

### Environment variables

All settings are read from `.env` at runtime.

**RGA connection**

| Variable | Default | Description |
|---|---|---|
| `RGA_INTERFACE_TYPE` | `serial` | Connection mode: `serial` for direct RS-232, `tcpip` for ES-246 Raw TCP |
| `RGA_USB_SERIAL_DEVICE_IDENTIFIER` | `/dev/tty.usbserial-FTEIZFXM` | Serial port name (serial mode only). Use `/dev/ttyUSB0` style on Linux or `COM9` style on Windows |
| `RGA_BAUD_RATE` | `28800` | Baud rate for RS-232 (serial mode only) |
| `RGA_IP_ADDRESS` | `192.168.127.254` | IP address of the ES-246 adapter (tcpip mode only) |
| `RGA_PORT` | `9001` | TCP port of the ES-246 adapter (tcpip mode only) |

**Database**

| Variable | Default | Description |
|---|---|---|
| `RGA_MODEL` | `RGA200` | Model name of the RGA, used to identify the instrument in the database |
| `RGA_SERIAL_NUMBER` | `17405` | Serial number of the RGA, stored in the database on first run |
| `MYSQL_HOST` | `127.0.0.1` | MySQL server hostname |
| `MYSQL_PORT` | `3306` | MySQL port |
| `MYSQL_USER` | `rga_user` | MySQL username |
| `MYSQL_PASSWORD` | `rgapw` | MySQL password |
| `MYSQL_RGA_DB` | `rga` | MySQL database of the RGA scans |
| `MYSQL_SC_DB` | `slow_control` | MySQL database of the slow control status |

**Analog scan**

| Variable | Default | Description |
|---|---|---|
| `RGA_INITIAL_MASS` | `1` | First mass in amu |
| `RGA_FINAL_MASS` | `200` | Last mass in amu |
| `RGA_RESOLUTION` | `10` | Steps per amu (10–25) |
| `RGA_SCAN_SPEED` | `3` | Scan speed (0–7) |

**Pressure-vs-time scan**

| Variable | Default | Description |
|---|---|---|
| `RGA_MASSES` | — | Comma-separated list of masses in amu, e.g. `2,18,28,32,44` |
| `RGA_SCAN_TOTAL_TIME` | `60` | Total scan duration in seconds |
| `RGA_SCAN_TIME_INTERVAL` | `5` | Interval between measurements in seconds |

**Other**

| Variable | Default | Description |
|---|---|---|
| `FAKE_EXECUTION` | `0` | Set to `1` to run a dry-run without connecting to the RGA or writing real data |

## RGA Operation Controlled by PC via PLC

Related codes are in `rga_etl\pc_plc`.

In this mode the PC does not communicate with the RGA directly. Instead, the PC publishes MQTT messages to a Mosquitto broker; the PLC subscribes, forwards commands to the RGA over RS-232 via the ES-246 adapter, and publishes the response back. The `rga_control` service is the glue: it exposes an HTTP API that Grafana (via the `volkovlabs-form-panel` plugin) calls, translates each request into MQTT commands, waits for the PLC response, and writes results to MySQL.

```
Grafana (port 3000)
    │ HTTP POST (port 8080)
    ▼
rga_control (Docker container)
    │ MQTT pub/sub (port 1883)
    ▼
Mosquitto broker (Docker container)
    │ MQTT
    ▼
PLC (BRX Do-more BX-DM1E-10ER3-D)
    │ RS-232 via ES-246 Ethernet-to-serial adapter (Raw TCP, port 9001)
    ▼
RGA (SRS RGA200)
```

### rga_control HTTP API

The `rga_control` service is declared in `docker-compose.yml` and starts with the `rga` profile. It listens on port `8080` and only accepts `POST` requests with a JSON body. All requests are processed sequentially — a `409` is returned if a scan is already running or a command is in flight.

| Endpoint | Description | Required JSON fields |
|---|---|---|
| `POST /rga_p_vs_t_scan` | Pressure-vs-time scan (runs asynchronously in background) | `MR` (list of masses), `TOTALTIME` (seconds), `TIMEINTERVAL` (seconds) |
| `POST /rga_single_mass_scan` | Single-mass ion current measurement | `MR` (integer mass) |
| `POST /rga_analog_scan` | Full analog scan over a mass range | `INITIAL_MASS`, `FINAL_MASS`, `SCAN_RATE` (0–7), `STEPS_PER_AMU` (10–25) |
| `POST /rga_arbitrary_command` | Send any raw RGA command | `COMMAND` (string), `LENGTH` (int), `WITH_RESULT` (0 or 1), `TIMEOUT` (float) |
| `POST /reset` | Reset the RGA communication in the PLC | _(empty body `{}`)_ |

### MQTT topic structure

All RGA topics are prefixed with `rga`. The `rga_control` service publishes the command parameters as individual topics (e.g. `rga/command`) and then triggers execution by publishing `1` to the action topic. The PLC publishes the RGA response to `rga/response`. The PLC status for the monitor is published separately under the `monitor` prefix.

| Direction | Topic | Purpose |
|---|---|---|
| PC → PLC | `rga/generic` | Trigger RGA command execution |
| PC → PLC | `rga/reset` | Trigger reset of the RGA communication |
| PC → PLC | `rga/command` | RGA command string (e.g. `MR28\r`) |
| PC → PLC | `rga/length` | Expected response length in bytes |
| PC → PLC | `rga/nocommand` | `1` = skip sending the command (read-only continuation) |
| PC → PLC | `rga/noresponse` | `1` = the command has no response |
| PLC → PC | `rga/response` | Raw response payload from the RGA |
| PLC → PC | `monitor/pv` | Valve states (JSON) |
| PLC → PC | `monitor/pt` | Pressure readings and the PLC error bits of the MKS gauges (JSON) |
| PLC → PC | `monitor/mfc` | Mass flow controller setpoint (read back from the MFC), measurement and the PLC error bits (JSON) |
| PLC → PC | `monitor/bptp` | Booster and turbo pump readings (JSON) |
| PLC → PC | `monitor/te` | Temperature sensor readings, °C (JSON) |
| PLC → PC | `monitor/tc` | Cryocooler readings, cold head temperature in K (JSON) |
| PLC → PC | `monitor/tcsts` | Cryocooler status flags, operating mode, error code, controller status, motor status, Configuration Parameter A (holding register 30) and the PLC error bits (JSON) |

### Environment variables for `rga_control`

These are set in `docker-compose.yml` under the `rga_control` service:

| Variable | Default | Description |
|---|---|---|
| `MQTT_BROKER` | `mosquitto` | Hostname of the Mosquitto broker (the Docker service name) |
| `MQTT_PORT` | `1883` | MQTT broker port |
| `MYSQL_HOST` | `mysql` | MySQL container hostname |
| `MYSQL_PORT` | `3306` | MySQL port |
| `MYSQL_USER` | `rga_user` | MySQL user |
| `MYSQL_PASSWORD` | `rgapw` | MySQL password |
| `MYSQL_RGA_DB` | `rga` | MySQL database of the RGA scans |

## Slow control database

The `sc_recorder` service subscribes to the same `monitor/*` topics as `monitor_recorder` and saves them to the `slow_control` database (models in `rga_etl/databases/slow_control.py`, next to `rga_etl/databases/rga.py` of the `rga` database). Each topic has its own table with one column per PLC tag, named as in the JSON payload. Times are in UTC, taken when the message is received.

| Topic | Table | Saved |
|---|---|---|
| `monitor/pv` | `valve_states` | Only when any valve changes, and once each time `sc_recorder` starts |
| `monitor/pt` | `pt_readings` | Every message |
| `monitor/mfc` | `mfc_readings` | Every message |
| `monitor/bptp` | `pump_readings` | Every message |
| `monitor/te` | `te_readings` | Every message |
| `monitor/tc` | `tc_readings` | Every message |
| `monitor/tcsts` | `tc_status` | Only when it changes, and once each time `sc_recorder` starts |

`sc_recorder` creates missing tables and adds missing columns when it starts; it never removes or changes a column.

When the PLC fails to read a device it publishes an unphysical value instead: -1 for the MKS pressures (`PT2003Torr`, `PT2104Torr`), the MFC setpoint and measured flow (`MFCFSetSLPM`, `MFCFMsrSLPM`) and the pump speeds and drive currents, and -300 for the pump motor temperatures. For the cryocooler (`TC2001…`, `TE2001K`) it publishes -300 for the temperatures, -1 for the other real values and the error code, and 65535 for the 16-bit values: status flags, operating mode, controller and motor status, Configuration Parameter A and output power. These values are saved as they are, like any other value, so exclude them when analysing the data. `sc_recorder` logs one line when a tag starts failing and one when it is read again (`docker logs -t sc_recorder` adds the times); the list is `IO_ERROR_VALUES` in `rga_etl/pc_plc/sc_recorder.py`.

Rows of `pt_readings`, `mfc_readings`, `pump_readings`, `te_readings` and `tc_readings` older than about 10 years are downsampled to one row per 10 s; the progress is kept in the `downsample_progress` table. `valve_states` and `tc_status` are never downsampled. A tag added in the PLC is not saved until a column of the same name is added to the model; `sc_recorder` logs a warning for such tags (`docker logs -f sc_recorder`). When it starts, `sc_recorder` adds the columns missing from the existing tables, and the rows saved before hold NULL in them, which Grafana leaves blank. Columns are never removed or changed.

Until 2026-12-15 the PLC published its RTD channel (`RX9`) as `TE2001C`. That PT100 was on the cold head of the cryocooler, so its readings were moved to `TE2001K` of `tc_readings`, converted to K (the IO error value -999 °C became -300); in those rows the other columns are NULL. The channel is now `TE2002C` in `te_readings`.

`mysql/init/01-slow-control.sql` creates the `slow_control` database only when the MySQL volume is initialized. For a volume created before, run it once:

```
Get-Content mysql\init\01-slow-control.sql | docker exec -i mysql mysql -uroot -prga_user
```

Grafana has a second data source `Slow Control MySQL` (uid `slow_control`) for this database, and the dashboard `Slow Control` in the folder of the same name ([http://localhost:3000/d/slow-control](http://localhost:3000/d/slow-control)). It shows nine plots in three rows: PT2001, PT2104 and PT2105 pressures; the MFC flow, TP2001/TP2102 motor temperatures and TE2001 cold head temperature (K); and the cryocooler (TC2001) rejector, motor, controller and ambient temperatures, its output and set voltages, and its output power with the output current on a second axis on the right. Tiles at the top show the latest values (blank if nothing was saved in the last minute). Below the plots, the `TC state` timeline shows from `tc_status`, under the names of the Lihan Modbus manual, the running flag, operating mode, controller status and the error code decoded into error names, and in one `PLC communication` row whether the PLC failed to read the controller or the last command to it failed. The cryocooler plots and tiles leave out the IO error values. The MFC setpoint, the cryocooler target temperature (on the TE2001 plot), set voltage and ambient temperature are dashed, and every stored reading is plotted without averaging. The switches at the top set each plot's y-axis to linear or log (PT2104 and PT2105 start on log, the others on linear); a log axis leaves out zero and negative values. Each plot runs its query twice, and only the copy whose condition matches the switch returns rows; the `*_log` copy is drawn on a log axis. Dashboards in `grafana/provisioning/dashboards/slow_control` are loaded into that folder, and those in `grafana/provisioning/dashboards/rga` into the `RGA` folder. Each provider must read its own subfolder: Grafana also reads subfolders, so a dashboard seen by two providers is loaded twice and stops updating. Grafana reads the dashboard files only when it starts, so run `docker restart grafana` after editing them.

### Environment variables for `sc_recorder`

| Variable | Default | Description |
|---|---|---|
| `MQTT_BROKER` | `mosquitto` | Hostname of the Mosquitto broker |
| `MQTT_PORT` | `1883` | MQTT broker port |
| `MYSQL_HOST` | `mysql` | MySQL container hostname (set in `docker-compose.yml`) |
| `MYSQL_SC_DB` | `slow_control` | MySQL database of the slow control status |
| `SC_FLUSH_INTERVAL` | `5` | Seconds between inserts into the database |
| `SC_MAX_PENDING` | `10800` | Rows kept while the database is unreachable; the oldest are dropped beyond it |
| `SC_DOWNSAMPLE_AFTER_DAYS` | `3650` | Age in days after which the analog readings are downsampled |
| `SC_DOWNSAMPLE_INTERVAL` | `10` | Seconds per row kept by the downsampling |

## Database backup and restore

The `rga` and `slow_control` databases are kept in the Docker volume `rga-etl_mysql-data`, outside the images and containers. They survive `docker compose down`, rebuilding or deleting images, and restarting Docker or Windows. They are deleted by `docker compose down -v`, `docker volume rm rga-etl_mysql-data`, or Docker Desktop's "Clean / Purge data" and "Reset to factory defaults". The volume lives inside Docker Desktop's virtual machine, so it is not a folder that can be opened in Explorer; to keep a copy outside Docker, export the databases with `mysqldump` while `mysql` is running.

To back up both databases to `C:\backup\rga-etl.sql` (create the folder first):

```
docker exec mysql sh -c "mysqldump -uroot -prga_user --single-transaction --databases rga slow_control > /tmp/rga-etl.sql"
docker cp mysql:/tmp/rga-etl.sql C:\backup\rga-etl.sql
docker exec mysql rm /tmp/rga-etl.sql
```

The dump is written inside the container and then copied out, because redirecting it with `>` in Windows PowerShell can save it as UTF-16, which MySQL cannot read back. `--single-transaction` gives a consistent copy without stopping `sc_recorder`.

To restore, which replaces the tables of both databases with the ones in the file:

```
docker cp C:\backup\rga-etl.sql mysql:/tmp/rga-etl.sql
docker exec mysql sh -c "mysql -uroot -prga_user < /tmp/rga-etl.sql"
docker exec mysql rm /tmp/rga-etl.sql
```

The dump holds the databases and their data but not the MySQL users. On a new volume, `rga_user` and its access to both databases are created at first start (see [Slow control database](#slow-control-database)), so start `mysql` once before restoring.
