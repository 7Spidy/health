from datetime import date

import pytest
from nacl import public

from health_sync import gh_secret, main as main_mod, notion
from health_sync.transform import build_rows, day_title, sport_bucket, to_local

D8, D9, D10 = date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10)
MS_H = 3_600_000


def sleep(id_, start, end, in_bed_h, nap=False, state="SCORED"):
    return {
        "id": id_, "start": start, "end": end, "timezone_offset": "+05:30", "nap": nap, "score_state": state,
        "score": {
            "stage_summary": {
                "total_in_bed_time_milli": int(in_bed_h * MS_H),
                "total_light_sleep_time_milli": int(in_bed_h * 0.5 * MS_H),
                "total_slow_wave_sleep_time_milli": int(in_bed_h * 0.2 * MS_H),
                "total_rem_sleep_time_milli": int(in_bed_h * 0.2 * MS_H),
            },
            "sleep_performance_percentage": 88, "sleep_consistency_percentage": 79,
            "sleep_efficiency_percentage": 91.2, "respiratory_rate": 15.6,
        },
    }


SLEEPS = [
    # night of 8->9 Dec, ends 9 Dec 05:45 IST (00:15Z)
    sleep("s9", "2026-12-08T15:45:00Z", "2026-12-09T00:15:00Z", 8.5),
    # nap on 9 Dec afternoon
    sleep("nap", "2026-12-09T09:00:00Z", "2026-12-09T09:30:00Z", 0.5, nap=True),
    # unscored sleep must be ignored
    sleep("s10", "2026-12-09T15:45:00Z", "2026-12-10T00:15:00Z", 8, state="PENDING_SCORE"),
]
RECOVERIES = [
    {"sleep_id": "s9", "score_state": "SCORED", "score": {"recovery_score": 67, "hrv_rmssd_milli": 71.43,
     "resting_heart_rate": 52, "spo2_percentage": 96.4, "skin_temp_celsius": 33.71}},
    {"sleep_id": "unknown", "score_state": "SCORED", "score": {"recovery_score": 1}},
]
CYCLES = [{"start": "2026-12-09T00:15:00Z", "timezone_offset": "+05:30",
           "score": {"strain": 9.84, "kilojoule": 8368}}]


def workout(sport, start, end, z2_min=0, z3_min=0, z4_min=0):
    return {"sport_name": sport, "start": start, "end": end, "timezone_offset": "+05:30", "score_state": "SCORED",
            "score": {"average_heart_rate": 120, "zone_durations": {
                "zone_two_milli": z2_min * 60000, "zone_three_milli": z3_min * 60000, "zone_four_milli": z4_min * 60000}}}


WORKOUTS = [
    workout("Pilates", "2026-12-09T01:30:00Z", "2026-12-09T01:53:00Z", z2_min=5),  # physio: zones excluded
    workout("Swimming", "2026-12-09T12:00:00Z", "2026-12-09T12:40:00Z", z2_min=28, z3_min=6),
    workout("Weightlifting", "2026-12-09T13:00:00Z", "2026-12-09T13:45:00Z", z4_min=2),
]
FOOD = [
    {"date": "2026-12-08", "meals_logged": 0, "calories": 0, "protein_g": 0, "carbs_g": 0, "fat_g": 0,
     "fiber_g": 0, "sugar_g": 0, "sodium_mg": 0, "avg_health_score": None, "first_meal_time": None,
     "last_meal_time": None, "meals": []},
    {"date": "2026-12-09", "meals_logged": 2, "calories": 1480, "protein_g": 112.5, "carbs_g": 120, "fat_g": 55,
     "fiber_g": 14, "sugar_g": 30, "sodium_mg": 2900, "avg_health_score": 7.5, "first_meal_time": "07:30",
     "last_meal_time": "19:00", "meals": [
         {"time": "07:30", "name": "Eggs", "calories": 230, "protein_g": 19, "fiber_g": 0},
         {"time": "19:00", "name": "Chicken thighs", "calories": 450, "protein_g": 45, "fiber_g": 1.5}]},
]


@pytest.fixture
def rows():
    return build_rows([D8, D9, D10], SLEEPS, RECOVERIES, CYCLES, WORKOUTS, FOOD)


def test_titles_and_dates(rows):
    assert rows[D9]["Day"] == "2026-12-09 Wed" == day_title(D9)
    assert rows[D9]["Date"] == D9


def test_sleep_assigned_to_wake_date(rows):
    r = rows[D9]
    assert r["Sleep h"] == pytest.approx(7.65)
    assert r["In bed h"] == 8.5
    assert r["Bedtime"] == "21:15" and r["Wake"] == "05:45"
    assert r["Sleep performance %"] == 88
    assert r["Nap min"] == 30
    assert "Sleep h" not in rows[D8]
    assert "Sleep h" not in rows[D10]  # pending score ignored


def test_recovery_follows_its_sleep(rows):
    assert rows[D9]["Recovery %"] == 67
    assert rows[D9]["HRV ms"] == 71.4
    assert rows[D9]["RHR bpm"] == 52


def test_cycle_strain_and_kcal(rows):
    assert rows[D9]["Strain"] == 9.8
    assert rows[D9]["Kcal burned"] == 2000


def test_workouts_bucket_and_zones(rows):
    r = rows[D9]
    assert r["Physio min"] == 23
    assert r["Swim min"] == 40
    assert r["Strength min"] == 45
    assert r["Zone 2 min"] == 28  # physio's 5 min excluded
    assert r["Zone 3 min"] == 6
    assert r["Zone 4-5 min"] == 2
    assert r["Workouts"].startswith("07:00 Pilates 23m")
    assert "Swimming 40m, Z2 28m" in r["Workouts"]


def test_food_logged_and_unlogged(rows):
    assert rows[D9]["Protein g"] == 112.5
    assert rows[D9]["Last meal"] == "19:00"
    assert "Chicken thighs (450 kcal" in rows[D9]["Meals"]
    assert rows[D8]["Meals logged"] == 0
    assert rows[D8]["Kcal in"] is None and rows[D8]["Fibre g"] is None


def test_food_missing_leaves_fields_unset():
    r = build_rows([D9], [], [], [], [], None)[D9]
    assert set(r) == {"Day", "Date"}


def test_sport_bucket():
    assert sport_bucket("Pilates") == "physio"
    assert sport_bucket("Functional Fitness") == "strength"
    assert sport_bucket("Stationary Bike") == "cycle"
    assert sport_bucket("Walking") == "walk"
    assert sport_bucket("Tennis") is None


def test_local_time_respects_offset():
    assert to_local("2026-10-05T00:00:00Z", "+09:00").strftime("%Y-%m-%d %H:%M") == "2026-10-05 09:00"


def test_notion_properties(rows):
    row = dict(rows[D8], **{"Daily note": "should never be written", "Synced": "x"})
    props = notion.to_properties(row)
    assert "Daily note" not in props
    assert props["Day"] == {"title": [{"text": {"content": "2026-12-08 Tue"}}]}
    assert props["Date"] == {"date": {"start": "2026-12-08"}}
    assert props["Kcal in"] == {"number": None}
    assert props["Last meal"] == {"rich_text": []}


def test_notion_text_truncated():
    props = notion.to_properties({"Meals": "x" * 5000})
    assert len(props["Meals"]["rich_text"][0]["text"]["content"]) == 2000


def test_secret_encryption_roundtrip():
    sk = public.PrivateKey.generate()
    import base64
    pk_b64 = base64.b64encode(bytes(sk.public_key)).decode()
    sealed = base64.b64decode(gh_secret.encrypt(pk_b64, "refresh-123"))
    assert public.SealedBox(sk).decrypt(sealed) == b"refresh-123"


def test_main_persists_token_before_fetch_and_survives_platewise_failure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = []
    for k in ("WHOOP_CLIENT_ID", "WHOOP_CLIENT_SECRET", "WHOOP_REFRESH_TOKEN", "PLATEWISE_URL",
              "PLATEWISE_SYNC_TOKEN", "NOTION_TOKEN", "NOTION_DATA_SOURCE_ID"):
        monkeypatch.setenv(k, "x")
    monkeypatch.delenv("GH_PAT", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(main_mod.whoop, "refresh",
                        lambda *a: calls.append("refresh") or {"access_token": "a", "refresh_token": "NEW"})
    monkeypatch.setattr(main_mod, "save_refresh_token", lambda t: calls.append(f"save:{t}"))
    monkeypatch.setattr(main_mod.whoop, "fetch_all", lambda *a: calls.append("fetch") or
                        {"sleeps": [], "recoveries": [], "cycles": [], "workouts": []})

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(main_mod.platewise, "fetch_days", boom)
    monkeypatch.setattr(main_mod.notion, "upsert", lambda tok, ds, row: calls.append("upsert") or "updated")
    monkeypatch.setattr("sys.argv", ["x", "--days", "2"])

    assert main_mod.main() == 1  # platewise failure is reported
    assert calls[:3] == ["refresh", "save:NEW", "fetch"]
    assert calls.count("upsert") == 2  # WHOOP rows still written
