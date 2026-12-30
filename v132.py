"""Durable repair rechecks and explainable single decisions."""
import json, time
from pathlib import Path
from collections import Counter
import app as m

SCHEMA="""
CREATE TABLE IF NOT EXISTS v132_dirty(path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS v132_single_decisions(path TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS v132_monitor_review(scope TEXT PRIMARY KEY, body TEXT NOT NULL);
"""

def migrate():
    # Upgrade once. Preserve every other setting and allow the strict queue
    # mode to be re-enabled explicitly after migration.
    with m.db() as c:
        if c.execute("SELECT 1 FROM v7_runtime WHERE id='v132-migration'").fetchone():return
        existing=bool(c.execute('SELECT 1 FROM v7_files LIMIT 1').fetchone() or c.execute('SELECT 1 FROM v7_settings LIMIT 1').fetchone())
        r=c.execute('SELECT body FROM v7_settings WHERE id=1').fetchone()
        if r:
            s=json.loads(r[0]);s['protect_imports']=False
            c.execute('UPDATE v7_settings SET body=? WHERE id=1',(json.dumps(s),))
        c.execute("INSERT OR IGNORE INTO v73_pending_auto SELECT path FROM v12_retries")
        c.execute("INSERT OR IGNORE INTO v73_pending_auto SELECT json_extract(body,'$.path') FROM v7_issues WHERE json_extract(body,'$.kind')='missed singles' AND json_extract(body,'$.path') IS NOT NULL")
        c.execute("INSERT INTO v7_runtime VALUES('v132-migration',?)",(json.dumps({'needs_full':existing}),))
    if existing:m.v74.events([('automation','',{'message':'Filesystem-first repair safety enabled. Strict Lidarr queue checks are optional; a full index reconciliation is pending.'})])

def needs_full():
    return bool((m.v7.obj('v7_runtime','v132-migration',{}) or {}).get('needs_full'))
def complete_full():
    if needs_full():m.v7.put('v7_runtime','v132-migration',{'needs_full':False})
def mark_dirty(c,*paths):
    c.executemany('INSERT OR IGNORE INTO v132_dirty VALUES(?)',[(p,) for p in set(paths) if p])
def monitor_review(scope,state,reason):
    d={'scope':scope,'state':state,'reason':reason,'checked':m.now()}
    with m.db() as c:
        old=c.execute('SELECT body FROM v132_monitor_review WHERE scope=?',(scope,)).fetchone()
        old=json.loads(old[0]) if old else {}
        c.execute('INSERT OR REPLACE INTO v132_monitor_review VALUES(?,?)',(scope,json.dumps(d)))
    if old.get('state')!=state or old.get('reason')!=reason:
        m.v74.events([('singles monitoring',scope,{'message':reason,'state':state})])
def diagnostics(c):
    count=c.execute('SELECT COUNT(*) FROM v132_dirty').fetchone()[0]
    monitors=dict(c.execute("SELECT json_extract(body,'$.state'),COUNT(*) FROM v131_monitor GROUP BY 1"))
    review=[json.loads(b) for b, in c.execute("SELECT body FROM v132_monitor_review WHERE json_extract(body,'$.state')='review' ORDER BY json_extract(body,'$.checked') DESC LIMIT 30")]
    decisions=[json.loads(b) for b, in c.execute("SELECT body FROM v132_single_decisions WHERE json_extract(body,'$.action') IN ('review','blocked','disabled') ORDER BY json_extract(body,'$.checked') DESC LIMIT 30")]
    return {'recheck':count,'protection':monitors,'monitor_review':review,'single_decisions':decisions,'upgrade_scan':needs_full()}
