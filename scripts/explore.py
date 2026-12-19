import sqlite3

conn = sqlite3.connect("data/prod_knowledge.sqlite3")
conn.row_factory = sqlite3.Row

tables = [r[0] for r in conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table'"
)]

for t in tables:
    count = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})")]
    print(f"\n=== {t} ({count} lignes) ===")
    print("Colonnes :", cols)
    for row in conn.execute(f"SELECT * FROM {t} LIMIT 2"):
        for k in row.keys():
            val = str(row[k])
            print(f"  {k}: {val[:200]}{'...' if len(val) > 200 else ''}")
        print("  ---")