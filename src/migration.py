"""Local migration lab: SQLite legacy warehouse to a separate analytical store."""
import argparse
import json
import sqlite3
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL, region TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sales (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id), amount_cents INTEGER NOT NULL CHECK(amount_cents >= 0), sale_date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS changes (seq INTEGER PRIMARY KEY AUTOINCREMENT, entity TEXT NOT NULL, entity_id INTEGER NOT NULL, op TEXT NOT NULL);
'''
TARGET_SCHEMA = '''
CREATE TABLE IF NOT EXISTS dim_customer (customer_key INTEGER PRIMARY KEY, customer_name TEXT NOT NULL, region TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fact_sales (sale_key INTEGER PRIMARY KEY, customer_key INTEGER NOT NULL REFERENCES dim_customer(customer_key), revenue_cents INTEGER NOT NULL CHECK(revenue_cents >= 0), sale_date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS migration_state (id INTEGER PRIMARY KEY CHECK(id=1), watermark INTEGER NOT NULL, initialized INTEGER NOT NULL);
INSERT OR IGNORE INTO migration_state VALUES(1,0,0);
'''


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_source(db):
    db.executescript(SOURCE_SCHEMA)
    for table in ('customers', 'sales'):
        for event, op, row in [('INSERT','I','NEW'),('UPDATE','U','NEW'),('DELETE','D','OLD')]:
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS log_{table}_{event.lower()} AFTER {event} ON {table}
            BEGIN INSERT INTO changes(entity,entity_id,op) VALUES('{table}',{row}.id,'{op}'); END''')
    db.commit()


def seed(db):
    initialize_source(db)
    if db.execute('SELECT COUNT(*) FROM changes').fetchone()[0]:
        raise ValueError('Source already contains change history; use a fresh database.')
    regions = ('North', 'West', 'Central', 'South')
    with db:
        db.executemany('INSERT INTO customers VALUES(?,?,?)', [(i,f'Customer {i:03}',regions[(i-1)%4]) for i in range(1,41)])
        db.executemany('INSERT INTO sales VALUES(?,?,?,?)', [(i,(i-1)%40+1,1000+(i*137)%15000,f'2025-01-{(i-1)%28+1:02}') for i in range(1,201)])


def apply_demo_changes(db):
    with db:
        db.execute("UPDATE customers SET region='East' WHERE id=1")
        db.execute("INSERT INTO customers VALUES(41,'Customer 041','East')")
        db.execute('UPDATE sales SET amount_cents=22000 WHERE id=1')
        db.execute('DELETE FROM sales WHERE id=2')
        db.execute("INSERT INTO sales VALUES(201,41,12500,'2025-02-01')")
        db.execute("INSERT INTO sales VALUES(202,1,4500,'2025-02-02')")


def reconcile(source, target):
    checks = {}
    for name, src, dst in [
        ('customers','SELECT id,name,region FROM customers ORDER BY id','SELECT customer_key,customer_name,region FROM dim_customer ORDER BY customer_key'),
        ('sales','SELECT id,customer_id,amount_cents,sale_date FROM sales ORDER BY id','SELECT sale_key,customer_key,revenue_cents,sale_date FROM fact_sales ORDER BY sale_key')]:
        left, right = source.execute(src).fetchall(), target.execute(dst).fetchall()
        checks[name] = {'source_count':len(left),'target_count':len(right),'exact_match':left==right}
    src_total = source.execute('SELECT COALESCE(SUM(amount_cents),0) FROM sales').fetchone()[0]
    dst_total = target.execute('SELECT COALESCE(SUM(revenue_cents),0) FROM fact_sales').fetchone()[0]
    checks['revenue'] = {'source_cents':src_total,'target_cents':dst_total,'match':src_total==dst_total}
    checks['foreign_keys_valid'] = not target.execute('PRAGMA foreign_key_check').fetchall()
    checks['passed'] = all([checks['customers']['exact_match'],checks['sales']['exact_match'],checks['revenue']['match'],checks['foreign_keys_valid']])
    return checks


def migrate(source, target, fail_before_commit=False):
    target.executescript(TARGET_SCHEMA)
    source.execute('BEGIN')
    try:
        with target:
            target.execute('BEGIN IMMEDIATE')
            watermark, initialized = target.execute('SELECT watermark,initialized FROM migration_state WHERE id=1').fetchone()
            high = source.execute('SELECT COALESCE(MAX(seq),0) FROM changes').fetchone()[0]
            if high < watermark:
                raise RuntimeError('Source change history has moved backwards; rebuild required.')
            changes = source.execute('SELECT entity,entity_id FROM changes WHERE seq>? AND seq<=?',(watermark,high)).fetchall()
            keys = {table: set() for table in ('customers','sales')}
            for entity, key in changes:
                keys[entity].add(key)
            if not initialized:
                for table in keys:
                    keys[table] = {row[0] for row in source.execute(f'SELECT id FROM {table}')}
            # Resolve final source state in a single read snapshot. Apply parent upserts
            # before facts and delete facts before parents to preserve foreign keys.
            for table, dest, pk, upsert in [
                ('customers','dim_customer','customer_key','INSERT INTO dim_customer VALUES(?,?,?) ON CONFLICT(customer_key) DO UPDATE SET customer_name=excluded.customer_name,region=excluded.region'),
                ('sales','fact_sales','sale_key','INSERT INTO fact_sales VALUES(?,?,?,?) ON CONFLICT(sale_key) DO UPDATE SET customer_key=excluded.customer_key,revenue_cents=excluded.revenue_cents,sale_date=excluded.sale_date')]:
                for key in sorted(keys[table]):
                    row = source.execute(f'SELECT * FROM {table} WHERE id=?',(key,)).fetchone()
                    if row is not None:
                        target.execute(upsert,row)
            for table,dest,pk in [('sales','fact_sales','sale_key'),('customers','dim_customer','customer_key')]:
                for key in sorted(keys[table]):
                    if source.execute(f'SELECT 1 FROM {table} WHERE id=?',(key,)).fetchone() is None:
                        target.execute(f'DELETE FROM {dest} WHERE {pk}=?',(key,))
            checks = reconcile(source,target)
            if not checks['passed']:
                raise RuntimeError('Reconciliation failed: '+json.dumps(checks))
            if fail_before_commit:
                raise RuntimeError('Simulated failure before commit')
            target.execute('UPDATE migration_state SET watermark=?,initialized=1 WHERE id=1',(high,))
        return {'mode':'incremental' if initialized else 'full','watermark_before':watermark,'watermark_after':high,'change_events':len(changes),'distinct_keys':{k:len(v) for k,v in keys.items()},'reconciliation':checks}
    finally:
        source.rollback()  # Release the read-only snapshot.


def demo(directory):
    directory = Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    paths = [directory/'legacy.db', directory/'target.db']
    if any(p.exists() for p in paths):
        raise ValueError('Demo requires an empty output directory (existing databases are not overwritten).')
    with closing(connect(paths[0])) as source, closing(connect(paths[1])) as target:
        seed(source)
        full = migrate(source,target)
        apply_demo_changes(source)
        incremental = migrate(source,target)
        replay = migrate(source,target)
        regional = target.execute('SELECT region,COUNT(sale_key),SUM(revenue_cents) FROM dim_customer JOIN fact_sales USING(customer_key) GROUP BY region ORDER BY region').fetchall()
    result = {'full':full,'incremental':incremental,'replay':replay,'regional_kpis':[{'region':r,'sales':n,'revenue_cents':a} for r,n,a in regional]}
    (directory/'migration_report.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'run')
    args = parser.parse_args()
    print(json.dumps(demo(args.output),indent=2))
