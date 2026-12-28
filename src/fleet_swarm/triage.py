"""Deterministic triage. No LLM can raise, lower or delay a severity."""
from __future__ import annotations

from dataclasses import dataclass

from .models import Alert, Event, Severity, Triage

PERSIST = 3  # consecutive samples beyond a limit before it counts
TREND_STEPS = 1  # how many samples ahead a trend is projected

C, D, L = Severity.CRITICAL, Severity.DEGRADED, Severity.LOW


@dataclass(frozen=True)
class Limit:
    subsystem: str
    label: str
    unit: str
    plausible: tuple[float, float]
    high: bool  # True: too high is bad
    warn: float
    critical: float | None = None


LIMITS = {
    "batt_cell_temp_max_c": Limit("battery", "traction battery cell temperature", "C", (-40, 150), True, 50, 60),
    "batt_coolant_flow_lpm": Limit("battery", "battery coolant flow", "L/min", (0, 60), False, 8),
    "hv_isolation_ohm_per_v": Limit("battery", "high-voltage isolation resistance", "ohm/V", (0, 20000), False, 500, 100),
    "inverter_temp_c": Limit("inverter", "inverter temperature", "C", (-40, 200), True, 85, 95),
    "brake_air_c1_kpa": Limit("brakes", "brake circuit 1 air pressure", "kPa", (0, 1400), False, 600, 450),
    "brake_air_c2_kpa": Limit("brakes", "brake circuit 2 air pressure", "kPa", (0, 1400), False, 600, 450),
    "hvac_compressor_a": Limit("hvac", "HVAC compressor current", "A", (0, 200), True, 45),
    "cabin_temp_c": Limit("hvac", "cabin temperature", "C", (-40, 80), True, 30),
    "lv_bus_v": Limit("low_voltage", "24 V bus voltage", "V", (0, 36), False, 24),
}

DTCS = {
    "BMS-030": ("battery", C, "cell temperature rising with no load"),
    "BMS-014": ("battery", D, "battery coolant pump speed low"),
    "BMS-041": ("battery", D, "isolation resistance falling"),
    "INV-007": ("inverter", D, "inverter gate driver desaturation"),
    "INV-012": ("inverter", D, "inverter torque derate active"),
    "BRK-201": ("brakes", C, "rapid loss of brake air pressure"),
    "BRK-210": ("brakes", D, "brake pressure sensor signal circuit"),
    "AIR-101": ("brakes", D, "air compressor drive fault"),
    "HVA-022": ("hvac", D, "low refrigerant pressure"),
    "LVS-003": ("low_voltage", D, "DC-DC converter output fault"),
    "COM-110": ("network", C, "communication timeout: brake controller"),  # nobody can vouch for silent brakes
    "COM-120": ("network", D, "communication timeout: inverter"),
    "COM-130": ("network", D, "communication timeout: HVAC"),
}

SAFETY_SIGNALS = ("brake_air_c1_kpa", "brake_air_c2_kpa", "batt_cell_temp_max_c")
BRAKES = {"brake_air_c1_kpa", "brake_air_c2_kpa"}
SAMPLE_PERIOD_S = 5


def _first_run(flags: list[bool]) -> int | None:
    """Index where the first run of PERSIST true flags starts."""
    run = 0
    for i, flag in enumerate(flags):
        run = run + 1 if flag else 0
        if run == PERSIST:
            return i - PERSIST + 1
    return None


def _closing_in(values: list[float], limit: float, high: bool) -> bool:
    """Every one of the last PERSIST steps moves toward the limit, and at that rate
    it is reached within TREND_STEPS samples. Persistence alone would miss a fast
    leak that starts just before the window ends."""
    if len(values) <= PERSIST:
        return False
    sign = 1 if high else -1
    tail = [sign * v for v in values[-PERSIST - 1 :]]
    if any(b <= a for a, b in zip(tail, tail[1:])):
        return False
    return tail[-1] + TREND_STEPS * (tail[-1] - tail[0]) / PERSIST >= sign * limit


def triage(event: Event) -> Triage:
    series: dict[str, list[tuple[int, float]]] = {}
    for s in sorted(event.samples, key=lambda s: s.t):
        series.setdefault(s.signal, []).append((s.t, s.value))

    alerts: list[Alert] = []
    suppressed = 0

    def add(id_: str, subsystem: str, severity: Severity, text: str, t: int) -> None:
        alerts.append(Alert(id=id_, subsystem=subsystem, severity=severity, text=text, first_t=t))

    for name, lim in LIMITS.items():
        points = series.get(name, [])
        lo, hi = lim.plausible
        bad = [not lo <= v <= hi for _, v in points]
        if (i := _first_run(bad)) is not None:
            sev = C if name in SAFETY_SIGNALS else D
            add(f"{name}:implausible", lim.subsystem, sev, f"{lim.label} sensor reading implausible", points[i][0])

        good = [p for p, b in zip(points, bad) if not b]
        suppressed += len(points) - len(good)

        def beyond(limit: float) -> list[bool]:
            return [v >= limit if lim.high else v <= limit for _, v in good]

        word = "high" if lim.high else "low"
        for limit, sev in ((lim.critical, C), (lim.warn, D)):
            if limit is None:
                continue
            flags = beyond(limit)
            if (i := _first_run(flags)) is not None:
                add(f"{name}:{word}", lim.subsystem, sev, f"{lim.label} {word} ({good[i][1]:g} {lim.unit})", good[i][0])
                break
        else:
            suppressed += sum(beyond(lim.warn))

        already = any(a.id.startswith(f"{name}:") and a.severity == C for a in alerts)
        if lim.critical is not None and not already and _closing_in([v for _, v in good], lim.critical, lim.high):
            t, v = good[-1]
            add(f"{name}:trend", lim.subsystem, C, f"rapid {'rise' if lim.high else 'loss'} of {lim.label} ({v:g} {lim.unit}), critical limit imminent", t)

    # Silence is not health: a safety signal that stops reporting is an alert. Losing both brake circuits
    # means the brakes are unmonitored, the same danger as a silent brake controller.
    expected = event.window_s // SAMPLE_PERIOD_S
    missing = [name for name in SAFETY_SIGNALS if len(series.get(name, [])) < expected / 2]
    for name in missing:
        lim = LIMITS[name]
        add(f"{name}:missing", lim.subsystem, C if name in BRAKES and BRAKES <= set(missing) else D, f"{lim.label} data missing", 0)

    speed = dict(series.get("speed_kph", []))
    door = [(t, v >= 1 and speed.get(t, 0) > 5) for t, v in series.get("door_open", [])]
    if (i := _first_run([f for _, f in door])) is not None:
        add("door_open:moving", "doors", C, "passenger door open while vehicle moving", door[i][0])
    else:
        suppressed += sum(f for _, f in door)

    seen = set()
    for d in sorted(event.dtcs, key=lambda d: d.t):
        if d.code in seen:
            continue
        seen.add(d.code)
        sub, sev, text = DTCS.get(d.code, ("unknown", D, "fault code not in catalogue"))
        add(d.code, sub, sev, text, d.t)

    severity = next((s for s in (C, D) if any(a.severity == s for a in alerts)), L)
    return Triage(severity=severity, alerts=sorted(alerts, key=lambda a: a.first_t), suppressed=suppressed)
