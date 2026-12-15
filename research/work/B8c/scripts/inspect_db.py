"""Read-only look at MEMORY_PLAY and PLAYCONFIG.RM in a pulled song.db copy."""
import sqlite3, sys
con = sqlite3.connect("file:%s?mode=ro" % sys.argv[1].replace("\\", "/"), uri=True)
tabs = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
print("MEMORY_PLAY exists:", "MEMORY_PLAY" in tabs)
if "MEMORY_PLAY" in tabs:
    rows = con.execute("select SONG_TYPE, POSITION, length(FILEPATH) from MEMORY_PLAY").fetchall()
    print("rows:", len(rows), rows)
try:
    print("PLAYCONFIG.RM:", con.execute("select RM from PLAYCONFIG").fetchall())
except Exception as e:
    print("PLAYCONFIG:", e)
