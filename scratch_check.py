import sqlite3
import glob

for p in glob.glob(r"c:\Users\vanya\Antigravity Projects\Corporate\**\*.db", recursive=True):
    try:
        conn = sqlite3.connect(p)
        c = conn.cursor()
        tables = [t[0] for t in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if 'bookings' in tables:
            rows = c.execute("SELECT id, client_name, service_name, status, reminder_sent_noshow FROM bookings WHERE client_name LIKE '%Анна%' OR id=13").fetchall()
            if rows:
                print("FOUND IN:", p)
                print(rows)
    except Exception as e:
        pass
