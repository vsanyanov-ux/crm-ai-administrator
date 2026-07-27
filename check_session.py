import sqlite3
conn = sqlite3.connect('/app/crm.db')
cursor = conn.cursor()
cursor.execute("SELECT session_id, messages_json FROM sessions WHERE session_id LIKE '%79281518795%'")
rows = cursor.fetchall()
print("ROWS FOR 79281518795:", rows)
conn.close()
