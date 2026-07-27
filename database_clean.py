import sqlite3
import json

def clean_lid_sessions():
    conn = sqlite3.connect('/app/crm.db')
    cursor = conn.cursor()

    cursor.execute("SELECT session_id, messages_json FROM sessions WHERE session_id LIKE '%79281518795%' OR session_id LIKE 'whatsapp_75179%'")
    rows = cursor.fetchall()
    print(f"Found {len(rows)} service/LID sessions to merge into 79001312982")

    cursor.execute("SELECT messages_json FROM sessions WHERE session_id='whatsapp_79001312982@c.us'")
    target_row = cursor.fetchone()
    target_msgs = json.loads(target_row[0]) if target_row and target_row[0] else []

    for r in rows:
        if r[1]:
            lid_msgs = json.loads(r[1])
            for m in lid_msgs:
                if m not in target_msgs:
                    target_msgs.append(m)

    cursor.execute("UPDATE sessions SET messages_json=? WHERE session_id='whatsapp_79001312982@c.us'", (json.dumps(target_msgs, ensure_ascii=False),))
    for r in rows:
        cursor.execute("DELETE FROM sessions WHERE session_id=?", (r[0],))
    conn.commit()
    conn.close()
    print("MERGED_SERVICE_SESSIONS_SUCCESSFULLY")

if __name__ == "__main__":
    clean_lid_sessions()
