"""只在 Codex 任务有效期间观察当前单灯。仅对尚未接收任何操作的新启动补发一次。"""
from contextlib import closing
from pathlib import Path
import hashlib
import re
import sqlite3
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import device
import live

DB = device.STATE/'activity.sqlite'
WORK_LIMIT = 1800
WAIT_LIMIT = 86400
POLL = 5
BOOT = re.compile(r'[0-9a-f]{16}')


def current(path, now):
    if not path.is_file():
        return None
    # 只取当前汇总状态。已结束、手动测试、断开和上一次所选灯的凭据都不能用来补发。
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=.35)) as db:
        row = db.execute("""SELECT d.phase,l.stamp,l.result,r.vault,r.action FROM desired d
            JOIN light l ON l.id=d.id AND l.phase=d.phase
            JOIN live_receipt r ON r.id=l.id AND r.stamp=l.stamp
            WHERE d.id=1 AND r.source='codex' AND r.vault IS NOT NULL
              AND d.phase IN ('working','waiting')
              AND EXISTS(SELECT 1 FROM turns t WHERE t.phase=d.phase
                AND t.stamp BETWEEN ?-(CASE WHEN t.phase='waiting' THEN ? ELSE ? END) AND ?)
            """, (now,WAIT_LIMIT,WORK_LIMIT,now+30)).fetchone()
        return row


def state(cfg):
    data = device.api(*cfg[:2],'devices/'+cfg[2]+'/signal-state',timeout=3)
    if (data.get('version')!=1 or data.get('online') is not True or
            not BOOT.fullmatch(data.get('bootID') or '') or
            type(data.get('revision')) is not int or data['revision']<0 or
            data.get('source')!='device' or type(data.get('on')) is not bool or
            type(data.get('rgb')) is not int or data['on']!=bool(data['rgb']) or 'actionID' not in data):
        return None
    return data


def pristine(data):
    return data and data['revision']==0 and data['actionID'] is None and not data['on']


def ready(cfg):
    items=device.api(*cfg[:2],'devices',timeout=4)['devices']
    matches=[i for i in items if i.get('id')==cfg[2] and i.get('virtual') is False
             and i.get('model')=='LS-SG01' and i.get('productID')=='lightsmart.signal.v1']
    if len(matches)!=1:
        return False
    api=matches[0].get('api') or {}
    return (api.get('online') is True and api.get('busy') is False and
            api.get('signalEffectVersion')==1 and 'color' in api.get('kinds',[])
            and 'ringVersion' not in api and 'taskSlots' not in api)


def poll(path, now=None):
    # 独立于任务记录的观测表。记录的启动摘要和操作时间不能用于控制其他设备。
    clock = time.time if now is None else lambda:now
    row=current(path,clock())
    if not row:
        return 'idle'
    phase,stamp,result,vault,action=row
    receipt={}
    cfg=device.load(receipt)
    if receipt.get('vault')!=vault:
        return 'idle'
    if result=='queued' and clock()-stamp<15:
        return 'pending'
    data=state(cfg)
    if not data:
        return 'offline'
    boot=hashlib.sha256(data['bootID'].encode('ascii')).hexdigest()
    with closing(sqlite3.connect(path,timeout=.35)) as db:
        with db:
            db.execute('''CREATE TABLE IF NOT EXISTS codex_resume (
                id INTEGER PRIMARY KEY, vault INTEGER, boot TEXT, paused REAL, attempt REAL)''')
            last=db.execute('SELECT boot,paused,attempt FROM codex_resume WHERE id=1 AND vault=?',(vault,)).fetchone()
            if not pristine(data):
                # 同次启动存在操作。手机、按键、定时熄灭和试灯都优先于自动恢复。
                manual=not data['on'] or (action and data['actionID']!=action)
                if manual and clock()-stamp<16:
                    return 'pending'
                paused=stamp if manual else 0
                if last!=(boot,paused,0):
                    db.execute('INSERT OR REPLACE INTO codex_resume VALUES (1,?,?,?,0)',(vault,boot,paused))
                return 'controlled' if manual else 'active'
            if last and last[1]==stamp:
                return 'paused'
            if last and last[0]==boot and (last[2]==0 or clock()-last[2]<18):
                return 'handled'
        if not ready(cfg):
            return 'pending'
        # 确认握手完成后，再读一次当前启动，避免在变更配置、任务结束或用户操作时抢写。
        again=state(cfg)
        if not pristine(again) or again['bootID']!=data['bootID']:
            return 'changed'
        with closing(sqlite3.connect(path.with_name(path.name+'.send'),timeout=.3)) as lock,lock:
            lock.execute('BEGIN IMMEDIATE')
            if current(path,clock())!=row or device.load(receipt)!=cfg or receipt.get('vault')!=vault:
                return 'changed'
            with db:
                db.execute('INSERT OR REPLACE INTO codex_resume VALUES(1,?,?,0,?)',(vault,boot,clock()))
            result=device.send(cfg,phase,receipt=receipt)
            with db:
                live.write(db,phase,receipt['stamp'],result,'codex',vault,receipt.get('action'))
                db.execute('UPDATE codex_resume SET attempt=0 WHERE id=1 AND vault=? AND boot=?',(vault,boot))
            return 'restored'


def watcher(path=DB):
    with closing(sqlite3.connect(path.with_suffix('.watch'),timeout=.1)) as lock:
        try:
            lock.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError:
            return
        errors=0
        while True:
            delay=POLL
            try:
                status=poll(path)
                errors=0
                if status=='idle':
                    lock.commit()
                    # 任务在释放独占锁的同一时刻开始时，不能漏掉它。
                    if not current(path,time.time()):
                        return
                    try:
                        lock.execute('BEGIN IMMEDIATE')
                    except sqlite3.OperationalError:
                        return
                    # 当前观测与本机凭据不再匹配时停止。
                    check={}
                    device.load(check)
                    if (current(path,time.time()) or (None,)*5)[3]!=check.get('vault'):
                        return
                    continue
                if status in ('restored','pending'):
                    delay=2
            except Exception as exc:
                if str(exc) in ('http_401','http_403','http_404','missing','wrong_device'):
                    return
                errors+=1
                if errors>=6:
                    return
                delay=60 if str(exc)=='http_429' else min(60,5*2**(errors-1))
            time.sleep(delay)


def ensure(path=DB):
    if not current(path,time.time()):
        return
    with closing(sqlite3.connect(path.with_suffix('.watch'),timeout=.02)) as lock:
        try:
            lock.execute('BEGIN IMMEDIATE')
        except sqlite3.OperationalError:
            return
    subprocess.Popen([sys.executable,'-I','-B',str(HERE/'resume.py'),'--watch'],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        close_fds=True,creationflags=subprocess.CREATE_NO_WINDOW,cwd=str(HERE))


if __name__=='__main__':
    if sys.argv[1:]==['--watch']:
        watcher()
    elif sys.argv[1:]==['--ensure']:
        ensure()
    elif sys.argv[1:]==['--once']:
        print(poll(DB))
