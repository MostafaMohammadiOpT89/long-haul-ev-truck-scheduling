#!/usr/bin/env python3
"""
Driver-inspired sequential heuristic for a prescribed route.

Build a schedule in route order using the shared vehicle speed and driver
limits. The heuristic chooses when to charge and take interruptions.

  1. Drive as far as possible.
     At a CS the vehicle continues without charging if the SOC suffices to reach the next
     charging opportunity (next CS or the destination), unless rule 2 applies.
  2. Synchronize upcoming HoS interruptions.
     At a CS, if a break or a daily rest becomes mandatory within t_sync (time-to-limit
     strictly smaller than t_sync), the interruption is taken early at that CS and combined
     with charging. Daily rest is preferred. Default t_sync = distance_per_cs / speed, i.e.
     the interruption is taken here when the next CS cannot be reached before it binds.
  3. Combine necessary charging with an HoS interruption.
     If the SOC is insufficient to reach the next charging opportunity the vehicle charges
     here; the charging stop is always combined with a daily rest (if due within t_sync)
     or otherwise a break.
  4. Take unavoidable HoS interruptions when required.
     If an HoS limit becomes binding on the road (no CS reached in the preceding t_sync
     window) the required break / daily rest is taken at that point.

Charge during the concurrent break or rest. If that is insufficient to
reach the next charging opportunity, extend charging only as required.

If a break would exhaust the daily elapsed window, take a daily rest.
Also check this window when charging extends a break.

Everything the heuristic decides is written to `decision_log` so a schedule can be traced
step by step. `validate_schedule()` replays an activity timeline and verifies all HoS and
battery constraints independently of the construction code.

Run experiments with python main.py --method heuristic_overlap.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Optional, Tuple

from common.route import build_stops, load_stops
from main_parameter_settings import MIN_BREAK_HOURS, MIN_REST_HOURS, SPEED_KMH, TIME_LIMITS

EPS = 1e-9
POLICIES = ("overlap",)


def energy_to_next_opportunity(stops: List[dict], idx: int, consumption: float) -> float:
    """kWh needed from stop idx to the next CS (or the destination if no CS follows)."""
    dist = 0.0
    for j in range(idx + 1, len(stops)):
        dist += stops[j]["dist_from_prev"]
        if stops[j]["kind"] in ("cs", "destination"):
            break
    return dist * consumption


# ===========================================================================
# Core heuristic
# ===========================================================================
class _Schedule:
    """Mutable vehicle/driver state + event timeline + decision log."""

    def __init__(self, battery_capacity: float, charging_power: float, consumption: float):
        self.cap = float(battery_capacity)
        self.cp = float(charging_power)
        self.cons = float(consumption)
        self.t = 0.0
        self.soc = float(battery_capacity)
        self.drive_B = 0.0
        self.drive_R = 0.0
        self.elapsed_B = 0.0
        self.elapsed_R = 0.0
        self.timeline: List[dict] = []
        self.activity_list: List[str] = []
        self.log: List[str] = []
        self.counters = {
            "rule2_sync_stops": 0,
            "rule3_forced_charges": 0,
            "rule4_road_interruptions": 0,
            "customer_interruptions": 0,
            "cs_passed": 0,
            "guard_break_to_rest": 0,
        }

    # --- HoS helpers -------------------------------------------------------
    def time_to_break(self) -> float:
        return max(0.0, min(TIME_LIMITS.driving_since_break - self.drive_B, TIME_LIMITS.elapsed_since_break - self.elapsed_B))

    def time_to_rest(self) -> float:
        return max(0.0, min(TIME_LIMITS.driving_since_rest - self.drive_R, TIME_LIMITS.elapsed_since_rest - self.elapsed_R))

    def _fmt_state(self) -> str:
        return (
            f"t={self.t:.3f}h soc={self.soc:.1f}kWh dB={self.drive_B:.2f} eB={self.elapsed_B:.2f} "
            f"dR={self.drive_R:.2f} eR={self.elapsed_R:.2f}"
        )

    def _event(self, etype: str, start: float, duration: float, **extra) -> dict:
        ev = {
            "type": etype,
            "start_time": start,
            "end_time": start + duration,
            "duration_minutes": duration * 60.0,
        }
        ev.update(extra)
        self.timeline.append(ev)
        return ev

    # --- primitive actions -------------------------------------------------
    def drive(self, hours: float, location: str) -> None:
        if hours <= EPS:
            return
        self._event("drive", self.t, hours, distance_km=hours * SPEED_KMH)
        self.activity_list.append(f"drive: {hours}")
        self.t += hours
        self.drive_B += hours
        self.drive_R += hours
        self.elapsed_B += hours
        self.elapsed_R += hours
        self.soc -= hours * SPEED_KMH * self.cons

    def interruption(self, kind: str, location: str) -> float:
        """Take a break or a daily rest (no charging). Returns its duration (h)."""
        dur = MIN_REST_HOURS if kind == "rest" else MIN_BREAK_HOURS
        self._event(kind, self.t, dur, location=location)
        self.activity_list.append(f"{kind}: {dur}")
        self.t += dur
        if kind == "rest":
            self.drive_R = self.drive_B = 0.0
            self.elapsed_R = self.elapsed_B = 0.0
        else:
            self.drive_B = 0.0
            self.elapsed_B = 0.0
            self.elapsed_R += dur
        return dur

    def charging_stop(self, kind: str, target_soc: float, location: str, reason: str) -> None:
        """
        Interruption `kind` (break / rest) at a CS, with charging running concurrently from
        the moment of arrival. Charging beyond the interruption counts as elapsed (not driving) time.
        """
        dur = MIN_REST_HOURS if kind == "rest" else MIN_BREAK_HOURS
        energy = max(0.0, min(self.cap, target_soc) - self.soc)
        charge_time = energy / self.cp if self.cp > 0 else 0.0
        extra = max(0.0, charge_time - dur)

        # Guard: extra charging after a break must not exceed the remaining daily elapsed window.
        if kind == "break" and (self.elapsed_R + dur + extra) > TIME_LIMITS.elapsed_since_rest + EPS:
            self.log.append(
                f"    guard: break + {extra:.2f}h extra charging would exceed the daily elapsed window "
                f"(eR={self.elapsed_R:.2f}) -> upgraded to daily rest"
            )
            self.counters["guard_break_to_rest"] += 1
            kind = "rest"
            dur = MIN_REST_HOURS
            extra = max(0.0, charge_time - dur)

        t0 = self.t
        self._event(kind, t0, dur, location=location)
        self.activity_list.append(f"{kind}: {dur}")
        if energy > EPS:
            self._event(
                "charge",
                t0,
                charge_time,
                power_kW=self.cp,
                location=location,
                energy_kWh=energy,
                arrival_soc_kWh=self.soc,
                departure_soc_kWh=self.soc + energy,
                synchronized_with=kind,
                overlap_minutes=min(charge_time, dur) * 60.0,
                idle_minutes=extra * 60.0,
                reason=reason,
            )
            self.activity_list.append(f"charge[{kind}_sync]: {charge_time}")
        self.t = t0 + max(dur, charge_time)
        self.soc += energy
        if kind == "rest":
            self.drive_R = self.drive_B = 0.0
            self.elapsed_R = extra
            self.elapsed_B = extra
        else:
            self.drive_B = 0.0
            self.elapsed_B = extra
            self.elapsed_R += dur + extra
        self.log.append(
            f"    -> {kind} {dur:.2f}h + charge {energy:.1f}kWh in {charge_time:.2f}h "
            f"(extra beyond {kind}: {extra:.2f}h) | {self._fmt_state()}"
        )

    def service(self, hours: float, location: str) -> None:
        if hours <= EPS:
            return
        self._event("service", self.t, hours, location=location)
        self.activity_list.append(f"service@{location}: {hours}")
        self.t += hours
        self.elapsed_B += hours
        self.elapsed_R += hours


def _road_interruption_kind(s: _Schedule) -> str:
    """Rule 4 on the road: rest if the rest limit binds (or a break would leave no daily window)."""
    if s.time_to_rest() <= EPS:
        return "rest"
    if s.elapsed_R + MIN_BREAK_HOURS >= TIME_LIMITS.elapsed_since_rest - EPS:
        s.counters["guard_break_to_rest"] += 1
        s.log.append("    guard: a break would leave no daily elapsed window -> daily rest instead")
        return "rest"
    return "break"


def driver_heuristic(
    route: List[dict],
    consumption_rate: float,
    battery_capacity: float,
    charging_power: float,
    distance_per_cs: float,
    policy: str = "overlap",
    t_sync: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Build the schedule. Returns a dict with total_time (h), counts, activity_timeline, activity_list,
    decision_log, feasibility and computation_time (s). Distances in km, times in hours.
    """
    return schedule_stops(build_stops(route, distance_per_cs), consumption_rate, battery_capacity,
                          charging_power, distance_per_cs, policy, t_sync)


def schedule_stops(stops, consumption_rate, battery_capacity, charging_power,
                   distance_per_cs, policy, t_sync):
    """Apply the driver rules to the same prepared stops used for labeling."""
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {POLICIES}, got {policy!r}")
    t_start = time.time()
    if t_sync is None:
        t_sync = float(distance_per_cs) / SPEED_KMH
    t_sync = float(t_sync)

    s = _Schedule(battery_capacity, charging_power, consumption_rate)
    feasible = True
    reason_if_infeasible: Optional[str] = None
    s.log.append(
        f"policy={policy} t_sync={t_sync:.3f}h cap={battery_capacity} cp={charging_power} "
        f"cons={consumption_rate} dcs={distance_per_cs} stops={len(stops)}"
    )

    # Reachability of the first charging opportunity from the depot.
    if stops:
        need0 = energy_to_next_opportunity(stops, 0, consumption_rate)
        if need0 > s.cap + EPS:
            feasible = False
            reason_if_infeasible = (
                f"first charging opportunity needs {need0:.1f} kWh > battery {s.cap:.1f} kWh"
            )
            s.log.append(f"INFEASIBLE: {reason_if_infeasible}")

    for idx in range(1, len(stops)):
        if not feasible:
            break
        stop = stops[idx]
        leg_h = stop["dist_from_prev"] / SPEED_KMH

        # ---- driving leg with rule 4 (on-road interruptions) ----------------------
        remaining = leg_h
        while remaining > EPS:
            delta = min(remaining, s.time_to_break(), s.time_to_rest())
            if delta > EPS:
                s.drive(delta, f"->{stop['name']}")
                remaining -= delta
            if remaining > EPS:
                kind = _road_interruption_kind(s)
                s.counters["rule4_road_interruptions"] += 1
                s.log.append(
                    f"  rule4 on road towards {stop['name']} ({remaining*SPEED_KMH:.1f} km left): "
                    f"{kind} | {s._fmt_state()}"
                )
                s.interruption(kind, f"road->{stop['name']}")
        if s.soc < -1e-6:
            feasible = False
            reason_if_infeasible = f"battery depleted before {stop['name']} (soc={s.soc:.1f} kWh)"
            s.log.append(f"INFEASIBLE: {reason_if_infeasible}")
            break

        # ---- arrival ------------------------------------------------------------------
        if stop["kind"] == "cs":
            need = energy_to_next_opportunity(stops, idx, consumption_rate)
            must_charge = s.soc + EPS < need
            ttb, ttr = s.time_to_break(), s.time_to_rest()
            # "becomes mandatory within t_sync": time-to-limit strictly below t_sync. With
            # t_sync = CS spacing / speed this means: the next CS cannot be reached before the
            # limit binds (an interruption binding exactly at the next CS is taken there).
            rest_due = ttr < t_sync - EPS
            break_due = ttb < t_sync - EPS
            s.log.append(
                f"  at {stop['name']}: need_next={need:.1f}kWh must_charge={must_charge} "
                f"time_to_break={ttb:.2f}h time_to_rest={ttr:.2f}h | {s._fmt_state()}"
            )
            if must_charge and need > s.cap + EPS:
                feasible = False
                reason_if_infeasible = (
                    f"next charging opportunity after {stop['name']} needs {need:.1f} kWh > battery"
                )
                s.log.append(f"INFEASIBLE: {reason_if_infeasible}")
                break
            if must_charge:
                kind = "rest" if rest_due else "break"
                s.counters["rule3_forced_charges"] += 1
                reason = "rule3_forced_charge"
            elif rest_due or break_due:
                kind = "rest" if rest_due else "break"
                s.counters["rule2_sync_stops"] += 1
                reason = "rule2_sync"
            else:
                s.counters["cs_passed"] += 1
                s.log.append("    rule1: pass by (SOC sufficient, no interruption due)")
                continue
            dur = MIN_REST_HOURS if kind == "rest" else MIN_BREAK_HOURS
            target = min(s.cap, s.soc + s.cp * dur)
            if target + EPS < need:
                target = need  # extend only as required to restore reachability
            s.log.append(f"    {reason}: {kind} at CS, target SOC {min(target, s.cap):.1f} kWh ({policy})")
            s.charging_stop(kind, target, stop["name"], reason)
        else:
            svc = stop["service"]
            # Service counts as elapsed time: take the needed interruption before serving.
            guard = 0
            while svc > EPS and (
                s.elapsed_B + svc > TIME_LIMITS.elapsed_since_break + EPS or s.elapsed_R + svc > TIME_LIMITS.elapsed_since_rest + EPS
            ):
                kind = "rest" if s.elapsed_R + svc > TIME_LIMITS.elapsed_since_rest + EPS else "break"
                if kind == "break" and s.elapsed_R + MIN_BREAK_HOURS + svc > TIME_LIMITS.elapsed_since_rest + EPS:
                    kind = "rest"
                s.counters["customer_interruptions"] += 1
                s.log.append(
                    f"  at {stop['name']}: {kind} before service ({svc:.2f}h would exceed elapsed limit) "
                    f"| {s._fmt_state()}"
                )
                s.interruption(kind, stop["name"])
                guard += 1
                if guard > 3:
                    feasible = False
                    reason_if_infeasible = f"service at {stop['name']} cannot be scheduled within HoS"
                    break
            if not feasible:
                s.log.append(f"INFEASIBLE: {reason_if_infeasible}")
                break
            s.service(svc, stop["name"])
            s.log.append(f"  at {stop['name']} ({stop['kind']}): service {svc:.3f}h | {s._fmt_state()}")

    comp = time.time() - t_start
    charges = [e for e in s.timeline if e["type"] == "charge"]
    breaks = [e for e in s.timeline if e["type"] == "break"]
    rests = [e for e in s.timeline if e["type"] == "rest"]
    s.log.append(
        f"DONE feasible={feasible} total_time={s.t:.3f}h charges={len(charges)} breaks={len(breaks)} "
        f"rests={len(rests)} final_soc={s.soc:.1f}kWh"
    )
    return {
        "total_time": s.t,
        "charges": len(charges),
        "breaks": len(breaks),
        "rests": len(rests),
        "feasible": feasible,
        "reason_if_infeasible": reason_if_infeasible,
        "computation_time": comp,
        "activity_timeline": s.timeline,
        "activity_list": s.activity_list,
        "decision_log": s.log,
        "counters": dict(s.counters),
        "final_soc_kWh": s.soc,
        "t_sync_hours": t_sync,
        "policy": policy,
        "n_stops": len(stops),
        "n_cs": sum(1 for st in stops if st["kind"] == "cs"),
    }


# ===========================================================================
# Independent validator (replays the timeline; used by tests and the result class)
# ===========================================================================
def validate_schedule(
    timeline: List[dict], battery_capacity: float, consumption: float, tol: float = 1e-6
) -> List[str]:
    """
    Replay a timeline and return a list of violations (empty = valid).
    Checks: driving / elapsed HoS limits, SOC within [0, cap], and interruption durations.
    Charging overlapping an interruption is accounted as elapsed time only beyond the interruption.
    """
    errs: List[str] = []
    events = sorted(timeline, key=lambda e: (float(e["start_time"]), 0 if e["type"] != "charge" else 1))
    dB = dR = eB = eR = 0.0
    soc = float(battery_capacity)
    cap = float(battery_capacity)
    t_cursor = 0.0
    i = 0
    while i < len(events):
        e = events[i]
        et = e["type"]
        dur = float(e["duration_minutes"]) / 60.0
        if float(e["start_time"]) < t_cursor - tol:
            errs.append(f"overlapping events at t={e['start_time']:.3f} ({et})")
        if et == "drive":
            dB += dur
            dR += dur
            eB += dur
            eR += dur
            soc -= dur * SPEED_KMH * consumption
            if soc < -tol:
                errs.append(f"SOC negative ({soc:.2f} kWh) after drive ending t={e['end_time']:.3f}")
            t_cursor = float(e["end_time"])
        elif et in ("break", "rest"):
            need = MIN_REST_HOURS if et == "rest" else MIN_BREAK_HOURS
            if dur + tol < need:
                errs.append(f"{et} shorter than minimum at t={e['start_time']:.3f}")
            extra = 0.0
            # concurrent charge event(s) starting at the same time
            j = i + 1
            while j < len(events) and abs(float(events[j]["start_time"]) - float(e["start_time"])) <= tol:
                c = events[j]
                if c["type"] == "charge":
                    cdur = float(c["duration_minutes"]) / 60.0
                    soc += cdur * float(c.get("power_kW", 0.0))
                    if soc > cap + 1e-3:
                        errs.append(f"SOC above capacity ({soc:.2f}) after charge at t={c['start_time']:.3f}")
                    extra = max(extra, cdur - dur)
                j += 1
            if et == "rest":
                dR = dB = 0.0
                eR = eB = extra
            else:
                dB = 0.0
                eB = extra
                eR += dur + extra
            t_cursor = float(e["start_time"]) + dur + extra
            i = j
            continue
        elif et == "charge":
            # charge without concurrent interruption (never produced by this heuristic)
            soc += dur * float(e.get("power_kW", 0.0))
            eB += dur
            eR += dur
            t_cursor = float(e["end_time"])
        elif et.startswith("service"):
            eB += dur
            eR += dur
            t_cursor = float(e["end_time"])
        if dB > TIME_LIMITS.driving_since_break + tol:
            errs.append(f"drive_B={dB:.3f} > {TIME_LIMITS.driving_since_break} after {et} ending t={t_cursor:.3f}")
        if dR > TIME_LIMITS.driving_since_rest + tol:
            errs.append(f"drive_R={dR:.3f} > {TIME_LIMITS.driving_since_rest} after {et} ending t={t_cursor:.3f}")
        if eB > TIME_LIMITS.elapsed_since_break + tol:
            errs.append(f"elapsed_B={eB:.3f} > {TIME_LIMITS.elapsed_since_break} after {et} ending t={t_cursor:.3f}")
        if eR > TIME_LIMITS.elapsed_since_rest + tol:
            errs.append(f"elapsed_R={eR:.3f} > {TIME_LIMITS.elapsed_since_rest} after {et} ending t={t_cursor:.3f}")
        i += 1
    return errs


# ===========================================================================
# Result container and synchronization metrics (see README.md in this folder)
# ===========================================================================
class DriverHeuristicResult:
    def __init__(
        self,
        instance_id: str,
        distance_per_cs: float,
        battery_capacity: float,
        charging_power: float,
        consumption_rate: float,
        out: Dict[str, Any],
    ):
        self.instance_id = instance_id
        self.distance_per_cs = distance_per_cs
        self.battery_capacity = battery_capacity
        self.charging_power = charging_power
        self.consumption_rate = consumption_rate
        self.policy = out["policy"]
        self.t_sync_hours = out["t_sync_hours"]
        self.total_time = out["total_time"]
        self.num_charges = out["charges"]
        self.num_breaks = out["breaks"]
        self.num_rests = out["rests"]
        self.feasible = bool(out["feasible"])
        self.reason_if_infeasible = out.get("reason_if_infeasible")
        self.computation_time = out["computation_time"]
        self.activity_timeline = out["activity_timeline"]
        self.activity_list = out["activity_list"]
        self.decision_log = out["decision_log"]
        self.counters = out["counters"]
        self.final_soc_kWh = out["final_soc_kWh"]
        self.n_cs_on_route = out["n_cs"]
        self.validation_errors = validate_schedule(self.activity_timeline, battery_capacity, consumption_rate)
        self._sync_metrics()

    def _sync_metrics(self) -> None:
        tl = self.activity_timeline
        charges = [e for e in tl if e["type"] == "charge"]
        breaks = [e for e in tl if e["type"] == "break"]
        rests = [e for e in tl if e["type"] == "rest"]
        synced = 0
        overlap_total_h = 0.0
        used_b, used_r = set(), set()
        for c in charges:
            cs, ce = c["start_time"], c["end_time"]
            is_sync = False
            best = 0.0
            for k, r in enumerate(rests):
                o = min(ce, r["end_time"]) - max(cs, r["start_time"])
                if o > 0:
                    is_sync = True
                    best = max(best, o)
                    used_r.add(k)
            for k, b in enumerate(breaks):
                o = min(ce, b["end_time"]) - max(cs, b["start_time"])
                if o > 0:
                    is_sync = True
                    best = max(best, o)
                    used_b.add(k)
            if is_sync:
                synced += 1
                overlap_total_h += best
        self.num_synchronized_events = synced
        self.num_unsynchronized_charging_events = len(charges) - synced
        self.num_unsynchronized_breaks = len(breaks) - len(used_b)
        self.num_unsynchronized_rests = len(rests) - len(used_r)
        self.total_charging_time_minutes = sum(e["duration_minutes"] for e in charges)
        self.total_idle_charging_time_minutes = max(0.0, self.total_charging_time_minutes - overlap_total_h * 60.0)
        self.percentage_of_charging_events_synchronized = (synced / len(charges) * 100.0) if charges else 0.0
        self.total_energy_charged_kWh = sum(float(e.get("energy_kWh", 0.0)) for e in charges)
        self.num_charges_sync_with_rest = sum(1 for e in charges if e.get("synchronized_with") == "rest")
        self.num_charges_sync_with_break = sum(1 for e in charges if e.get("synchronized_with") == "break")
        self.total_driving_time_hours = sum(e["duration_minutes"] for e in tl if e["type"] == "drive") / 60.0
        self.total_service_time_hours = sum(e["duration_minutes"] for e in tl if e["type"] == "service") / 60.0
        self.total_break_time_hours = sum(e["duration_minutes"] for e in breaks) / 60.0
        self.total_rest_time_hours = sum(e["duration_minutes"] for e in rests) / 60.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "instance_id": self.instance_id,
            "distance_per_cs": self.distance_per_cs,
            "battery_capacity": self.battery_capacity,
            "charging_power": self.charging_power,
            "consumption_rate": self.consumption_rate,
            "policy": self.policy,
            "t_sync_hours": self.t_sync_hours,
            "total_time": self.total_time,
            "num_charges": self.num_charges,
            "num_breaks": self.num_breaks,
            "num_rests": self.num_rests,
            "num_synchronized_events": self.num_synchronized_events,
            "num_unsynchronized_charging_events": self.num_unsynchronized_charging_events,
            "num_unsynchronized_breaks": self.num_unsynchronized_breaks,
            "num_unsynchronized_rests": self.num_unsynchronized_rests,
            "num_charges_sync_with_rest": self.num_charges_sync_with_rest,
            "num_charges_sync_with_break": self.num_charges_sync_with_break,
            "total_charging_time_minutes": self.total_charging_time_minutes,
            "total_idle_charging_time_minutes": self.total_idle_charging_time_minutes,
            "percentage_of_charging_events_synchronized": self.percentage_of_charging_events_synchronized,
            "total_energy_charged_kWh": self.total_energy_charged_kWh,
            "final_soc_kWh": self.final_soc_kWh,
            "total_driving_time_hours": self.total_driving_time_hours,
            "total_service_time_hours": self.total_service_time_hours,
            "total_break_time_hours": self.total_break_time_hours,
            "total_rest_time_hours": self.total_rest_time_hours,
            "num_rule2_sync_stops": self.counters["rule2_sync_stops"],
            "num_rule3_forced_charges": self.counters["rule3_forced_charges"],
            "num_rule4_road_interruptions": self.counters["rule4_road_interruptions"],
            "num_customer_interruptions": self.counters["customer_interruptions"],
            "num_cs_passed": self.counters["cs_passed"],
            "num_guard_break_to_rest": self.counters["guard_break_to_rest"],
            "num_cs_on_route": self.n_cs_on_route,
            "feasible": self.feasible,
            "reason_if_infeasible": self.reason_if_infeasible,
            "schedule_valid": len(self.validation_errors) == 0,
            "validation_errors": self.validation_errors,
            "computation_time": self.computation_time,
            "synchronization_enabled": True,
            "activity_timeline": self.activity_timeline,
            "decision_log": self.decision_log,
        }

    CSV_EXCLUDE = ("decision_log",)

    def to_csv_row(self) -> Dict[str, Any]:
        d = self.to_dict()
        return {k: v for k, v in d.items() if k not in self.CSV_EXCLUDE}


# ===========================================================================
# One scenario end-to-end (used by the runner script and by main())
# ===========================================================================
def run_one(
    instance_name: str,
    instance_path: str,
    consumption: float,
    distance_per_cs: float,
    battery_cap: float,
    charging_power: float,
    policy: str,
    t_sync: Optional[float] = None,
    *, stops=None,
) -> Dict[str, Any]:
    if stops is None:
        stops = load_stops(instance_path, distance_per_cs)
    out = schedule_stops(stops, consumption, battery_cap, charging_power, distance_per_cs, policy, t_sync)
    return DriverHeuristicResult(instance_name, distance_per_cs, battery_cap, charging_power, consumption, out).to_dict()


def discover_instances(instances_dir: str = "instances") -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []
    if not os.path.isdir(instances_dir):
        return found
    for item in sorted(os.listdir(instances_dir), key=str.lower):
        p = os.path.join(instances_dir, item)
        if not os.path.isdir(p):
            continue
        preferred = os.path.join(p, f"{item}.txt")
        if os.path.exists(preferred):
            found.append((item, preferred))
        else:
            txts = [f for f in os.listdir(p) if f.endswith(".txt")]
            if txts:
                found.append((item, os.path.join(p, txts[0])))
    return found


if __name__ == "__main__":
    raise SystemExit("Use python main.py --method heuristic_overlap")
