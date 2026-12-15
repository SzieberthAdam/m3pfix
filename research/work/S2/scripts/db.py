import sys,sqlite3
c=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True)
print(c.execute("select sql from sqlite_master where name='SYSCONFIG'").fetchone()[0])
cur=c.execute('select * from SYSCONFIG')
names=[d[0] for d in cur.description]
for r in cur.fetchall():
    for n,v in zip(names,r): print(' ',n,'=',repr(v))
print(c.execute('pragma user_version').fetchone())
print([r[0] for r in c.execute("select name from sqlite_master where type='table'")])
