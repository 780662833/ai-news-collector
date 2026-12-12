import sqlite3
from core.database import DEFAULT_DB_PATH

conn = sqlite3.connect(DEFAULT_DB_PATH)

tables = conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
).fetchall()

print("数据库表：", [row[0] for row in tables])

conn.close()