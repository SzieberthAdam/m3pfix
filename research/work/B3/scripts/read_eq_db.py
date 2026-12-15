"""Print the EQ-related tables of a copy of song.db (read-only)."""
import sqlite3, sys
con = sqlite3.connect('file:%s?mode=ro' % sys.argv[1], uri=True)
names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
print('tables:', names)
for t in names:
    if any(k in t.upper() for k in ('EQ', 'GAIN', 'PLAYCONFIG')):
        cur = con.execute('select * from "%s"' % t)
        print('==', t, [d[0] for d in cur.description])
        for r in cur.fetchall()[:40]:
            print('  ', r)
