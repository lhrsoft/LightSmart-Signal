"""Ring24 desktop adapter. Watching a plan is read-only. Only user actions select AI display."""
from contextlib import closing
from datetime import datetime
import json
import sqlite3
import sys
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import device
import ring_client as ring


def settings(cfg):
    if len(cfg)<4 or cfg[3]!='LS-SG02':
        raise device.Problem('wrong_device')
    return ring.Settings(cfg[0],cfg[2],cfg[1])


def clock_minutes(zone, stamp):
    # 嵌入式 Python 通常不带 IANA 数据，使用 Windows 自带的 ICU 计算夏令时。
    try:
        dt = datetime.fromtimestamp(stamp, ZoneInfo(zone))
        return dt.hour * 60 + dt.minute
    except ZoneInfoNotFoundError:
        if zone in ('UTC', 'Etc/UTC', 'Asia/Shanghai'):
            return (int(stamp // 60) + (480 if zone == 'Asia/Shanghai' else 0)) % 1440
    import ctypes as c
    try:
        icu = c.CDLL('icu.dll', winmode=0x800)
        ptr, num, err = c.c_void_p, c.c_int32, c.c_int32()
        icu.ucal_open.argtypes = (c.c_wchar_p, num, c.c_char_p, num, c.POINTER(num))
        icu.ucal_open.restype = ptr
        icu.ucal_close.argtypes = (ptr,)
        icu.ucal_setMillis.argtypes = (ptr, c.c_double, c.POINTER(num))
        icu.ucal_get.argtypes = (ptr, num, c.POINTER(num))
        icu.ucal_getTimeZoneID.argtypes = (ptr, c.c_wchar_p, num, c.POINTER(num))
        cal = icu.ucal_open(zone, -1, b'en_US', 1, c.byref(err))
        if not cal:
            return -1
        try:
            name = c.create_unicode_buffer(100)
            icu.ucal_getTimeZoneID(cal, name, len(name), c.byref(err))
            if err.value > 0 or name.value == 'Etc/Unknown':
                return -1
            icu.ucal_setMillis(cal, stamp * 1000, c.byref(err))
            hour, minute = (icu.ucal_get(cal, field, c.byref(err)) for field in (11, 12))
            return hour * 60 + minute if err.value <= 0 else -1
        finally:
            icu.ucal_close(cal)
    except (AttributeError, OSError):
        return -1


def read_plan(cfg, now=None, *, revision=None):
    s=settings(cfg)
    path=ring.ROUTE.format(s.device)
    if revision and device.question_preview(revision) and ring.cards.supported(s.region):
        path+='?details=1'
    plan=device.api(s.region,s.key,path,timeout=4)
    n=ring.membership(plan)
    parts=plan.get('ranges')
    slots=plan['slots']
    if type(plan.get('online'))!=bool or not isinstance(parts,list) or len(parts)!=n:
        raise ValueError
    covered=set()
    for part in parts:
        part=ring.assigned_range(dict(plan,range=part))
        region=set(range(part['start']-1,part['start']+part['count']-1))
        if covered & region or part['mode']!=parts[0]['mode']:raise ValueError
        covered.update(region)
    if any(ch!='0' and i not in covered for i,ch in enumerate(slots)):raise ValueError
    d=plan.get('display',{'mode':'tasks','rgb':0x298bff,'brightness':60,'speed':3})
    if not isinstance(d,dict) or d.get('mode') not in ('tasks','steady','breathe','chase','comet','rainbow','off','clock',
                                                           'cycle','wave','duo','reverseRainbow'):
        raise ValueError
    for key,limit in [('brightness',100),('speed',5),('rgb',0xffffff)]:
        if type(d.get(key))!=int or not 1<=d[key]<=limit:raise ValueError
    mask=d.get('mask', 0xffffff)
    if type(mask)!=int or not 1<=mask<=0xffffff or ('mask' in d and d['mode'] not in ('steady','breathe')):
        raise ValueError
    minute=-1
    zone=''
    if d['mode']=='clock':
        zone=d.get('timeZone')
        if not isinstance(zone,str) or len(zone)>64:raise ValueError
        minute=clock_minutes(zone, time.time() if now is None else now)
    result=dict(result='plan',source='ring',online='ready' if plan['online'] else 'offline',
                hosts=n,slots=slots,mode=d['mode'],canDisplay='display' in plan,color=f"{d['rgb']:06X}",
                level=d['brightness'],speed=d['speed'],minute=minute,mask=mask)
    if revision and device.question_preview(revision) and 'taskDetails' in plan and type(plan.get('taskDetailsVersion')) is int and plan['taskDetailsVersion']==1:
        result['taskDetailsVersion']=1
        result['taskDetails']=ring.cards.listing(plan,True,local_refs(cfg,now))
    return result,parts


def show_tasks(db,cfg,request):
    try:
        reply=ring.deliver(db,settings(cfg),time.time(),task_display=request)
    except ring.SourceLimit:
        raise device.Problem('full') from None
    except ring.RateLimit:
        raise device.Problem('http_429') from None
    if not reply:
        raise device.Problem('not_joined')
    if 'trialFrame' not in reply:return reply['trialSlot']
    return wait_trial(cfg,reply['trialFrame'],reply['part'])


def wait_trial(cfg,frame,part):
    # 只轮询本次试灯的帧号，绝不补发 POST。先等实际下发，再看下一次设备上报。
    s=settings(cfg)
    end=time.monotonic()+8
    sent=None
    for _ in range(13):
        if time.monotonic()>=end:break
        time.sleep(.55)
        if device.load(allow_ring=True)!=cfg:raise device.Problem('wrong_device')
        start=time.monotonic()
        try:
            plan=device.api(s.region,s.key,ring.ROUTE.format(s.device),timeout=1.6)
        except device.Problem as exc:
            if str(exc)=='http_422':continue
            raise
        ring.membership(plan)
        if plan.get('online') is not True:raise device.Problem('offline')
        if part not in plan['ranges'] or plan.get('display',{}).get('mode')!='tasks':
            raise device.Problem('trial_ended')
        item=next((t for t in plan.get('trials',[]) if t.get('frame')==frame),None)
        if not item:raise device.Problem('trial_ended')
        slot,ms=item.get('slot'),item.get('remainingMs')
        if (type(slot)!=int or not part['start']<=slot<part['start']+part['count']
                or plan['slots'][slot-1]!='0' or type(ms)!=int or not 0<ms<=8000
                or type(item.get('reported'))!=bool or type(item.get('sent'))!=bool):
            raise device.Problem('receipt_error')
        if item['sent']:
            sent=dict(slot=slot,until=start+ms/1000,reported=item['reported'])
            if item['reported']:return sent
            end=min(end,start+1.4)
    if sent:return sent
    raise device.Problem('not_applied')


def trial(cfg,state):
    if state not in (*ring.STATES,'resume'):
        raise device.Problem('bad_state')
    if device.load(allow_ring=True)!=cfg:
        raise device.Problem('wrong_device')
    with closing(ring.database()) as db:
        slot=show_tasks(db,cfg,state)
        ring.ensure_worker()
        return slot


def connect(db,cfg,plan):
    ring.configure(db,ring.target(settings(cfg)))
    # 仅在用户点击连接时切换显示，定时续租、启动及查看页面都保持手机选择。
    if plan['canDisplay']:
        show_tasks(db,cfg,'resume')
    ring.ensure_worker()


def toggle(cfg,enabled):
    s=settings(cfg)
    if enabled:plan=read_plan(cfg)[0]
    if device.load(allow_ring=True)!=cfg:raise device.Problem('wrong_device')
    with closing(ring.database()) as db:
        if enabled:
            connect(db,cfg,plan)
            return 'joining'
        row=db.execute('SELECT lamp FROM local_ring').fetchone()
        if not row or row[0]!=ring.target(s):raise device.Problem('wrong_device')
        return 'paused' if ring.disconnect(db,s,time.time()) else 'releasing'


def switch(old,cfg,plan):
    if device.load(allow_ring=True)!=cfg:raise device.Problem('wrong_device')
    with closing(ring.database()) as db:
        if old and len(old)>=4 and (len(cfg)==3 or old[:3:2]!=cfg[:3:2]):
            ring.disconnect(db,settings(old),time.time())
        if len(cfg)>=4:
            # 仅增减 01 时复用已有租约和回执，避免旧后台与新窗口同时提交恢复命令。
            current=db.execute('SELECT lamp,enabled FROM local_ring').fetchone()
            if (old and len(old)>=4 and old[:4]==cfg[:4] and plan.get('mode')=='tasks'
                    and current==(ring.target(settings(cfg)),1)):
                ring.ensure_worker()
            else:
                connect(db,cfg,plan)


def handle(cfg,event,*,on_choice=None):
    if not ring.relevant(event):return
    with closing(ring.database()) as db:
        local=db.execute('SELECT lamp FROM local_ring WHERE enabled=1').fetchone()
        if local!=(ring.target(settings(cfg)),):return
        change=ring.accept(db,event,time.time())
        if change:
            # 问题和回答不能只等下一轮心跳，快速回复可能把中间状态合并掉。
            try:
                if change=='choice':
                    if on_choice:
                        on_choice()
                    ring.deliver(db,settings(cfg),time.time())
            finally:
                ring.ensure_worker()
        if len(cfg)==5:
            # 仅对当前配对的双灯提供已结束的主轮摘要，不能把另一盏灯的记录带入单灯。
            rows=db.execute("""SELECT t.phase,t.stamp,t.session,t.turn FROM tasks t
                JOIN local_ring r USING(lamp) WHERE r.enabled=1 AND t.lamp=?
                AND t.phase IN ('done','interrupted') AND t.stamp>=?""",
                (local[0],time.time()-ring.events.MAX_AGE))
            return [(state,stamp,bytes.fromhex(s),bytes.fromhex(t),stamp) for state,stamp,s,t in rows]


def allocation(cfg,parts,now=None):
    result=dict(joined=False,allocation='paused')
    path=ring.DATA/'tasks.sqlite'
    if not path.is_file():return result
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.35)) as db:
        row=db.execute('SELECT ack,enabled FROM local_ring WHERE lamp=?',(ring.target(settings(cfg)),)).fetchone()
    if not row:return result
    ack=json.loads(row[0]) if row[0] else {}
    if not row[1]:
        if ack.get('error')=='full':result['allocation']='full'
        return result
    if not ring.worker_running():return dict(joined=False,allocation='stopped')
    if ack.get('error')=='rate':return dict(joined=True,allocation='rate')
    stamp=time.time() if now is None else now
    part=ack.get('range')
    if (part not in parts or len(parts)!=ack.get('activeSources')
            or not 0<=stamp-ack.get('at',0)<90):
        return dict(joined=True,allocation='pending')
    return dict(joined=True,allocation='active',first=part['start'],count=part['count'],
                overflow=ack.get('overflow',0))


def local_refs(cfg, now=None):
    path=ring.DATA/'tasks.sqlite'
    if not path.is_file():return set()
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=.35)) as db:
            row=db.execute('SELECT ack FROM local_ring WHERE lamp=? AND enabled=1',
                           (ring.target(settings(cfg)),)).fetchone()
        ack=json.loads(row[0]) if row and row[0] else {}
        if 0 <= (time.time() if now is None else now)-ack.get('at',0) < 90:
            return set(ack.get('refs',[]))
    except (sqlite3.Error,ValueError,TypeError):
        pass
    return set()


def observe(cfg, revision):
    next_poll=0
    failures=0
    previous=None
    for line in sys.stdin.buffer:
        if line.strip()!=b'poll':return
        meta={}
        if device.load(meta,allow_ring=True)!=cfg or meta['vault']!=revision:
            print('{"result":"changed"}',flush=True)
            return
        preference=device.question_preview(revision)
        if previous!=preference:
            next_poll=0
            previous=preference
        if time.monotonic()>=next_poll:
            try:
                view,parts=read_plan(cfg,revision=revision)
                if device.load(meta,allow_ring=True)!=cfg or meta['vault']!=revision:
                    print('{"result":"changed"}',flush=True)
                    return
                view.update(allocation(cfg,parts))
                failures=0
            except Exception as exc:
                status=str(exc) if isinstance(exc,device.Problem) else ''
                reason=('syncing' if status in ('http_409','http_422') else
                        'auth' if status in ('http_401','http_403') else
                        'limited' if status=='http_429' else 'server' if status.startswith('http_5') else 'unavailable')
                view=dict(result=reason,source='ring')
                failures=min(4,failures+1)
            delay=1 if view['result']=='syncing' and failures<=3 else min(30,3*2**failures)
            next_poll=time.monotonic()+delay
        print(json.dumps(view,ensure_ascii=True),flush=True)
