from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest

from app.database import Database, classify_time_period, compute_metrics, compute_pet_bcs
from app.protocol import BlueZManufacturerTracker, WeighInDeduplicator, decode_chipsea_c0
from app.sound import ensure_chime_files


SAMPLE_MAC = "AA:BB:CC:DD:EE:FF"


class TestProtocolAndDatabase(unittest.TestCase):
    def test_decode_real_yoda1_packets(self):
        pkt = decode_chipsea_c0(
            mac=SAMPLE_MAC,
            name="Yoda1",
            rssi=-99,
            company_id=0x03C0,
            payload=bytes.fromhex("1e f5 13 88 00 00 25 00 00 00 00 00 00"),
        )
        assert pkt is not None
        self.assertEqual(pkt.seq, 0x03)
        self.assertEqual(pkt.weight_kg, 79.25)
        self.assertEqual(pkt.impedance_raw, 5000)
        self.assertTrue(pkt.is_dummy_impedance)
        self.assertTrue(pkt.stabilized)

    def test_bluez_manufacturer_diff(self):
        tracker = BlueZManufacturerTracker()
        first = tracker.extract_changed(
            SAMPLE_MAC,
            {
                0x03C0: bytes.fromhex("1e f5 13 88 00 00 25 00 00 00 00 00 00"),
                0x04C0: bytes.fromhex("1e f5 13 88 00 00 25 00 00 00 00 00 00"),
            },
        )
        self.assertEqual(first, [])
        second = tracker.extract_changed(
            SAMPLE_MAC,
            {
                0x03C0: bytes.fromhex("1e f5 13 88 00 00 25 00 00 00 00 00 00"),
                0x04C0: bytes.fromhex("1e f5 13 88 00 00 25 00 00 00 00 00 00"),
                0x05C0: bytes.fromhex("1e d2 13 88 00 00 25 00 00 00 00 00 00"),
            },
        )
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0][0], 0x05C0)

    def test_deduplicator_allows_pet_tare_jump(self):
        dedup = WeighInDeduplicator(cooldown_seconds=15.0, pet_jump_kg=2.0)
        human_pkt = decode_chipsea_c0(
            SAMPLE_MAC, "Yoda1", -95, 0x10C0,
            bytes.fromhex("1e c8 13 88 00 00 25 00 00 00 00 00 00"),  # 78.80 kg
        )
        repeat_pkt = decode_chipsea_c0(
            SAMPLE_MAC, "Yoda1", -95, 0x11C0,
            bytes.fromhex("1e ca 13 88 00 00 25 00 00 00 00 00 00"),  # 78.82 kg
        )
        with_pet_pkt = decode_chipsea_c0(
            SAMPLE_MAC, "Yoda1", -95, 0x12C0,
            bytes.fromhex("20 76 13 88 00 00 25 00 00 00 00 00 00"),  # 83.10 kg (+4.30 kg)
        )
        assert human_pkt and repeat_pkt and with_pet_pkt
        self.assertTrue(dedup.should_save(human_pkt))
        self.assertFalse(dedup.should_save(repeat_pkt))
        dedup._last_saved_ts = time.monotonic() - 3.0
        self.assertTrue(dedup.should_save(with_pet_pkt))

    def test_probabilistic_auto_id_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            p1 = db.create_profile({
                "name": "Alex",
                "profile_type": "human",
                "expected_weight_kg": 79.0,
                "min_weight_kg": 74.0,
                "max_weight_kg": 84.0,
                "height_cm": 178,
            })
            p2 = db.create_profile({
                "name": "Pessoa 2",
                "profile_type": "human",
                "expected_weight_kg": 62.0,
                "min_weight_kg": 56.0,
                "max_weight_kg": 68.0,
                "height_cm": 165,
            })

            for idx, w in enumerate([78.8, 77.6, 76.4, 75.3, 74.2, 73.1]):
                m = db.add_measurement(
                    weight_kg=w,
                    measured_at=f"2026-12-0{idx + 1}T08:00:00-03:00",
                )
                self.assertEqual(m["profile_id"], p1["id"])
                self.assertIsNotNone(m["match_confidence"])
                self.assertGreater(m["match_confidence"], 0.85)

            m2 = db.add_measurement(weight_kg=62.4, measured_at="2026-12-07T08:00:00-03:00")
            self.assertEqual(m2["profile_id"], p2["id"])

            m_out = db.add_measurement(weight_kg=18.0, measured_at="2026-12-07T09:00:00-03:00")
            self.assertIsNone(m_out["profile_id"])

    def test_pet_tare_detection_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            human = db.create_profile({
                "name": "Alex",
                "profile_type": "human",
                "expected_weight_kg": 79.0,
                "min_weight_kg": 70.0,
                "max_weight_kg": 90.0,
            })
            pet = db.create_profile({
                "name": "Luna",
                "profile_type": "pet",
                "expected_weight_kg": 4.3,
                "min_weight_kg": 2.0,
                "max_weight_kg": 10.0,
            })

            m_human = db.add_measurement(
                weight_kg=78.80,
                measured_at="2026-12-08T20:00:00-03:00",
            )
            self.assertEqual(m_human["profile_id"], human["id"])
            self.assertFalse(m_human["is_pet_tare"])

            m_pet = db.add_measurement(
                weight_kg=83.10,
                measured_at="2026-12-08T20:00:45-03:00",
            )
            self.assertEqual(m_pet["profile_id"], pet["id"])
            self.assertTrue(m_pet["is_pet_tare"])
            self.assertAlmostEqual(m_pet["weight_kg"], 4.30, places=2)
            self.assertAlmostEqual(m_pet["gross_weight_kg"], 83.10, places=2)
            self.assertAlmostEqual(m_pet["tare_base_weight_kg"], 78.80, places=2)
            self.assertEqual(m_pet["tare_parent_id"], m_human["id"])

            undone = db.undo_tare(m_pet["id"])
            assert undone is not None
            self.assertFalse(undone["is_pet_tare"])
            self.assertAlmostEqual(undone["weight_kg"], 83.10, places=2)

    def test_time_period_filter_and_normalization(self):
        self.assertEqual(classify_time_period("2026-12-08T07:30:00-03:00"), "morning")
        self.assertEqual(classify_time_period("2026-12-08T14:15:00-03:00"), "afternoon")
        self.assertEqual(classify_time_period("2026-12-08T21:10:00-03:00"), "evening")
        self.assertEqual(classify_time_period("2026-12-08T01:20:00-03:00"), "evening")

        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            p = db.create_profile({
                "name": "Alex",
                "profile_type": "human",
                "expected_weight_kg": 78.5,
                "min_weight_kg": 70,
                "max_weight_kg": 90,
            })
            samples = [
                ("2026-12-01T07:30:00-03:00", 78.20),
                ("2026-12-01T21:00:00-03:00", 79.00),
                ("2026-12-02T07:30:00-03:00", 78.10),
                ("2026-12-02T21:00:00-03:00", 78.90),
                ("2026-12-03T07:30:00-03:00", 78.00),
                ("2026-12-03T21:00:00-03:00", 78.80),
                ("2026-12-05T07:30:00-03:00", 77.80),
                ("2026-12-05T21:00:00-03:00", 78.60),
            ]
            for ts, w in samples:
                db.add_measurement(weight_kg=w, measured_at=ts, profile_id=p["id"])

            all_res = db.list_measurements_with_analytics(profile_id=p["id"])
            an = all_res["analytics"]
            self.assertEqual(an["period_counts"]["morning"], 4)
            self.assertEqual(an["period_counts"]["evening"], 4)
            self.assertIsNotNone(an["period_offsets"]["evening"])
            self.assertGreater(an["period_offsets"]["evening"], 0.4)
            self.assertIsNotNone(an["weekly_rate_kg"])
            self.assertLess(an["weekly_rate_kg"], 0.0)

            morning_res = db.list_measurements_with_analytics(profile_id=p["id"], period="morning")
            self.assertEqual(len(morning_res["measurements"]), 4)
            self.assertTrue(all(m["time_period"] == "morning" for m in morning_res["measurements"]))

    def test_unassigned_3h_expiry_and_assigned_only_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            p = db.create_profile({
                "name": "Alex",
                "profile_type": "human",
                "expected_weight_kg": 79.0,
                "min_weight_kg": 70.0,
                "max_weight_kg": 90.0,
            })
            m_assigned = db.add_measurement(weight_kg=79.1, profile_id=p["id"])
            m_recent_un = db.add_measurement(weight_kg=12.0, auto_match_profile=False)
            m_old_un = db.add_measurement(weight_kg=14.0, auto_match_profile=False)

            old_ts = (datetime.now(timezone.utc) - timedelta(hours=3, minutes=10)).isoformat(timespec="seconds")
            with db._connect() as conn:
                conn.execute(
                    "UPDATE measurements SET created_at = ? WHERE id IN (?, ?)",
                    (old_ts, m_assigned["id"], m_old_un["id"]),
                )

            removed = db.purge_expired_unassigned(ttl_hours=3.0)
            self.assertEqual(removed, 1)
            self.assertIsNone(db.get_measurement(m_old_un["id"]))
            self.assertIsNotNone(db.get_measurement(m_recent_un["id"]))
            self.assertIsNotNone(db.get_measurement(m_assigned["id"]))

            all_assigned = db.list_measurements_with_analytics(assigned_only=True)
            ids = [m["id"] for m in all_assigned["measurements"]]
            self.assertEqual(ids, [m_assigned["id"]])
            self.assertEqual(all_assigned["unassigned_count"], 1)

    def test_pet_bcs_and_chime_synthesis(self):
        ideal = compute_pet_bcs(4.1, 4.0)
        self.assertEqual(ideal["pet_bcs"], 5)
        self.assertEqual(ideal["pet_bcs_category"], "Peso ideal")

        over = compute_pet_bcs(5.0, 4.0)
        self.assertEqual(over["pet_bcs"], 7)
        self.assertEqual(over["pet_bcs_category"], "Sobrepeso")

        under = compute_pet_bcs(3.4, 4.0)
        self.assertEqual(under["pet_bcs"], 3)

        files = ensure_chime_files()
        self.assertTrue(files["human"].exists() and files["human"].stat().st_size > 10000)
        self.assertTrue(files["pet"].exists() and files["pet"].stat().st_size > 10000)

    def test_target_diff_sign_and_ideal_bmi_range(self):
        profile_lose = {"profile_type": "human", "height_cm": 178, "target_weight_kg": 75.0}
        m_lose = compute_metrics(79.2, profile_lose)
        self.assertEqual(m_lose["target_diff_kg"], -4.2)
        self.assertAlmostEqual(m_lose["ideal_weight_min_kg"], 58.6, places=1)
        self.assertAlmostEqual(m_lose["ideal_weight_max_kg"], 78.9, places=1)

        m_gain = compute_metrics(72.0, profile_lose)
        self.assertEqual(m_gain["target_diff_kg"], 3.0)

    def test_goal_eta_period_compare_pet_alert_and_backup_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "test.db")
            now = datetime.now(timezone.utc).astimezone()
            human = db.create_profile({
                "name": "Alex",
                "profile_type": "human",
                "height_cm": 178,
                "target_weight_kg": 75.0,
                "expected_weight_kg": 79.0,
                "min_weight_kg": 70.0,
                "max_weight_kg": 90.0,
            })
            pet = db.create_profile({
                "name": "Luna",
                "profile_type": "pet",
                "target_weight_kg": 4.2,
                "expected_weight_kg": 4.2,
                "min_weight_kg": 2.0,
                "max_weight_kg": 10.0,
            })

            for days_ago, w_m, w_e in [(14, 79.5, 80.2), (7, 79.0, 79.7), (1, 78.4, 79.1)]:
                d_m = (now - timedelta(days=days_ago)).replace(hour=8, minute=0, second=0, microsecond=0)
                d_e = (now - timedelta(days=days_ago)).replace(hour=21, minute=0, second=0, microsecond=0)
                db.add_measurement(weight_kg=w_m, measured_at=d_m.isoformat(timespec="seconds"), profile_id=human["id"])
                db.add_measurement(weight_kg=w_e, measured_at=d_e.isoformat(timespec="seconds"), profile_id=human["id"])

            res = db.list_measurements_with_analytics(profile_id=human["id"])
            an = res["analytics"]
            self.assertIsNotNone(an["ideal_band"])
            self.assertEqual(an["target_weight_kg"], 75.0)
            self.assertIsNotNone(an["goal_eta_date"])
            self.assertGreater(an["goal_eta_days"], 0)
            cmp = an["period_comparison"]
            self.assertGreater(cmp["evening_minus_morning"], 0.5)
            self.assertEqual(len(cmp["daily_points"]), 3)

            d1 = (now - timedelta(days=20)).isoformat(timespec="seconds")
            d2 = (now - timedelta(days=1)).isoformat(timespec="seconds")
            db.add_measurement(weight_kg=4.40, measured_at=d1, profile_id=pet["id"])
            db.add_measurement(weight_kg=4.10, measured_at=d2, profile_id=pet["id"])

            alerts = db.compute_pet_health_alerts()
            self.assertEqual(len(alerts), 1)
            self.assertEqual(alerts[0]["profile_name"], "Luna")
            self.assertEqual(alerts[0]["direction"], "loss")
            self.assertEqual(alerts[0]["severity"], "high")
            self.assertLessEqual(alerts[0]["pct_change"], -5.0)

            bk = db.create_backup()
            self.assertTrue(bk["filename"].startswith("balanca_"))
            before_count = len(db.list_measurements(limit=100))
            db.delete_measurement(res["measurements"][0]["id"])
            self.assertEqual(len(db.list_measurements(limit=100)), before_count - 1)

            restored = db.restore_backup(bk["filename"])
            self.assertEqual(restored["restored"], bk["filename"])
            self.assertEqual(len(db.list_measurements(limit=100)), before_count)

    def test_auth_manager_scrypt_sessions_and_rate_limit(self):
        from app.auth import AuthManager, hash_password, verify_password

        h = hash_password("MinhaSenhaForte#123")
        self.assertTrue(verify_password("MinhaSenhaForte#123", h))
        self.assertFalse(verify_password("SenhaErrada", h))

        with tempfile.TemporaryDirectory() as tmp:
            mgr = AuthManager(Path(tmp), username="admin", password="MinhaSenhaForte#123", session_days=30)
            self.assertTrue(mgr.enabled)
            self.assertTrue(mgr.check_credentials("admin", "MinhaSenhaForte#123"))
            self.assertTrue(mgr.check_credentials("ADMIN", "MinhaSenhaForte#123"))
            self.assertFalse(mgr.check_credentials("admin", "errada"))
            self.assertFalse(mgr.check_credentials("outro", "MinhaSenhaForte#123"))

            token = mgr.create_session_token("admin")
            self.assertEqual(mgr.verify_session_token(token), "admin")
            self.assertIsNone(mgr.verify_session_token(token + "x"))
            self.assertIsNone(mgr.verify_session_token(None))

            # Rate limiting bloqueia após 8 falhas
            for _ in range(8):
                mgr.rate_limiter.record_failure("1.2.3.4")
            blocked, retry_after = mgr.rate_limiter.is_blocked("1.2.3.4")
            self.assertTrue(blocked)
            self.assertGreater(retry_after, 0)
            mgr.rate_limiter.reset("1.2.3.4")
            self.assertFalse(mgr.rate_limiter.is_blocked("1.2.3.4")[0])


if __name__ == "__main__":
    unittest.main()
