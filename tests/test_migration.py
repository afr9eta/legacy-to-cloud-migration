import sqlite3
import unittest
from src.migration import seed, apply_demo_changes, migrate, reconcile

class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.source = sqlite3.connect(':memory:')
        self.target = sqlite3.connect(':memory:')
        for db in (self.source,self.target):
            db.execute('PRAGMA foreign_keys=ON')
        seed(self.source)

    def tearDown(self):
        self.source.close(); self.target.close()

    def test_full(self):
        result = migrate(self.source,self.target)
        self.assertEqual(result['mode'],'full')
        self.assertEqual(result['reconciliation']['sales']['target_count'],200)
        self.assertTrue(result['reconciliation']['passed'])

    def test_incremental_insert_update_delete(self):
        migrate(self.source,self.target)
        apply_demo_changes(self.source)
        result = migrate(self.source,self.target)
        self.assertEqual(result['change_events'],6)
        self.assertEqual(result['reconciliation']['sales']['target_count'],201)
        self.assertEqual(result['reconciliation']['customers']['target_count'],41)
        self.assertEqual(self.target.execute('SELECT revenue_cents FROM fact_sales WHERE sale_key=1').fetchone()[0],22000)
        self.assertIsNone(self.target.execute('SELECT 1 FROM fact_sales WHERE sale_key=2').fetchone())

    def test_replay(self):
        migrate(self.source,self.target)
        apply_demo_changes(self.source)
        first=migrate(self.source,self.target)
        again=migrate(self.source,self.target)
        self.assertEqual(again['change_events'],0)
        self.assertEqual(first['watermark_after'],again['watermark_after'])
        self.assertTrue(again['reconciliation']['passed'])

    def test_rollback_and_retry(self):
        first=migrate(self.source,self.target)
        apply_demo_changes(self.source)
        with self.assertRaisesRegex(RuntimeError,'Simulated failure'):
            migrate(self.source,self.target,fail_before_commit=True)
        self.assertEqual(self.target.execute('SELECT watermark FROM migration_state').fetchone()[0],first['watermark_after'])
        self.assertEqual(self.target.execute('SELECT COUNT(*) FROM fact_sales').fetchone()[0],200)
        self.assertTrue(migrate(self.source,self.target)['reconciliation']['passed'])

    def test_reconciliation_detects_tampering(self):
        migrate(self.source,self.target)
        with self.target:
            self.target.execute('UPDATE fact_sales SET revenue_cents=0 WHERE sale_key=1')
        self.assertFalse(reconcile(self.source,self.target)['passed'])
        with self.assertRaisesRegex(RuntimeError,'Reconciliation failed'):
            migrate(self.source,self.target)

    def test_parent_delete(self):
        migrate(self.source,self.target)
        with self.source:
            self.source.execute('DELETE FROM sales WHERE customer_id=1')
            self.source.execute('DELETE FROM customers WHERE id=1')
        self.assertTrue(migrate(self.source,self.target)['reconciliation']['passed'])
        self.assertIsNone(self.target.execute('SELECT 1 FROM dim_customer WHERE customer_key=1').fetchone())

if __name__=='__main__': unittest.main()
