"""状态灯的最近一次输出及窗口只读订阅。进程随窗口的标准输入管道关闭。"""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import device

ACTION = re.compile('[0-9a-f]{32}')
EMPTY = dict(phase='', source='', stamp=0, result='idle', action='')


def write(db, phase, stamp, result, source, vault, action=None):
    # 保持原去重表兼容。单条元数据与其在同一事务写入，避免试灯的迟到回执覆盖新灯色。
    db.execute('CREATE TABLE IF NOT EXISTS light (id INTEGER PRIMARY KEY, phase TEXT, stamp REAL, result TEXT)')
    db.execute('''CREATE TABLE IF NOT EXISTS live_receipt
                  (id INTEGER PRIMARY KEY, stamp REAL, source TEXT, vault INTEGER, action TEXT)''')
    if not db.execute('''INSERT INTO light VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET
            phase=excluded.phase,stamp=excluded.stamp,result=excluded.result WHERE excluded.stamp>=light.stamp''',
            (phase, stamp, result)).rowcount:
        return
    db.execute('INSERT OR REPLACE INTO live_receipt VALUES(1,?,?,?,?)',
               (stamp, source, vault, action if result in ('queued','device_applied') else None))


def snapshot(path, vault):
    if not path.is_file():
        return EMPTY.copy()
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=.12)) as db:
        db.execute('BEGIN')
        tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        row = db.execute('SELECT phase,stamp,result FROM light WHERE id=1').fetchone() if 'light' in tables else None
        if not row or row[0] not in device.STATES:
            return EMPTY.copy()
        phase, stamp, result = row
        meta = db.execute('SELECT source,vault,action FROM live_receipt WHERE id=1 AND stamp=?',
                          (stamp,)).fetchone() if 'live_receipt' in tables else None
    # 旧版发送记录无法证明来自哪盏灯，不挪用为当前灯的回执。
    if not meta:
        return EMPTY.copy()
    source, written, action = meta
    if written != vault or source not in ('codex', 'test'):
        return EMPTY.copy()
    return dict(phase=phase, source=source, stamp=stamp, result=result, action=action or '')


def check_action(cfg, action):
    if not isinstance(action, str) or not ACTION.fullmatch(action):
        raise device.Problem('receipt_error')
    region, key, identifier = cfg
    reply = device.api(region, key, 'actions/' + action, timeout=2)
    if reply.get('deviceID') != identifier or reply.get('actionID') != action:
        raise device.Problem('receipt_error')
    result = reply.get('status')
    return result if result in ('queued', 'device_applied') else 'not_applied'


def actual(cfg):
    region, key, identifier = cfg
    try:
        data = device.api(region,key,'devices/'+identifier+'/signal-state',timeout=3)
    except device.Problem as exc:
        if str(exc) != 'http_404':
            raise
        return dict(online=device.identify(*cfg)[1]['state'], legacy=True)
    if data.get('version') != 1 or type(data.get('online')) is not bool:
        raise device.Problem('receipt_error')
    if not data['online']:
        return dict(online='offline')
    on, rgb, mode = data.get('on'),data.get('rgb'),data.get('effect')
    if type(on) is not bool or type(rgb) is not int or not 0 <= rgb <= 0xffffff or on != bool(rgb):
        return dict(online='ready', unknown=True)
    if mode not in ('steady','breathe','legacy'):
        return dict(online='ready', unknown=True)
    return dict(online='ready', rgb=rgb, effect=mode, action=data.get('actionID'),
                reported=data.get('source')=='device')


def render(row, result, remote):
    view = dict(phase=row['phase'],source=row['source'],stamp=row['stamp'],
                result=result,online=remote['online'])
    if 'rgb' not in remote:
        if remote.get('unknown') and result!='queued':
            view.update(phase='',source='device',result='unknown')
        return view
    same = bool(row['action']) and row['action']==remote['action']
    # 等待回执时，先给出正在同步的状态，不把上一帧当成本次执行的结果。
    if not same and result=='queued' and time.time()-row['stamp'] < 16:
        return view
    rgb = remote['rgb']
    mode = remote['effect']
    if not rgb:
        view.update(phase='',source='device',result='off')
        return view
    channels = rgb>>16, (rgb>>8)&255, rgb&255
    peak = max(channels)
    color = ''.join(f'{round(c*255/peak):02X}' for c in channels)
    if same and row['phase'] in device.STATES:
        original, style = device.STATES[row['phase']]
        same = style==mode and all(abs(round(x*.6)-y)<=1 for x,y in zip(bytes.fromhex(original),channels))
    if not same:
        view.update(phase='',source='device')
    view.update(result='device_applied',color=color,level=max(1,round(peak*100/255)),
                effect='breathe' if mode=='breathe' else 'steady',reported=remote['reported'])
    return view


def probe(vault, action=None):
    meta = {}
    cfg = device.load(meta)
    if vault != meta['vault']:
        return 'changed' if action is not None else dict(online='changed')
    if action is not None:
        return check_action(cfg, action)
    return actual(cfg)


class Monitor:
    """网络回读放在后台，旧指令的结果不能覆盖后来收到的新颜色。"""
    def __init__(self, pool, path, vault):
        self.pool, self.path, self.vault = pool, path, vault
        self.current = self.receipt = self.health = None
        self.next_health = self.next_check = 0
        self.remote = dict(online='unknown')
        self.result = 'idle'

    def poll(self):
        now = time.monotonic()
        row = snapshot(self.path, self.vault)
        if row != self.current:
            self.current = row
            self.result = row['result']
            self.tries = 0
            self.next_check = now + 1.5
            self.next_health = now
            self.remote = dict(online='unknown')
            if self.result == 'queued' and not row['action']:
                self.result = 'unconfirmed'
        if self.health and self.health.done():
            delay = 2
            try:
                state = self.health.result()
                if state.get('legacy'):
                    delay = 30
            except device.Problem as exc:
                state = dict(online='changed' if str(exc) == 'missing' else (
                    'unavailable' if str(exc) in ('wrong_device','http_401','http_403') else 'unknown'))
                delay = 60 if str(exc)=='http_429' else 6
            except Exception:
                state = dict(online='unknown')
                delay = 5
            self.health = None
            if self.requested == row:
                self.remote = state
                self.next_health = now + delay
                if row['action'] and state.get('action')==row['action']:
                    self.result = 'device_applied'
        if self.health is None and now >= self.next_health:
            self.requested = row
            self.health = self.pool.submit(probe, self.vault)
        if self.receipt and self.receipt.done():
            if self.pending == row and self.result=='queued':
                try:
                    self.result = self.receipt.result()
                except device.Problem as exc:
                    self.result = 'unconfirmed' if str(exc) in ('http_404','http_429','receipt_error') else 'queued'
                except Exception:
                    self.result = 'queued'
                if self.result == 'device_applied' and time.time()-row['stamp'] < 10:
                    self.remote = dict(online='ready')
                    self.next_health = now
                if self.result == 'queued' and (self.tries >= 8 or time.time()-row['stamp'] > 18):
                    self.result = 'unconfirmed'
                self.next_check = now + (1 if self.tries < 4 else 2)
            self.receipt = None
        if self.receipt is None and self.result == 'queued' and now >= self.next_check:
            self.tries += 1
            self.pending = row
            self.receipt = self.pool.submit(probe, self.vault, row['action'])
        # 标准输出只给界面提供显示字段，不带凭据、设备 ID、指令编号或会话详情。
        return render(row,self.result,self.remote)


def serve():
    from concurrent.futures import ThreadPoolExecutor
    expected = json.loads(sys.stdin.buffer.readline(512))
    meta = {}
    cfg = device.load(meta,allow_ring=True)
    if expected.get('previewRevision')!=str(meta['vault']) or (cfg[0],cfg[2],len(cfg)>=4,cfg[4] if len(cfg)==5 else '') != (
            expected.get('region'),expected.get('deviceId'),expected.get('ring') is True,expected.get('singleId') or ''):
        print('{"result":"changed"}', flush=True)
        return
    if len(cfg)>=4:
        import ring_desktop
        return ring_desktop.observe(cfg,meta['vault'])
    del cfg
    with ThreadPoolExecutor(max_workers=2) as pool:
        monitor = Monitor(pool, device.STATE / 'activity.sqlite', meta['vault'])
        for line in sys.stdin.buffer:
            if line.strip() != b'poll':
                return
            try:
                view = monitor.poll()
            except sqlite3.OperationalError as exc:
                view = dict(result='busy' if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY else 'unavailable')
            print(json.dumps(view, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    try:
        serve()
    except Exception:
        pass
