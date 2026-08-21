import sys
import io
import sqlite3
import json

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

conn = sqlite3.connect('crm.db')
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute("SELECT * FROM clients WHERE name = 'Абагян Инна'")
client = dict(cur.fetchone())
print('Client:', json.dumps(client, ensure_ascii=False, indent=2))

cur.execute("SELECT * FROM users WHERE id = ?", (client['tenant_id'],))
user = cur.fetchone()
if user:
    print('User/Tenant:', json.dumps(dict(user), ensure_ascii=False, indent=2))

cur.execute("SELECT * FROM sessions WHERE session_id LIKE ?", ('%' + client['phone'] + '%',))
sess = [dict(s) for s in cur.fetchall()]
print('Sessions count:', len(sess))
for s in sess:
    print('Session:', json.dumps(s, ensure_ascii=False, indent=2))
