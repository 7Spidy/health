"""Pure transforms: WHOOP + Platewise payloads -> one row per local date.

Row convention (matches the WHOOP app):
  - sleep / recovery on date D = the main sleep that ENDED on the morning of D
  - strain, workouts, food on date D = activity during D
So food on D is compared with sleep/recovery on D+1.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

MS_PER_H = 3_600_000
MS_PER_MIN = 60_000
KJ_PER_KCAL = 4.184
IST = timezone(timedelta(hours=5, minutes=30))

# sport_name (lowercase) substring -> bucket. Order matters: first match wins.
SPORT_BUCKETS = [
    ("pilates", "physio"),  # the daily physio routine is logged as Pilates in WHOOP
    ("physio", "physio"),
    ("weight", "strength"),
    ("strength", "strength"),
    ("functional fitness", "strength"),
    ("powerlifting", "strength"),
    ("swim", "swim"),
    ("cycl", "cycle"),
    ("spin", "cycle"),
    ("bike", "cycle"),
    ("walk", "walk"),
    ("hik", "walk"),
]


def parse_offset(offset: str | None) -> timezone:
    """'+05:30' -> tzinfo. Falls back to IST."""
    if not offset:
        return IST
    try:
        sign = -1 if offset.startswith("-") else 1
        hh, mm = offset.lstrip("+-").split(":")
        return timezone(sign * timedelta(hours=int(hh), minutes=int(mm)))
    except (ValueError, AttributeError):
        return IST


def to_local(ts: str, offset: str | None) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt.astimezone(parse_offset(offset))


def day_title(d: date) -> str:
    return f"{d.isoformat()} {d.strftime('%a')}"


def sport_bucket(name: str | None) -> str | None:
    n = (name or "").lower()
    for needle, bucket in SPORT_BUCKETS:
        if needle in n:
            return bucket
    return None


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def _scored(rec: dict) -> bool:
    return rec.get("score_state") == "SCORED" and rec.get("score") is not None


def build_rows(
    dates: list[date],
    sleeps: list[dict],
    recoveries: list[dict],
    cycles: list[dict],
    workouts: list[dict],
    food_days: list[dict] | None,
) -> dict[date, dict]:
    """Return {date: {notion_property_name: value}} for each requested date.

    Only keys with data are set, except food fields, which are explicitly None on
    days with no meals logged so Notion averages skip them.
    """
    wanted = set(dates)
    rows: dict[date, dict] = {d: {} for d in dates}

    # --- Sleep: main sleep per local end date (longest wins), naps summed.
    main_sleep: dict[date, dict] = {}
    sleep_date_by_id: dict[str, date] = {}
    naps: dict[date, float] = {}
    for s in sleeps:
        if not _scored(s):
            continue
        end_local = to_local(s["end"], s.get("timezone_offset"))
        d = end_local.date()
        in_bed = s["score"]["stage_summary"].get("total_in_bed_time_milli") or 0
        if s.get("nap"):
            naps[d] = naps.get(d, 0) + in_bed / MS_PER_MIN
            continue
        cur = main_sleep.get(d)
        if cur is None or in_bed > cur["score"]["stage_summary"].get("total_in_bed_time_milli", 0):
            main_sleep[d] = s
    for d, s in main_sleep.items():
        sleep_date_by_id[s["id"]] = d
        if d not in wanted:
            continue
        sc = s["score"]
        st = sc["stage_summary"]
        asleep = sum(st.get(k) or 0 for k in (
            "total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli", "total_rem_sleep_time_milli"))
        rows[d].update({
            "Sleep h": _r(asleep / MS_PER_H, 2),
            "In bed h": _r((st.get("total_in_bed_time_milli") or 0) / MS_PER_H, 2),
            "REM h": _r((st.get("total_rem_sleep_time_milli") or 0) / MS_PER_H, 2),
            "Deep h": _r((st.get("total_slow_wave_sleep_time_milli") or 0) / MS_PER_H, 2),
            "Sleep performance %": _r(sc.get("sleep_performance_percentage"), 0),
            "Sleep consistency %": _r(sc.get("sleep_consistency_percentage"), 0),
            "Sleep efficiency %": _r(sc.get("sleep_efficiency_percentage"), 1),
            "Resp rate": _r(sc.get("respiratory_rate"), 1),
            "Bedtime": to_local(s["start"], s.get("timezone_offset")).strftime("%H:%M"),
            "Wake": to_local(s["end"], s.get("timezone_offset")).strftime("%H:%M"),
        })
    for d, mins in naps.items():
        if d in wanted:
            rows[d]["Nap min"] = round(mins)

    # --- Recovery: attach to the date of the sleep it scores.
    for rec in recoveries:
        if not _scored(rec):
            continue
        d = sleep_date_by_id.get(rec.get("sleep_id"))
        if d is None or d not in wanted:
            continue
        sc = rec["score"]
        rows[d].update({
            "Recovery %": _r(sc.get("recovery_score"), 0),
            "HRV ms": _r(sc.get("hrv_rmssd_milli"), 1),
            "RHR bpm": _r(sc.get("resting_heart_rate"), 0),
            "SpO2 %": _r(sc.get("spo2_percentage"), 1),
            "Skin temp C": _r(sc.get("skin_temp_celsius"), 2),
        })

    # --- Cycles: day strain by local start date (highest strain wins if two).
    best_cycle: dict[date, dict] = {}
    for c in cycles:
        if c.get("score") is None:
            continue
        d = to_local(c["start"], c.get("timezone_offset")).date()
        if d not in wanted:
            continue
        cur = best_cycle.get(d)
        if cur is None or (c["score"].get("strain") or 0) > (cur["score"].get("strain") or 0):
            best_cycle[d] = c
    for d, c in best_cycle.items():
        sc = c["score"]
        rows[d]["Strain"] = _r(sc.get("strain"), 1)
        if sc.get("kilojoule") is not None:
            rows[d]["Kcal burned"] = round(sc["kilojoule"] / KJ_PER_KCAL)

    # --- Workouts: minutes by bucket + zone minutes (physio excluded from zones).
    agg: dict[date, dict] = {}
    for w in sorted(workouts, key=lambda x: x["start"]):
        if not _scored(w):
            continue
        start_local = to_local(w["start"], w.get("timezone_offset"))
        d = start_local.date()
        if d not in wanted:
            continue
        a = agg.setdefault(d, {"Zone 2 min": 0.0, "Zone 3 min": 0.0, "Zone 4-5 min": 0.0,
                               "Physio min": 0.0, "Strength min": 0.0, "Walk min": 0.0,
                               "Swim min": 0.0, "Cycle min": 0.0, "_lines": []})
        end_local = to_local(w["end"], w.get("timezone_offset"))
        dur_min = (end_local - start_local).total_seconds() / 60
        bucket = sport_bucket(w.get("sport_name"))
        if bucket:
            a[f"{bucket.capitalize()} min"] += dur_min
        z = w["score"].get("zone_durations") or {}
        z2 = (z.get("zone_two_milli") or 0) / MS_PER_MIN
        if bucket != "physio":
            a["Zone 2 min"] += z2
            a["Zone 3 min"] += (z.get("zone_three_milli") or 0) / MS_PER_MIN
            a["Zone 4-5 min"] += ((z.get("zone_four_milli") or 0) + (z.get("zone_five_milli") or 0)) / MS_PER_MIN
        label = w.get("sport_name") or "activity"
        extra = f", Z2 {round(z2)}m" if bucket != "physio" and z2 >= 1 else ""
        avg_hr = w["score"].get("average_heart_rate")
        hr = f", avg {avg_hr} bpm" if avg_hr else ""
        a["_lines"].append(f"{start_local:%H:%M} {label} {round(dur_min)}m{extra}{hr}")
    for d, a in agg.items():
        lines = a.pop("_lines")
        rows[d].update({k: round(v) for k, v in a.items()})
        rows[d]["Workouts"] = "; ".join(lines)

    # --- Food (Platewise daily totals).
    if food_days is not None:
        for f in food_days:
            d = date.fromisoformat(f["date"])
            if d not in wanted:
                continue
            n = f.get("meals_logged") or 0
            logged = n > 0
            rows[d].update({
                "Meals logged": n,
                "Kcal in": f["calories"] if logged else None,
                "Protein g": f["protein_g"] if logged else None,
                "Carbs g": f["carbs_g"] if logged else None,
                "Fat g": f["fat_g"] if logged else None,
                "Fibre g": f["fiber_g"] if logged else None,
                "Sugar g": f["sugar_g"] if logged else None,
                "Sodium mg": f["sodium_mg"] if logged else None,
                "Food score": f.get("avg_health_score") if logged else None,
                "First meal": f.get("first_meal_time") or "",
                "Last meal": f.get("last_meal_time") or "",
                "Meals": "; ".join(
                    f"{m['time']} {m['name']} ({m['calories']} kcal, {m['protein_g']}g P, {m['fiber_g']}g fibre)"
                    for m in f.get("meals", [])
                ),
            })

    for d in dates:
        rows[d]["Day"] = day_title(d)
        rows[d]["Date"] = d
    return rows
