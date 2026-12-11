import sqlite3

db = sqlite3.connect(r"instance\next_episode.db")
cur = db.cursor()

cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
print(cur.fetchall())

