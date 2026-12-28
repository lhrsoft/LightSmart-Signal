"""Windows 配置窗口的单次请求。只通过标准输入接收 Key，标准输出仅包含状态。"""
import ctypes as c
from contextlib import closing
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import device
import live

RECEIPT = device.STATE / 'setup.json'
EVENTS = {'userPromptSubmit', 'postToolUse', 'preModelRequest',
          'stop', 'interrupt', 'sessionEnd'}
PROBLEMS = {'missing', 'vault_error', 'bad_key', 'bad_state', 'wrong_device', 'unsupported',
            'offline', 'pending', 'not_applied', 'receipt_error', 'region_mismatch', 'choose_device', 'full', 'not_joined', 'trial_ended', 'ring_sync'}


def desktop_exe():
    # 桌面快捷方式往往不继承 Codex 的 PATH。优先通过 Windows 的包注册表定位。
    family = 'OpenAI.Codex_2p2nqsd0c76g0'
    kernel = c.WinDLL('kernel32')
    n, size = w.DWORD(), w.DWORD()
    packages = kernel.GetPackagesByPackageFamily
    packages.argtypes = (w.LPCWSTR, c.POINTER(w.DWORD), c.POINTER(w.LPWSTR),
                         c.POINTER(w.DWORD), w.LPWSTR)
    location = kernel.GetPackagePathByFullName
    location.argtypes = (w.LPCWSTR, c.POINTER(w.DWORD), w.LPWSTR)
    if packages(family, c.byref(n), None, c.byref(size), None) == 122:
        names, buf = (w.LPWSTR * n.value)(), c.create_unicode_buffer(size.value)
        if packages(family, c.byref(n), names, c.byref(size), buf) == 0:
            for full_name in names:
                length = w.DWORD()
                if full_name and location(full_name, c.byref(length), None) == 122:
                    path = c.create_unicode_buffer(length.value)
                    if location(full_name, c.byref(length), path) == 0:
                        exe = Path(path.value) / 'app' / 'resources' / 'codex.exe'
                        if exe.is_file():
                            return exe
    # 仅接受 WindowsApps 中匹配同一发行者的桌面安装，禁止执行工作目录里的程序。
    exe = Path(shutil.which('codex.exe') or '').resolve()
    if (exe.is_file() and len(exe.parts) >= 7
            and exe.parents[3] == (Path(os.environ['ProgramFiles']) / 'WindowsApps').resolve()
            and re.fullmatch(r'OpenAI\.Codex_[0-9.]+_(x64|arm64)__2p2nqsd0c76g0', exe.parts[-4])
            and exe.parts[-3:] == ('app', 'resources', 'codex.exe')):
        return exe
    raise FileNotFoundError


def counts(reply, details=None, scope=None):
    # 用户级定义为全局生效的依据。其他插件、工作区命令或同名事件不计入。
    entry, = reply['data']
    if entry['errors']:
        return -1, -1
    target = ROOT / '__main__.py'
    matched = {}
    for h in entry['hooks']:
        if h.get('source') != 'user' or h.get('handlerType') != 'command':
            continue
        if h.get('eventName') not in EVENTS or h.get('matcher') not in (None, '', '*'):
            continue
        try:
            args = shlex.split(h['command'].replace('\\', '/'))
        except ValueError:
            continue
        if len(args)!=5 or args[-1]!='--hook' or Path(args[-2])!=target or args[1:3]!=['-I','-B'] or Path(args[0])!=ROOT/'runtime'/'python.exe':
            continue
        if h['eventName'] in matched:
            return -1, -1
        matched[h['eventName']] = h
    if details is not None:
        for event in EVENTS:
            h=matched.get(event)
            details[event]=('missing' if h is None else 'disabled' if not h['enabled'] else
                            'trusted' if h['trustStatus']=='trusted' else
                            'review' if h['trustStatus']=='untrusted' else 'changed')
    if scope is not None:
        # 只有用户配置恰好是本地安装的六个事件，才可展示整组审核的入口。
        scope['onlySignal'] = (set(matched) == EVENTS
                               and sum(h.get('source') == 'user' for h in entry['hooks']) == len(EVENTS)
                               and all(h['trustStatus'] in ('trusted','untrusted') for h in matched.values()))
    return (sum(h['trustStatus'] == 'trusted' and h['enabled'] is True for h in matched.values()),
            sum(h['enabled'] is True for h in matched.values()))


def check_trust(details, scope):
    # 独立的 stdio 服务只接收初始化和 hooks/list，不打开会话，不修改信任。
    with subprocess.Popen(
        [str(desktop_exe()), 'app-server', '--stdio'], cwd=ROOT,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as server:
        timer = threading.Timer(18, server.kill)
        timer.start()
        try:
            def send(packet):
                server.stdin.write(json.dumps(packet).encode('ascii') + b'\n')
                server.stdin.flush()

            def receive(i):
                for line in server.stdout:
                    packet = json.loads(line)
                    if packet.get('id') == i and 'method' not in packet:
                        return packet['result']
                raise EOFError

            send({'id': 1, 'method': 'initialize', 'params': {
                'clientInfo': {'name': 'lightsmart_hook_check', 'version': '1.0.0'}
            }})
            receive(1)
            send({'method': 'initialized'})
            send({'id': 2, 'method': 'hooks/list', 'params': {'cwds': [str(ROOT)]}})
            return counts(receive(2),details,scope)
        finally:
            timer.cancel()
            server.stdin.close()
            try:
                server.wait(timeout=2)
            except subprocess.TimeoutExpired:
                server.kill()


def written():
    # 用同一凭据的 Windows 写入时间关联回执。磁盘不保存设备 ID、Key 或其摘要。
    ptr = c.POINTER(device.Credential)()
    if not device.adv.CredReadW(device.TARGET, 1, 0, c.byref(ptr)):
        raise device.Problem('vault_error')
    try:
        stamp = ptr.contents.written
        return (stamp.dwHighDateTime << 32) | stamp.dwLowDateTime
    finally:
        device.adv.CredFree(ptr)


def tested():
    try:
        record = json.loads(RECEIPT.read_bytes())
        if record.get('stored') is not True or record.get('result') != 'device_applied':
            return False
        stamp = written()
        if 'written' in record:
            return record['written'] == stamp
        # 兼容旧版窗口记录的秒级时间，凭据更新后的旧回执无效。
        return stamp // 10000000 - 11644473600 <= int(record['time'])
    except Exception:
        return False


def remember():
    pending = RECEIPT.with_suffix('.' + os.urandom(8).hex() + '.tmp')
    try:
        record = dict(stored=True, result='device_applied', time=int(time.time()), written=written())
        pending.write_text(json.dumps(record), encoding='ascii')
        pending.replace(RECEIPT)
    except Exception:
        # 灯板已经确认。可选回执写入失败不会撤销有效配置。
        try:
            pending.unlink(missing_ok=True)
        except OSError:
            pass


def record_trial(path, state, stamp=None, action=None):
    # 只记录设备已确认的灯效。只保存新配置时清除旧灯的去重记录，保留所有会话。
    if not path.is_file() and state is None:
        return
    try:
        with closing(sqlite3.connect(path, timeout=4)) as db, db:
            if state is None:
                db.execute('DELETE FROM light WHERE id=1')
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_receipt'").fetchone():
                    db.execute('DELETE FROM live_receipt')
            else:
                live.write(db, state, stamp or time.time(), 'device_applied', 'test', written(), action)
    except (sqlite3.Error, device.Problem):
        # 活动缓存可选，不能因为它暂时不可写就让用户重复发送通知。
        pass


def saved():
    try:
        return device.load(allow_ring=True)
    except device.Problem as e:
        if str(e) != 'missing':
            raise
        return None
    except Exception:
        raise device.Problem('vault_error') from None


def credentials(values, old):
    region = values.get('region')
    if values.get('useSaved') is True:
        if not old:
            raise device.Problem('missing')
        if region != old[0]:
            raise device.Problem('region_mismatch')
        return old[:2]
    key = values.get('key')
    if values.get('useSaved', False) is not False or not isinstance(key, str):
        raise device.Problem('bad_key')
    key = key.strip()
    device.check_key(region, key)
    return region, key


def describe(cfg, out, verified):
    region, key, identifier = device.valid(*cfg)[:3]
    if len(cfg)==5:out['singleId']=cfg[4]
    else:out.pop('singleId',None)
    if len(cfg)>=4:out['ring']=True
    else:out.pop('ring',None)
    out.update(stored=True, region=region, tested=verified, savedId=identifier,
               maskedKey=key[:10] + '********' + key[-4:])
    stamp = written()
    detail = device.question_preview(stamp)
    out.update(previewRevision=str(stamp), questionPreview=detail, shareTasks=len(cfg)>=4 and detail)


def preview_mode(cfg, values, out):
    # 只改本机提醒偏好。这里不试灯、不发送通知，也不重写 Windows 凭据。
    mode = values.get('state')
    if mode not in ('generic','question') or (cfg and len(cfg)>=4 and
            values.get('shareTasks',mode=='question') is not (mode=='question')):
        raise device.Problem('bad_state')
    if (not cfg or values.get('deviceId') != cfg[2] or values.get('region') != cfg[0]
            or values.get('singleId','') != (cfg[4] if len(cfg)==5 else '')
            or values.get('previewRevision') != out['previewRevision'] or saved() != cfg):
        raise device.Problem('wrong_device')
    stamp = written()
    if str(stamp) != out['previewRevision']:
        raise device.Problem('vault_error')
    path = device.STATE/'choice-preview.json'
    temp = path.with_name('preview-'+uuid.uuid4().hex+'.tmp')
    try:
        temp.write_text(json.dumps(dict(revision=str(stamp),mode=mode)),encoding='ascii')
        temp.replace(path)
        if (saved() != cfg or written()!=stamp or device.question_preview(stamp)!=(mode=='question')):
            raise device.Problem('vault_error')
    finally:
        temp.unlink(missing_ok=True)
    if len(cfg)>=4 and mode=='generic':
        import ring_client as ring
        if (ring.DATA/'tasks.sqlite').is_file():
            with closing(ring.database()) as db, db:
                db.execute('DELETE FROM task_cards')
                db.execute('UPDATE local_ring SET sent=NULL WHERE enabled=1')
    out.update(result='ok',questionPreview=mode=='question',shareTasks=len(cfg)>=4 and mode=='question')


def persist(cfg, old):
    # 核验期间若其他窗口已更换配置，不覆盖它或把回执记到另一份凭据上。
    if saved() != old:
        raise device.Problem('vault_error')
    if old == cfg:
        return
    try:
        device.save(cfg)
    except Exception:
        if old and saved() == cfg:
            device.save(old)
        raise device.Problem('vault_error') from None


def configure(action, values, old, out):
    state = values.get('state', 'working')
    if action != 'save' and (not isinstance(state, str) or state not in device.STATES):
        raise device.Problem('bad_state')
    if action in ('connect', 'save'):
        region, key = credentials(values, old)
        identifier = values.get('deviceId')
    else:
        if not old:
            raise device.Problem('missing')
        if len(old)!=3:
            raise device.Problem('wrong_device')
        region, key, identifier = old
        if values.get('deviceId', identifier) != identifier:
            raise device.Problem('wrong_device')
    lights = device.discover(region, key, check_server=False)
    cfg, lamp = device.identify(region, key, identifier, lights)
    if action == 'save':
        if values.get('selection') != device.selection(lights) or values.get('ring') is not (len(cfg)==4):
            raise device.Problem('choose_device')
        other=values.get('singleId','')
        if other!='':
            single,second=device.identify(region,key,other,lights)
            if len(cfg)!=4 or len(single)!=3:
                raise device.Problem('wrong_device')
            if second['state']!='ready':
                raise device.Problem(second['state'])
            cfg=device.valid(*cfg,other)
    elif action == 'connect' or device.needs_choice(cfg, lights):
        raise device.Problem('choose_device')
    if lamp['state'] != 'ready':
        raise device.Problem(lamp['state'])
    if len(cfg)>=4 and action!='save':
        raise device.Problem('wrong_device')
    if action == 'save':
        if len(cfg)>=4:
            import ring_desktop
            plan=ring_desktop.read_plan(cfg)[0]
        persist(cfg, old)
        device.remember_choice(cfg, lights)
        if len(cfg)>=4 or old and len(old)>=4:
            import ring_desktop
            ring_desktop.switch(old,cfg,plan if len(cfg)>=4 else None)
        describe(cfg, out, old == cfg and out['tested'])
        if old != cfg:
            record_trial(device.STATE / 'activity.sqlite', None)
        return 'saved'
    notify = values.get('notify', True) is True
    if notify and not lamp['phone']:
        out['phone'] = 'not_supported'
    elif notify and not device.supports_phone(region):
        out['phone'] = 'not_enabled'
    can_notify = notify and out['phone'] == 'not_requested'
    receipt = {}
    if device.send(cfg, state, wait=True, trial=out, notify=can_notify, receipt=receipt) != 'device_applied':
        return 'queued'
    persist(cfg, old)
    describe(cfg, out, True)
    record_trial(device.STATE / 'activity.sqlite', state, receipt['stamp'],receipt['action'])
    remember()
    return 'device_applied'


def trial_single(cfg, state, out):
    # 两台独立发送、独立回执，试灯不重复发手机通知。
    try:
        receipt={}
        out['singleResult']=device.send(device.single_config(cfg),state,wait=True,receipt=receipt,confirmation_seconds=3)
        if out['singleResult']=='device_applied':
            record_trial(device.STATE / 'activity.sqlite',state,receipt['stamp'],receipt['action'])
    except device.Problem as e:
        out['singleResult']=str(e) if str(e) in PROBLEMS else 'network'
    except Exception:
        out['singleResult']='network'


def run(action, values):
    out = dict(stored=False, region='', tested=False, result='idle', trusted=-1, enabled=-1,
               maskedKey='', savedId='', phone='not_requested')
    try:
        old = saved()
        if old:
            describe(old, out, tested())
        if action == 'preview_mode':
            preview_mode(old, values, out)
        elif action == 'discover':
            out['lights'] = device.discover(*credentials(values, old))
            out['selection'] = device.selection(out['lights'])
            out['choose'] = bool(old and values.get('useSaved') and device.needs_choice(old, out['lights']))
            out['result'] = 'ok'
        elif action in ('pause','join','trial','resume_tasks'):
            if (not old or len(old)<4 or old[2]!=values.get('deviceId')
                    or (old[4] if len(old)==5 else '')!=values.get('singleId','')
                    or old[0]!=values.get('region') or saved()!=old):
                raise device.Problem('wrong_device')
            import ring_desktop
            if action in ('trial','resume_tasks'):
                state=values.get('state')
                if action=='trial' and (not isinstance(state,str) or state not in device.STATES):
                    raise device.Problem('bad_state')
                worker=None
                if action=='trial' and len(old)==5:
                    worker=threading.Thread(target=trial_single,args=(old,state,out))
                    worker.start()
                try:
                    result=ring_desktop.trial(old,'resume' if action=='resume_tasks' else state)
                finally:
                    if worker:worker.join()
                if isinstance(result,dict):
                    left=int((result['until']-time.monotonic())*1000)
                    out.update(trialSlot=result['slot'],trialMs=max(0,left),reported=result['reported'],
                               result='trial' if left>0 else 'trial_ended')
                else:
                    out['trialSlot']=result
                    out['result']='resumed' if action=='resume_tasks' else 'submitted' if result else 'occupied'
            else:
                if action == 'join':
                    device.authorize(old)
                out['result']=ring_desktop.toggle(old,action=='join')
        elif action in ('test', 'connect', 'save'):
            out['result'] = configure(action, values, old, out)
        elif action not in ('status', 'trust'):
            raise device.Problem('bad_key')
    except device.Problem as exc:
        code = str(exc)
        out['result'] = code if code in PROBLEMS or re.fullmatch(r'http_[0-9]{3}', code) else 'network'
    except Exception:
        out['result'] = 'network'
    if action == 'trust':
        try:
            out['events']={}
            out['trusted'], out['enabled'] = check_trust(out['events'], out)
        except Exception:
            pass
    return out


if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) == 2 else ''
    try:
        values = json.loads(sys.stdin.buffer.readline(4096))
        if not isinstance(values, dict):
            raise ValueError
    except Exception:
        action, values = '', {}
    print(json.dumps(run(action, values), ensure_ascii=True, separators=(',', ':')))
