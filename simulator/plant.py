"""The rest of the plant, described in ONE table (one row per catalogue scenario).

Each row says: which sensor shows the problem, what normal looks like for it, which fault
to inject, which detector rule(s) should catch it, and the correct answer. From this table
we build (a) the sensors of the simulated factory, (b) the detector rules, (c) the scenario
functions, and (d) the example runbooks (see scripts/build_runbooks.py).

ALL NUMBERS ARE EXAMPLES ("to tune"). Real limits come from plant engineers (M6 review sheet).
Status signals are numbers too: 1 = running / healthy / closed, 0 = stopped / tripped / open
(alarm-style signals are the other way round: 0 = quiet, 1 = alarm). Their noise is 0.

fault:  ("set", value) | ("off", delta) | ("drift", delta, ramp_s) | ("drop",)
rules:  ("high"|"low", limit, persist_s) | ("rise"|"fall", limit, persist_s, window_s) | ("nodata", None, 0, window_s) | ("diff", limit, persist_s, other_sensor)
        severity comes from the catalogue row.
"""
from dataclasses import dataclass, field

from detector.rules import CRITICAL_PERSIST_S, Rule
from simulator.models import Fault, SensorSpec

PLANT_SYSTEMS = {"AIR": "utilities", "HVC": "utilities", "STM": "utilities",
                 "GAS": "safety", "FIR": "safety", "EFF": "effluent"}


@dataclass(frozen=True)
class Spec:
    id: str
    sensor: str
    loc: str
    metric: str
    unit: str
    base: float
    noise: float
    fault: tuple
    rules: tuple
    root: str
    word: str          # a word the root cause (the runbook's 'Likely causes') must contain
    causes: str
    steps: str         # runbook steps separated by '|'
    system: str = ""   # default: from the catalogue prefix
    lo: float | None = None
    hi: float | None = None
    at: int = 0        # fault starts this many seconds after the scenario's fault time
    extra: tuple = field(default=())   # more (Fault-like) tuples: (sensor, fault, at)
    share: bool = False  # sensor already defined by another row


def S(id, sensor, loc, metric, unit, base, noise, fault, rules, root, word, causes, steps, **kw):
    if rules and isinstance(rules[0], str):
        rules = (rules,)
    return Spec(id, sensor, loc, metric, unit, base, noise, fault, tuple(rules), root, word, causes, steps, **kw)


SPECS: list[Spec] = [
    # ------------------------------------------------------------------ water
    S("WTR-02", "WTR-L3-DP", "Line 3 - strainer differential", "strainer differential pressure", "bar", 0.3, 0.02,
      ("drift", 0.9, 600), ("high", 0.8, 120), "Partially blocked strainer or fouled filter on line 3", "strainer",
      "partially blocked strainer, fouled filter, partly closed valve",
      "Compare flow with the expected flow for the pump setting|Inspect and clean the strainer|Check isolation valve positions", lo=0),
    S("WTR-04", "WTR-RING-P", "Water ring main - pressure", "ring main pressure", "bar", 5.0, 0.05,
      ("off", 1.4), ("high", 6.0, 120), "Pressure regulating valve (PRV) stuck closed or pump control fault", "prv",
      "PRV stuck closed, pump speed control fault, closed demand valves",
      "Check the PRV position and its pilot line|Check pump controller setpoint and speed|Open the relief valve only with engineer approval", lo=0),
    S("WTR-06", "WTR-PUMP3-CUR", "Pump 3 - motor", "motor current", "A", 42.0, 1.0,
      ("set", 2.0), ("low", 4.2, 60), "Pump 3 motor tripped on overload or lost power", "trip",
      "motor overload trip, lost supply, tripped starter, seized pump",
      "Check the motor starter and its trip indication|Check the supply breaker|Do not restart until the cause is found (engineer approval)", lo=0),
    S("WTR-07", "WTR-PUMP2-CUR", "Pump 2 - motor", "motor load current", "A", 30.0, 0.8,
      ("set", 14.0), ("low", 18.0, 60), "Suction tank empty or suction line blocked, so pump 2 runs dry", "suction",
      "empty suction tank, blocked suction strainer, air in suction line, closed suction valve",
      "Stop the pump to prevent seal damage (engineer approval)|Check the suction tank level and suction valve|Prime the pump before restart", lo=0),
    S("WTR-08", "WTR-TANK1-LVL", "Raw water tank 1", "tank level", "%", 70.0, 0.5,
      ("drift", -60.0, 900), ("low", 20.0, 60), "Make-up valve closed or supply failure to tank 1", "make-up",
      "closed make-up valve, supply pump failure, level controller fault, unexpected high demand",
      "Check the make-up valve and its actuator|Check the supply pump and line pressure|Reduce non-essential demand until the level recovers", lo=0, hi=100),
    S("WTR-09", "WTR-TANK2-LVL", "Process water tank 2", "tank level", "%", 70.0, 0.5,
      ("drift", 40.0, 900), ("high", 95.0, 60), "Inlet valve stuck open or float control failure on tank 2", "float",
      "stuck inlet valve, failed float switch, level transmitter fault, closed overflow line",
      "Close the inlet valve manually|Check the float switch and level transmitter|Check the overflow line is clear", lo=0, hi=100),
    S("WTR-10", "WTR-QUAL-COND", "Process water quality station", "conductivity", "uS/cm", 350.0, 8.0,
      ("off", 450.0), ("high", 700.0, 120), "RO membrane failure or contaminated supply", "membrane",
      "failed RO membrane, exhausted softener resin, contaminated supply water, cross-connection",
      "Take a grab sample and confirm conductivity|Check softener and RO membrane status|Switch to the backup water source if available", lo=0),
    S("WTR-11", "WTR-COOL-SUP-T", "Cooling tower - supply water", "supply water temperature", "C", 28.0, 0.3,
      ("drift", 6.0, 300), ("high", 31.0, 120), "Cooling tower fan failure or fouled fill", "fan",
      "tower fan failure, fouled fill, low basin level, bypass valve open",
      "Check the tower fan motor and its overload|Inspect the fill and basin|Check basin level and bypass valve position"),
    S("WTR-12", "WTR-L3-FLOWB", "Line 3 - outlet flow meter B", "flow reading", "L/min", 40.0, 1.2,
      ("set", -5.0), ("low", -0.5, 60), "Flow meter fault: signal outside the physical range", "meter",
      "meter electronics fault, broken signal cable, wrong scaling, empty pipe",
      "Compare with the second flow meter and pump status|Check the meter wiring and power|Replace or recalibrate the meter"),
    # ------------------------------------------------------------ electricity
    S("PWR-04", "PWR-MAINS-V", "Mains incomer - voltage", "line voltage", "V", 415.0, 1.5,
      ("off", -80.0), (("low", 373.0, 30), ("high", 457.0, 30)), "Grid voltage dip or tap changer fault", "tap",
      "grid disturbance, tap changer fault, loose incomer connection, large motor start",
      "Check the incomer voltage on all three phases|Check the transformer tap position|Ask the utility about grid disturbances"),
    S("PWR-05", "PWR-FEEDER2-IMB", "Feeder 2 (body shop) - imbalance", "phase imbalance", "%", 1.2, 0.15,
      ("set", 9.0), ("high", 5.0, 60), "Loose connection or blown fuse on one phase", "phase",
      "blown fuse on one phase, loose lug, unbalanced single-phase loads, open phase",
      "Measure each phase voltage and current|Check fuses and lugs with the feeder isolated|Rebalance single-phase loads", lo=0),
    S("PWR-06", "PWR-PLANT-PF", "Plant incomer - power factor", "power factor", "", 0.96, 0.004,
      ("set", 0.82), ("low", 0.90, 300), "Capacitor bank stages failed or not switching in", "capacitor",
      "failed capacitor stages, faulty PF controller, blown capacitor fuses",
      "Check the PF controller and its stage outputs|Inspect capacitor fuses and contactors|Plan a capacitor replacement", hi=1.0),
    S("PWR-07", "PWR-MAINS-THDV", "Mains incomer - harmonics", "voltage THD", "%", 2.5, 0.15,
      ("set", 11.0), ("high", 8.0, 120), "Variable speed drives with a failed harmonic filter", "filter",
      "failed harmonic filter, many drives running, resonance with capacitor bank",
      "Measure harmonics per feeder to find the source|Check the active or passive harmonic filter|Check capacitor bank for resonance", lo=0),
    S("PWR-08", "PWR-FEEDER2-LEAK", "Feeder 2 (body shop) - earth leakage", "leakage current", "mA", 3.0, 0.4,
      ("set", 60.0), ("high", 30.0, 20), "Insulation breakdown or damaged cable causing earth leakage", "insulation",
      "insulation breakdown, damaged cable, moisture ingress, faulty equipment earth",
      "Isolate the feeder (engineer approval) and test insulation resistance|Locate the faulty circuit by switching off branches|Repair before re-energising", lo=0),
    S("PWR-09", "PWR-FEEDER2-BRK", "Feeder 2 (body shop) - breaker", "breaker status", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 10), "Breaker opened by its protection relay without an operator command", "protection",
      "protection relay trip (overcurrent or earth fault), spurious trip, remote trip signal",
      "Read the protection relay trip flags|Inspect the downstream load for faults before closing|Close only with engineer approval", lo=0, hi=1),
    S("PWR-10", "PWR-DG1-READY", "Diesel generator 1 - start", "generator start status", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 30), "Flat starter battery or no fuel prevents generator start", "battery",
      "flat starter battery, empty fuel tank, failed starter motor, emergency stop pressed",
      "Check the generator control panel alarms|Check starter battery voltage and fuel level|Start manually if safe and notify the on-call engineer", lo=0, hi=1),
    S("PWR-11", "PWR-UPS1-BATT", "UPS 1 - battery", "battery charge", "%", 100.0, 0.1,
      ("drift", -75.0, 600), ("low", 30.0, 60), "UPS input mains lost, battery discharging", "mains input",
      "mains input lost to the UPS, failed rectifier, upstream breaker open",
      "Check the UPS input supply and upstream breaker|Shed non-critical UPS load|Prepare an orderly shutdown if power is not restored", lo=0, hi=100),
    S("PWR-12", "PWR-TX1-WINDING-T", "Transformer 1 - winding", "winding temperature", "C", 75.0, 0.6,
      ("drift", 40.0, 900), (("high", 105.0, 120), ("rise", 4.0, 30, 120)), "Cooling fan failure or sustained overload on transformer 1", "cooling",
      "cooling fan failure, blocked radiators, sustained overload, low oil",
      "Check the cooling fans and radiators|Reduce the load (engineer approval)|Prepare to trip the transformer if the temperature keeps rising"),
    S("PWR-13", "PWR-PLANT-KW", "Plant incomer - total demand", "total demand", "kW", 400.0, 6.0,
      ("off", 120.0), ("high", 480.0, 300), "Equipment left running after the shift", "shift",
      "equipment left on after shift end, compressor or HVAC running unnecessarily, schedule error",
      "Walk the plant for equipment left on|Compare with the shift calendar|Fix schedules or shut equipment down", lo=0),
    # ------------------------------------------------------------ temperature
    S("TMP-03", "TMP-CHL-SUP", "Chiller plant - chilled water supply", "chilled supply temperature", "C", 7.0, 0.15,
      ("drift", 8.0, 300), ("high", 10.0, 120), "Chiller compressor trip", "chiller",
      "chiller compressor trip, low refrigerant, condenser fouling, chilled water pump failure",
      "Check chiller alarms and compressor status|Check the chilled water pump|Start the standby chiller if available"),
    S("TMP-04", "TMP-SRVROOM", "Server room", "room temperature", "C", 24.0, 0.2,
      ("drift", 9.0, 600), ("high", 30.0, 120), "Air-conditioning (AC) unit failure", "air-conditioning",
      "air-conditioning (AC) unit failure, blocked airflow, door left open, high equipment load",
      "Check the AC units and their alarms|Open doors or use portable cooling|Shed non-critical equipment"),
    S("TMP-05", "TMP-PANEL7", "Electrical panel 7", "panel temperature", "C", 40.0, 0.5,
      ("drift", 38.0, 900), ("high", 70.0, 120), "Loose connection or overloaded breaker inside the panel", "connection",
      "loose connection, overloaded breaker, failed cooling fan, dust build-up",
      "Do a thermal scan of the panel (do not open it live)|Reduce the panel load if possible|Plan a shutdown to tighten and inspect connections"),
    S("TMP-06", "TMP-FURN1", "Furnace 1 - zone", "furnace temperature", "C", 850.0, 1.5,
      ("off", 12.0), (("high", 857.0, 120), ("low", 843.0, 120)), "Controller out of tune or heating element fault", "controller",
      "controller out of tune, heating element fault, thermocouple drift, door seal leak",
      "Compare with the recipe setpoint and a reference thermocouple|Check the heating elements|Hold the batch if the deviation continues (engineer approval)"),
    S("TMP-07", "TMP-HYD1-OIL", "Hydraulic unit 1 - oil", "oil temperature", "C", 50.0, 0.4,
      ("drift", 25.0, 900), ("high", 65.0, 120), "Oil cooler blocked or low oil level", "cooler",
      "blocked oil cooler, low oil level, cooling water failure, overworked pump",
      "Check the oil level|Check cooling water flow through the oil cooler|Reduce the duty cycle until the temperature falls"),
    S("TMP-08", "TMP-STORE1", "Chemical store 1", "store temperature", "C", 15.0, 0.2,
      ("drift", 14.0, 600), (("high", 25.0, 300), ("low", 5.0, 300)), "Refrigeration or ventilation failure in the chemical store", "refrigeration",
      "refrigeration unit failure, ventilation fan failure, door left open",
      "Check the refrigeration or ventilation unit|Check the door and seals|Move temperature-sensitive stock if it stays out of range"),
    S("TMP-09", "TMP-HALL-AMB", "Assembly hall - ambient", "ambient temperature", "C", 28.0, 0.3,
      ("drift", 12.0, 600), (("high", 38.0, 300), ("low", 10.0, 300)), "Heat wave with ventilation not coping", "ventilation",
      "extreme weather, ventilation fans off, cooling plant capacity exceeded",
      "Check ventilation fans and cooling plant|Provide worker heat-stress breaks|Adjust shifts if it persists"),
    S("TMP-10", "TMP-OVEN-Z1B", "Paint oven - zone 1 backup probe", "backup probe temperature", "C", 175.0, 0.8,
      ("drift", 12.0, 300), ("diff", 8.0, 120, "TMP-OVEN-Z1"), "Thermocouple drift or fault on the backup probe", "drift",
      "thermocouple drift, damaged probe, wiring fault, poor probe contact",
      "Compare both probes with a calibrated reference|Replace or recalibrate the drifting probe|Verify the controller uses the healthy probe"),
    # -------------------------------------------------------------- machinery
    S("MCH-02", "MCH-MOTOR1-TEMP", "Motor 1 - winding", "winding temperature", "C", 85.0, 0.8,
      ("drift", 45.0, 900), ("high", 120.0, 120), "Overload or blocked cooling on motor 1", "cooling",
      "overload, blocked motor cooling, failed cooling fan, high ambient temperature",
      "Check the motor current against its rating|Clear the motor cooling air path|Reduce the load or stop the motor if the temperature keeps rising"),
    S("MCH-03", "MCH-LINE1-STATE", "Line 1 - machine state", "machine state", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 30), "Machine faulted and stopped without an operator command", "fault",
      "machine fault, sensor interlock, safety trip, power dip",
      "Read the fault code on the machine controller|Check interlocks and sensors named in the fault code|Restart only after the cause is cleared", lo=0, hi=1),
    S("MCH-04", "MCH-CONV1-SPEED", "Conveyor 1 - belt", "belt speed", "m/s", 1.2, 0.02,
      ("set", 0.0), ("low", 0.1, 30), "Jam or seized roller on conveyor 1", "jam",
      "jammed part, seized roller, belt slipping, motor overload",
      "Stop the conveyor and lock it out|Clear the jam and check the rollers|Check the motor current trend before restarting", lo=0),
    S("MCH-05", "MCH-ROBOT1-TORQUE", "Robot 1 - axis", "axis torque", "%", 40.0, 1.5,
      ("off", 45.0), ("high", 80.0, 20), "Collision or axis overload on robot 1", "collision",
      "collision with a fixture, axis overload, gearbox wear, wrong payload setting",
      "Read the robot controller alarm code|Inspect the tool and fixtures for collision damage|Run the robot slowly in manual to check the axis"),
    S("MCH-06", "MCH-HYD1-PRESS", "Hydraulic press 1", "hydraulic pressure", "bar", 160.0, 1.0,
      ("drift", -40.0, 300), ("low", 136.0, 60), "Hydraulic pump wear or internal leakage", "pump",
      "worn hydraulic pump, internal leakage, relief valve stuck open, low oil level",
      "Check the oil level and filters|Check the relief valve setting|Measure pump flow and replace the pump if worn"),
    S("MCH-07", "MCH-HYD1-LEVEL", "Hydraulic press 1 - reservoir", "oil level", "%", 80.0, 0.3,
      ("drift", -10.0, 900), ("low", 75.0, 120), "Hose or seal leak on the hydraulic circuit", "seal",
      "leaking hose, failed seal, loose fitting, overfilled return",
      "Inspect hoses, seals and fittings for oil|Contain the leak and top up the oil|Replace the leaking part", lo=0, hi=100),
    S("MCH-09", "MCH-TOOL1-TORQUE", "Tool station 1", "tool torque", "Nm", 50.0, 0.8,
      ("drift", 8.0, 600), ("high", 54.5, 120), "Worn tool needing replacement", "tool",
      "worn tool, wrong tool offset, material hardness change",
      "Inspect the tool for wear|Change the tool and reset its counter|Check recent parts for quality drift"),
    S("MCH-10", "MCH-LINE1-CYCLE", "Line 1 - cycle", "cycle time", "s", 30.0, 0.4,
      ("drift", 5.0, 600), ("high", 33.0, 300), "Worn components or friction slowing the line", "worn",
      "worn components, extra friction, slower feed, minor stoppages",
      "Compare cycle time per station|Check lubrication and wear points|Plan maintenance for the slow station"),
    S("MCH-11", "MCH-LUBE1-PRESS", "Lubrication unit 1", "lube pressure", "bar", 3.0, 0.05,
      ("set", 1.2), ("low", 2.0, 60), "Lubrication pump failure or blocked lube line", "lubrication",
      "lubrication pump failure, blocked lube line, low lube level, clogged filter",
      "Check the lube reservoir level|Check the lube pump and filter|Stop the machine if the pressure stays low (engineer approval)", lo=0),
    S("MCH-12", "MCH-GUARD1-STATUS", "Cell 1 - safety circuit", "safety circuit status", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 10), "Emergency stop pressed or guard door opened", "guard",
      "emergency stop pressed, guard door open, light curtain broken, safety relay fault",
      "Check which safety device is open|Make sure the cell is clear of people|Reset only after a visual check (engineer approval)", lo=0, hi=1),
    # --------------------------------------------------------------- utilities
    S("AIR-01", "AIR-HDR-P", "Compressor house - air header", "header pressure", "bar", 6.8, 0.05,
      ("set", 4.8), ("low", 5.5, 120), "Compressor trip or a large air demand on the header", "compressor",
      "compressor trip, large air demand, dryer or filter blockage, open drain valve",
      "Check the compressor status and alarms|Look for a large air user or open drain|Start the standby compressor", lo=0),
    S("AIR-02", "AIR-COMP1-STATE", "Compressor 1 - state", "compressor state", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 20), "Compressor motor overload or high temperature trip", "overload",
      "motor overload, high discharge temperature trip, low oil pressure, supply fault",
      "Read the compressor fault code|Check the discharge temperature and oil level|Reset only after the cause is cleared (engineer approval)", lo=0, hi=1),
    S("AIR-03", "AIR-IDLE-FLOW", "Compressor house - idle flow", "idle air flow", "% of full load", 12.0, 0.8,
      ("set", 35.0), ("high", 25.0, 300), "Large leak in the air distribution piping", "leak",
      "large leak, open drain, broken hose, regulator stuck open",
      "Do an ultrasonic leak survey|Close off sections to isolate the leak|Repair leaks and re-check idle flow", lo=0),
    S("AIR-04", "AIR-DRYER1-DEWPT", "Air dryer 1 - outlet", "dew point", "C", -35.0, 0.6,
      ("drift", 40.0, 600), ("high", 3.0, 120), "Dryer failure or saturated desiccant", "dryer",
      "dryer failure, saturated desiccant, failed refrigerant circuit, bypass valve open",
      "Check the dryer status and its regeneration cycle|Close the dryer bypass|Drain the receivers and check for water downstream"),
    S("AIR-05", "AIR-COMP1-DISCH-T", "Compressor 1 - discharge", "discharge temperature", "C", 85.0, 0.6,
      ("drift", 25.0, 600), ("high", 100.0, 120), "Cooler fouled or low compressor oil", "cooler",
      "fouled cooler, low oil level, failed cooling fan, high ambient temperature",
      "Check the cooler and clean it|Check the oil level|Reduce the load until the temperature falls"),
    S("AIR-06", "AIR-FILTER1-DP", "Air filter 1", "filter differential pressure", "bar", 0.3, 0.02,
      ("drift", 0.6, 600), ("high", 0.7, 120), "Clogged filter element", "clogged",
      "clogged filter element, oil carry-over, heavy dust load",
      "Check the differential pressure gauge|Replace the filter element|Check upstream air quality", lo=0),
    S("AIR-07", "AIR-OIL-VAPOUR", "Compressed air - oil vapour monitor", "oil vapour", "ppm", 0.02, 0.003,
      ("set", 0.3), ("high", 0.1, 60), "Compressor oil separator element failure", "separator",
      "failed separator element, overfilled oil, worn compressor seals",
      "Check the oil separator and oil level|Isolate the affected air supply to the paint shop|Replace the separator element", lo=0),
    S("AIR-08", "AIR-RECV1-P", "Air receiver 1", "receiver pressure", "bar", 7.0, 0.05,
      ("off", 2.0), ("high", 8.5, 20), "Pressure control or unloader valve failure", "unloader",
      "unloader valve failure, pressure switch fault, blocked relief valve",
      "Stop the compressor feeding the receiver (engineer approval)|Check the unloader and pressure switch|Confirm the relief valve is free to lift", lo=0),
    S("HVC-01", "HVC-AHU1-CUR", "Air handling unit 1 - fan motor", "fan current", "A", 18.0, 0.4,
      ("set", 1.0), ("low", 1.8, 60), "Fan motor tripped or belt broken", "belt",
      "broken belt, fan motor trip, failed starter, damper closed",
      "Check the fan motor and starter|Inspect the belt and coupling|Restart after fixing the cause", lo=0),
    S("HVC-02", "HVC-BOOTH1-VEL", "Paint booth 1 - airflow", "air velocity", "m/s", 0.5, 0.01,
      ("set", 0.2), ("low", 0.3, 30), "Supply fan failure or clogged filters in the paint booth", "fan",
      "supply fan failure, clogged filters, damper closed, belt slip",
      "Stop painting until airflow is restored (engineer approval)|Check the booth fans and filters|Check dampers and differential pressure", lo=0),
    S("HVC-03", "HVC-BOOTH1-RH", "Paint booth 1 - humidity", "relative humidity", "%", 55.0, 0.6,
      ("off", 20.0), (("high", 70.0, 120), ("low", 40.0, 120)), "Humidifier or dehumidifier control failure", "humidifier",
      "humidifier fault, dehumidifier fault, humidity sensor drift, door open",
      "Check the humidifier and dehumidifier|Verify the humidity sensor with a handheld meter|Hold painting if out of range (engineer approval)", lo=0, hi=100),
    S("HVC-04", "HVC-FILTER2-DP", "Booth filter bank 2", "filter pressure drop", "Pa", 120.0, 3.0,
      ("drift", 160.0, 600), ("high", 240.0, 120), "Loaded HEPA and pre-filters", "hepa",
      "loaded HEPA filter, loaded pre-filter, wet filters",
      "Check the pre-filter and HEPA differential pressure|Replace the pre-filter first|Plan a HEPA filter change", lo=0),
    S("HVC-05", "HVC-EXH1-DUCTP", "Exhaust fan 1 - duct", "duct pressure", "Pa", 250.0, 5.0,
      ("set", 20.0), ("low", 60.0, 30), "Exhaust fan motor failed", "exhaust",
      "exhaust fan motor failure, belt failure, damper closed, duct blockage",
      "Check the exhaust fan motor and belt|Stop the process producing fumes (engineer approval)|Check the duct damper", lo=0),
    S("HVC-06", "HVC-VOC1", "Paint shop - air quality", "VOC concentration", "ppm", 8.0, 0.5,
      ("off", 45.0), ("high", 30.0, 60), "Solvent release or an exhaust shortfall", "solvent",
      "solvent spill, open solvent container, exhaust shortfall, filter saturation",
      "Ventilate the area and keep ignition sources away|Find the solvent source|Check exhaust airflow", lo=0),
    S("HVC-07", "HVC-CHW-SUP-T", "HVAC chilled water - supply", "HVAC chilled water temperature", "C", 7.0, 0.15,
      ("drift", 6.0, 600), ("high", 10.0, 120), "Refrigerant loss or HVAC chiller fault", "refrigerant",
      "low refrigerant, compressor fault, condenser problem, flow switch fault",
      "Check the chiller alarms|Check refrigerant pressures|Call the chiller service contractor"),
    S("HVC-08", "HVC-DAMPER3-ERR", "Damper 3 - position", "position error", "%", 2.0, 0.5,
      ("set", 35.0), ("high", 20.0, 300), "Actuator linkage seized on damper 3", "actuator",
      "seized actuator linkage, failed actuator motor, wrong feedback signal",
      "Compare the command and the actual position|Free the linkage and lubricate|Replace the actuator if needed", lo=0),
    S("STM-01", "STM-HDR-P", "Boiler house - steam header", "steam header pressure", "bar", 8.0, 0.06,
      ("set", 6.0), ("low", 7.0, 300), "Burner underfiring or a large steam demand", "burner",
      "burner underfiring, large steam demand, feedwater problem, steam leak",
      "Check the burner status and firing rate|Check for large steam users|Start the standby boiler", lo=0),
    S("STM-02", "STM-BOILER1-LVL", "Boiler 1 - water level", "boiler water level", "%", 55.0, 0.8,
      ("drift", -35.0, 300), (("low", 30.0, 20), ("fall", 6.0, 20, 60)), "Feedwater pump failure", "feedwater",
      "feedwater pump failure, closed feed valve, level probe fault, high steam demand",
      "Check the feedwater pump and valves|Trip the burner if the level is low-low (the safety trip must act)|Do not feed water to a hot dry boiler without engineer approval", lo=0, hi=100),
    S("STM-03", "STM-BOILER1-P", "Boiler 1 - drum", "boiler pressure", "bar", 9.0, 0.06,
      ("off", 2.0), ("high", 10.2, 20), "Pressure control failure or a safety valve problem", "safety valve",
      "pressure controller failure, stuck safety valve, load loss",
      "Reduce firing immediately|Verify the safety valve lifts at its setpoint|Do not restart until the controls are checked", lo=0),
    S("STM-04", "STM-BURNER1-FLAME", "Boiler 1 - burner", "flame signal", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 10), "Flame scanner fault or an interrupted fuel supply", "scanner",
      "dirty flame scanner, gas pressure low, ignition fault, fuel valve fault",
      "Check the burner management alarm|Check gas pressure and the fuel valve|Clean the flame scanner before relight (engineer approval)", lo=0, hi=1),
    S("STM-05", "STM-LOSS-PCT", "Steam network - mass balance", "steam loss", "%", 1.0, 0.3,
      ("set", 9.0), ("high", 5.0, 300), "Leaking joint or valve gland on the steam network", "gland",
      "leaking valve gland, failed flange gasket, damaged lagging, open vent",
      "Walk the steam lines (listen and look for plumes)|Isolate and repair the leak|Re-check the mass balance", lo=0),
    S("STM-06", "STM-TRAP7-DT", "Steam trap 7", "trap temperature difference", "C", 40.0, 1.2,
      ("set", 4.0), ("low", 10.0, 300), "Trap stuck open passing live steam", "trap",
      "trap stuck open, failed trap internals, wrong trap type",
      "Check the trap with an ultrasonic tester|Replace the trap|Re-check downstream temperature", lo=0),
    S("STM-07", "STM-STACK-T", "Boiler 1 - stack", "stack temperature", "C", 180.0, 1.0,
      ("off", 40.0), ("high", 210.0, 300), "Fouled heat-exchange surfaces", "fouled",
      "fouled boiler tubes, economiser fouling, excess air",
      "Check the combustion O2 and excess air|Plan a boiler cleaning|Check the economiser"),
    S("STM-08", "STM-COND-RET", "Steam network - condensate", "condensate return", "%", 85.0, 1.0,
      ("set", 40.0), ("low", 60.0, 300), "Condensate pump failure or a blocked return line", "condensate pump",
      "condensate pump failure, blocked return line, trap leaks, open drain",
      "Check the condensate pump and receiver|Check return line valves|Check for open drains", lo=0, hi=100),
    # ----------------------------------------------------------------- safety
    S("GAS-01", "GAS-DET1", "Gas room - detector 1", "gas concentration", "%LEL", 0.5, 0.1,
      ("set", 22.0), ("high", 10.0, 10), "Gas pipe joint leak", "joint",
      "leaking pipe joint, failed valve packing, damaged regulator",
      "Evacuate the area and remove ignition sources (follow the emergency procedure)|Isolate the gas supply from a safe place|Do not restart until a gas-safe check is done", lo=0),
    S("GAS-02", "GAS-MAIN-P", "Gas room - supply pressure", "gas supply pressure", "mbar", 210.0, 2.0,
      ("set", 120.0), ("low", 160.0, 60), "Supplier pressure drop or a regulator fault", "regulator",
      "supplier pressure drop, regulator fault, filter blockage, closed valve",
      "Check the incoming pressure with the supplier|Check the regulator and filter|Expect burner trips if it falls further", lo=0),
    S("GAS-03", "GAS-PAINTSTORE-LEL", "Paint store - vapour detector", "solvent vapour", "%LEL", 1.0, 0.2,
      ("set", 18.0), ("high", 10.0, 10), "Solvent spill or ventilation failure in the paint store", "spill",
      "solvent spill, ventilation failure, leaking container",
      "Keep ignition sources away and ventilate|Find and contain the spill|Check the store ventilation fans", lo=0),
    S("GAS-04", "GAS-DIESEL-LVL", "Diesel day tank", "diesel level", "%", 70.0, 0.3,
      ("drift", -50.0, 900), ("low", 25.0, 60), "Delivery overdue or unexpected consumption", "delivery",
      "delivery overdue, unexpected generator run, level transmitter fault",
      "Check the delivery schedule|Check generator running hours|Order fuel", lo=0, hi=100),
    S("GAS-05", "GAS-FUELTANK-LVL", "Fuel storage tank", "fuel tank level", "%", 60.0, 0.1,
      ("drift", -4.0, 600), ("low", 57.0, 60), "Leaking tank, pipe or fitting", "fitting",
      "leaking fitting, damaged pipe, tank corrosion, open drain valve",
      "Check for fuel on the ground and in the bund|Isolate the tank (engineer approval)|Inspect pipes and fittings", lo=0, hi=100),
    S("GAS-06", "GAS-H2-P", "Process gas room - hydrogen line", "process gas pressure", "bar", 4.0, 0.04,
      ("drift", 1.5, 300), (("high", 5.0, 60), ("low", 3.0, 60)), "Cylinder manifold regulator drift or supply fault", "manifold",
      "manifold regulator drift, supply fault, leak, closed valve",
      "Check the manifold regulator and gauges|Check for leaks with a gas detector|Isolate the line if unsafe (engineer approval)", lo=0),
    S("FIR-01", "FIR-ZONE3-ALARM", "Fire panel - zone 3", "fire alarm", "state", 0.0, 0.0,
      ("set", 1.0), ("high", 0.5, 10), "Smoke or heat detected in zone 3 (or a detector fault)", "smoke",
      "smoke from a real fire, a heat source, dust, or a faulty detector",
      "Follow the fire emergency procedure and check the zone|Confirm with the fire warden before silencing|Reset the panel only after the cause is found", lo=0, hi=1),
    S("FIR-02", "FIR-SPRK-P", "Sprinkler system - pressure", "sprinkler pressure", "bar", 7.0, 0.05,
      ("set", 4.5), ("low", 6.0, 60), "Jockey pump failure or a leak in the sprinkler system", "jockey",
      "jockey pump failure, leak in the sprinkler pipework, closed valve",
      "Check the jockey pump and its controller|Check valve positions on the sprinkler supply|Look for leaks", lo=0),
    S("FIR-03", "FIR-PUMP1-AUTO", "Fire pump 1 - mode", "fire pump auto mode", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 30), "Pump selector left in manual or a pump fault", "selector",
      "selector switch left in manual, pump fault, controller fault",
      "Check the pump selector switch position|Return the pump to auto after confirming it is healthy|Test start the pump", lo=0, hi=1),
    S("FIR-04", "FIR-TANK-LVL", "Fire water tank", "fire tank level", "%", 98.0, 0.2,
      ("drift", -25.0, 600), ("low", 80.0, 60), "Tank leak or a closed make-up valve", "leak",
      "tank leakage, closed make-up valve, level transmitter fault",
      "Check the make-up valve|Inspect the tank for leaks|Refill and report the reduced fire water reserve", lo=0, hi=100),
    S("FIR-05", "FIR-VESDA-ER1", "Electrical room 1 - smoke detection", "smoke level", "level", 0.0, 0.0,
      ("set", 2.0), ("high", 0.5, 10), "Overheating electrical equipment in the electrical room", "overheating",
      "overheating cable or equipment, burning insulation, dust",
      "Follow the fire procedure and check for smell and heat|Isolate the suspect equipment (engineer approval)|Thermal scan the room", lo=0),
    S("FIR-06", "FIR-EXIT4-OPEN", "Emergency exit 4", "exit door open", "state", 0.0, 0.0,
      ("set", 1.0), ("high", 0.5, 300), "Door propped open or blocked", "propped",
      "door propped open, door blocked, faulty door sensor",
      "Check and close the door|Check that the route is clear|Report repeated cases to safety", lo=0, hi=1),
    S("FIR-07", "FIR-EYEWASH2-FLOW", "Eye-wash station 2", "eye-wash flow", "L/min", 20.0, 0.4,
      ("set", 5.0), ("low", 12.0, 30), "Valve partially closed or a blocked supply", "valve",
      "partially closed valve, blocked supply, low supply pressure",
      "Test the station and check the valve|Clear the supply line|Tag the station out of service until fixed", lo=0),
    # --------------------------------------------------------------- effluent
    S("EFF-01", "EFF-ETP-PH", "Effluent plant - outlet", "effluent pH", "pH", 7.5, 0.05,
      ("off", -2.5), (("low", 6.0, 60), ("high", 9.0, 60)), "Acid or caustic dosing pump failure", "dosing",
      "dosing pump failure, empty chemical tank, pH probe fault",
      "Check the dosing pumps and chemical tank levels|Check the pH probe with a buffer solution|Hold discharge if out of permit range", lo=0),
    S("EFF-02", "EFF-OUT-COD", "Effluent plant - outlet quality", "effluent COD", "mg/L", 120.0, 4.0,
      ("off", 200.0), ("high", 250.0, 120), "Biological treatment upset", "biological",
      "biological treatment upset, overloaded process, aeration failure",
      "Check aeration and the biological stage|Check the inlet load|Hold discharge until within the permit limit", lo=0),
    S("EFF-03", "EFF-ETPPUMP1-RUN", "Effluent plant - transfer pump 1", "pump run status", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 30), "Pump motor trip or a seized impeller", "impeller",
      "motor trip, seized impeller, dry-run protection, power loss",
      "Check the pump starter and trip indication|Check the impeller for blockage|Watch the sump level while it is off", lo=0, hi=1),
    S("EFF-04", "EFF-SUMP1-LVL", "Effluent sump 1", "sump level", "%", 45.0, 0.6,
      ("drift", 50.0, 900), ("high", 90.0, 60), "Inflow surge or a pump out of service", "inflow",
      "inflow surge, pump out of service, blocked outlet",
      "Check the sump pumps are running|Reduce inflow if possible|Prepare to divert to the standby tank", lo=0, hi=100),
    S("EFF-05", "EFF-OIL1", "Effluent plant - oil monitor", "oil in water", "ppm", 2.0, 0.3,
      ("set", 25.0), ("high", 10.0, 120), "Oil separator bypass or leak", "separator",
      "oil separator bypass, oil leak upstream, skimmer failure",
      "Check the oil separator and skimmer|Trace the oil source upstream|Hold discharge until clean", lo=0),
    S("EFF-06", "EFF-SLUDGEPRESS-STATE", "Sludge press 1", "sludge press state", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 60), "Press hydraulic or feed pump fault", "press",
      "press hydraulic fault, feed pump fault, jam",
      "Read the press fault code|Check the hydraulic unit and the feed pump|Clear the jam before restart", lo=0, hi=1),
    # ------------------------------------------------------------- monitoring
    S("MON-01", "MON-TX9-LEVEL", "Tank 9 level transmitter", "level reading", "%", 50.0, 0.5,
      ("drop",), ("nodata", None, 0, 300), "Sensor or cable disconnected", "cable",
      "disconnected cable, failed transmitter, power loss to the transmitter",
      "Check the transmitter power and cable|Check the signal at the PLC input|Replace the transmitter if dead", lo=0),
    S("MON-03", "MON-PLC3-HB", "PLC 3 heartbeat", "heartbeat", "state", 1.0, 0.0,
      ("drop",), ("nodata", None, 0, 30), "PLC power loss or a broken network cable", "power",
      "PLC power loss, broken network cable, PLC crash",
      "Check the PLC power and status lights|Check the network cable and switch port|Restart the PLC only with engineer approval"),
    S("MON-04", "MON-SWITCH2-PING", "Network switch 2", "ping status", "state", 1.0, 0.0,
      ("set", 0.0), ("low", 0.5, 30), "Switch power or uplink failure", "uplink",
      "switch power failure, uplink cable fault, switch crash",
      "Check the switch power and status lights|Check the uplink cable and port|Replace the switch if dead", lo=0, hi=1),
    S("MON-05", "MON-PIPELINE-LAG", "Data pipeline", "ingestion lag", "s", 4.0, 0.8,
      ("set", 150.0), ("high", 60.0, 60), "Ingestion service backlog", "backlog",
      "ingestion backlog, slow database, network congestion",
      "Check the ingestion service queue|Check database load|Restart the consumer if stuck", lo=0),
    S("MON-06", "MON-CAL-OVERDUE", "Instrument register", "calibration days overdue", "days", 0.0, 0.0,
      ("off", 5.0), ("high", 0.5, 20), "Calibration not performed on schedule", "schedule",
      "calibration missed on schedule, no technician assigned, spare part delay",
      "List the instruments past their due date|Assign calibration work orders|Mark critical instruments first", lo=0),
    S("MON-07", "MON-OT-ROGUE", "OT network monitor", "unauthorised devices", "count", 0.0, 0.0,
      ("set", 1.0), ("high", 0.5, 10), "Unauthorised device connected to the OT network", "unauthorised",
      "unauthorised laptop, rogue device, misconfigured equipment, intrusion",
      "Find the device on the network switch port|Disconnect it after confirming it is not authorised|Inform the security team", lo=0),
    S("MON-08", "MON-UPS-BATT-FAULT", "Monitoring room UPS", "UPS battery fault", "state", 0.0, 0.0,
      ("set", 1.0), ("high", 0.5, 30), "Battery at end of life", "battery",
      "battery at end of life, failed battery test, charger fault",
      "Read the UPS alarm and run a battery test|Replace the batteries|Check the monitoring equipment load", lo=0, hi=1),
]


# ---------------------------------------------------------------------------
# Cross-system scenarios (XSY-02..05): a cause on one system, an effect on another.
# (XSY-01, the power failure, is hand-written in scenarios.py.)
# ---------------------------------------------------------------------------
EXTRA_SENSORS = [
    SensorSpec("QLT-PAINT-DEFECT", "quality", "Paint shop - inspection", "paint defect rate", "%", 1.5, 0.2, min_value=0),
    SensorSpec("XSY-ALARM-RATE", "cross-system", "Plant alarm log - alarm rate", "alarm rate", "alarms/min", 2.0, 1.0, min_value=0),
]
EXTRA_RULES = [  # (sensor, kind, limit, persist, severity)
    ("QLT-PAINT-DEFECT", "high", 5.0, 120, "high"),
    ("XSY-ALARM-RATE", "high", 20.0, 60, "medium"),
]
# id -> (list of (spec id or sensor id, fault tuple, delay s), where the report says it started, root cause)
CROSS = {
    "XSY-02": ([("TMP-03", None, 0), ("MCH-02", ("drift", 45.0, 600), 180)],
               "Chiller plant - chilled water supply",
               "Cooling failure at the chiller plant overheating motor 1"),
    "XSY-03": ([("AIR-01", None, 0), ("MCH-03", None, 60)],
               "Compressor house - air header",
               "Low compressed air pressure stopping line 1"),
    "XSY-04": ([("WTR-10", None, 0), ("QLT-PAINT-DEFECT", ("set", 9.0), 600)],
               "Process water quality station",
               "High conductivity in the process water causing paint defects"),
    "XSY-05": ([("XSY-ALARM-RATE", ("set", 45.0), 0)],
               "Plant alarm log - alarm rate",
               "Many alarms at once from a common cause such as a power or network event"),
}
CROSS_SENSOR_IDS = {"QLT-PAINT-DEFECT", "XSY-ALARM-RATE"}


def _make_fault(sensor: str, fault: tuple, t: int) -> Fault:
    kind = fault[0]
    if kind == "set":
        return Fault("set_value", sensor, t, params={"value": fault[1]})
    if kind == "off":
        return Fault("offset", sensor, t, params={"delta": fault[1]})
    if kind == "drift":
        return Fault("drift", sensor, t, params={"delta": fault[1], "ramp_s": fault[2]})
    if kind == "drop":
        return Fault("dropout", sensor, t)
    raise ValueError(f"unknown fault {fault!r}")


def spec_system(spec_id: str) -> str:
    from simulator.catalogue import PREFIX_SYSTEM
    prefix = spec_id.split("-")[0]
    return PLANT_SYSTEMS.get(prefix) or PREFIX_SYSTEM[prefix]


def by_id() -> dict[str, Spec]:
    return {s.id: s for s in SPECS}


def plant_sensors() -> list[SensorSpec]:
    out = []
    for s in SPECS:
        out.append(SensorSpec(s.sensor, s.system or spec_system(s.id), s.loc, s.metric, s.unit,
                              s.base, s.noise, min_value=s.lo, max_value=s.hi))
    return out + list(EXTRA_SENSORS)


def plant_rules() -> list["Rule"]:
    from simulator.catalogue import load_catalogue
    severity = {c.id: c.severity.lower() for c in load_catalogue()}
    rules = []
    for s in SPECS:
        for kind, limit, persist, *rest in s.rules:
            if kind == "nodata":
                rules.append(Rule(s.sensor, "nodata", None, window_s=rest[0], persist_s=0, severity=severity[s.id]))
            elif kind == "diff":
                rules.append(Rule(s.sensor, "diff", limit, persist_s=persist, other=rest[0], severity=severity[s.id]))
            elif kind in ("rise", "fall"):
                rules.append(Rule(s.sensor, kind, limit, window_s=rest[0], persist_s=persist, severity=severity[s.id]))
            else:
                sev = severity[s.id]
                if sev == "critical" and kind in ("high", "low"):
                    persist = min(persist, CRITICAL_PERSIST_S)        # critical limits do not wait 2 minutes
                rules.append(Rule(s.sensor, kind, limit, persist_s=persist, severity=sev))
    for sensor, kind, limit, persist, sev in EXTRA_RULES:
        rules.append(Rule(sensor, kind, limit, persist_s=persist, severity=sev))
    return rules


def _scenario(spec: Spec):
    def build(t: int):
        faults = [_make_fault(spec.sensor, spec.fault, t + spec.at)]
        system = spec.system or spec_system(spec.id)
        location = spec.loc + (" sensor" if system == "monitoring" else "")
        return faults, dict(system=system, problem=_name(spec.id), location=location, root_cause=spec.root)
    return build


def _cross_scenario(spec_id: str):
    parts, origin, root = CROSS[spec_id]
    table = by_id()

    def build(t: int):
        faults = []
        for ref, fault, delay in parts:
            if ref in table:
                fault = fault or table[ref].fault
                faults.append(_make_fault(table[ref].sensor, fault, t + delay))
            else:
                faults.append(_make_fault(ref, fault, t + delay))
        return faults, dict(system="cross-system", problem=_name(spec_id),
                            location=f"Multiple systems (earliest event: {origin})", root_cause=root)
    return build


def _name(spec_id: str) -> str:
    from simulator.catalogue import load_catalogue
    return {c.id: c.name for c in load_catalogue()}[spec_id]


def plant_scenarios() -> dict:
    out = {s.id: _scenario(s) for s in SPECS}
    out.update({i: _cross_scenario(i) for i in CROSS})
    return out
