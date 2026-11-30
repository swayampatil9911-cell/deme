import os
import tempfile
import unittest

os.environ["DEME_DB_PATH"] = os.path.join(tempfile.gettempdir(), "test_deme_multitenant.db")
if os.path.exists(os.environ["DEME_DB_PATH"]):
    os.remove(os.environ["DEME_DB_PATH"])

from database import get_db, init_db
from engines.discount_engine import generate_discount_recommendations
from engines.pos_engine import execute_fefo_sale
from engines.voice_engine import parse_voice_command


class TestDEMEMultiTenant(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()

    def test_pos_expired_lockout(self):
        conn = get_db()
        expired = conn.execute("SELECT id FROM batches WHERE user_id = 1 AND batch_code = 'BCH010'").fetchone()
        res = execute_fefo_sale(conn, user_id=1, batch_id=expired["id"], qty_to_sell=1)
        conn.close()
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("locked"))

    def test_margin_guarded_discount_floor(self):
        conn = get_db()
        recs = generate_discount_recommendations(conn, user_id=1)
        for r in recs:
            self.assertGreaterEqual(r["new_clearance_price"], r["cost_price"])
        conn.close()

    def test_multilingual_voice_parser(self):
        conn = get_db()
        parsed = parse_voice_command(
            conn,
            user_id=1,
            transcript="Aaj 100 Parle-G packets aale, cost price 8 rupaye, selling price 10 rupaye, manufacturing 25 October ani expiry 20 November 2026 aahe",
            language="mr"
        )
        conn.close()
        self.assertEqual(parsed["intent"], "ADD_BATCH")
        self.assertEqual(parsed["extracted"]["quantity"], 100)


if __name__ == "__main__":
    unittest.main()
