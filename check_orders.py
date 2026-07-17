import sqlite3

conn = sqlite3.connect('crm.db')
conn.row_factory = sqlite3.Row

# Check all salon WhatsApp orders
rows = conn.execute('SELECT * FROM orders WHERE business_type="salon" ORDER BY id DESC').fetchall()
print(f"Salon orders: {len(rows)}")
for r in rows:
    print(dict(r))

conn.close()