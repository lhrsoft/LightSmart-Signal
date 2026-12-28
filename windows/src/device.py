"""Windows 开放灯配置器。仅操作用户选定的实体开放灯。"""
import ctypes as c
from ctypes import wintypes as w
from http.client import HTTPSConnection
import json
import hashlib
from pathlib import Path
import re
import time
import uuid

ROOT = Path(__file__).resolve().parent
STATE = ROOT.parent / "data"
TARGET = 'LightSmart.Signal.Windows'
HOSTS = {'cn': 'smart.c2345.com', 'us': 'smart-us.c2345.com'}
KEY = re.compile(r'ls_key_[\w-]{43}', re.ASCII)
SIGNAL_ID = re.compile('sg-[0-9a-f]{32}')
STATES = {'working': ('298BFF', 'breathe'), 'waiting': ('FF8600', 'breathe'),
          'done': ('00DA58', 'steady'), 'interrupted': ('FF2828', 'steady')}
TEST_MESSAGES = {'working': '测试通知 · Codex 正在工作',
                 'waiting': '测试通知 · Codex 正在等待你选择',
                 'done': '测试通知 · Codex 已完成工作',
                 'interrupted': '测试通知 · Codex 已中断'}

class Problem(Exception):
    pass

class Credential(c.Structure):
    _fields_ = [('flags', w.DWORD), ('kind', w.DWORD), ('target', w.LPWSTR),
                ('comment', w.LPWSTR), ('written', w.FILETIME), ('size', w.DWORD),
                ('data', c.c_void_p), ('persist', w.DWORD), ('count', w.DWORD),
                ('attrs', c.c_void_p), ('alias', w.LPWSTR), ('user', w.LPWSTR)]

adv = c.WinDLL('Advapi32', use_last_error=True)
adv.CredReadW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(c.POINTER(Credential)))
adv.CredWriteW.argtypes = (c.POINTER(Credential), w.DWORD)
adv.CredFree.argtypes = (c.c_void_p,)
adv.CredFree.restype = None

def check_key(region, key):
    if not isinstance(region, str) or region not in HOSTS or not isinstance(key, str) or not KEY.fullmatch(key):
        raise Problem('bad_key')

def valid(region, key, device, model=None, single=None):
    check_key(region, key)
    if not isinstance(device, str) or not SIGNAL_ID.fullmatch(device):
        raise Problem('wrong_device')
    if model is not None:
        if model!='LS-SG02':
            raise Problem('wrong_device')
        if single is not None:
            if not isinstance(single,str) or not SIGNAL_ID.fullmatch(single) or single==device:
                raise Problem('wrong_device')
            return region,key,device,model,single
        return region, key, device, model
    if single is not None:
        raise Problem('wrong_device')
    return region, key, device


def single_config(cfg):
    # 老凭据为三项或四项。双灯在 Ring 配置最后追加已确认的单灯 ID。
    if len(cfg)==5:
        return (*cfg[:2],cfg[4])
    if len(cfg)!=3:
        raise Problem('wrong_device')
    return cfg


def targets(cfg):
    if len(cfg)==5:
        return cfg[:4],single_config(cfg)
    return (cfg,)

def load(metadata=None, *, allow_ring=False):
    ptr = c.POINTER(Credential)()
    if not adv.CredReadW(TARGET, 1, 0, c.byref(ptr)):
        raise Problem('missing' if c.get_last_error() == 1168 else 'vault_error')
    try:
        obj = ptr.contents
        if metadata is not None:
            metadata['vault'] = (obj.written.dwHighDateTime << 32) | obj.written.dwLowDateTime
        cfg=valid(*json.loads(c.string_at(obj.data, obj.size).decode('utf-16-le')))
        return cfg if allow_ring else single_config(cfg)
    finally:
        adv.CredFree(ptr)

def save(cfg):
    raw = json.dumps(valid(*cfg)).encode('utf-16-le')
    buf = c.create_string_buffer(raw)
    cred = Credential(kind=1, target=TARGET, user='codex', persist=2,
                      size=len(raw), data=c.cast(buf, c.c_void_p))
    try:
        if not adv.CredWriteW(c.byref(cred), 0) or load(allow_ring=True) != cfg:
            raise Problem('vault_error')
    finally:
        c.memset(buf, 0, len(buf))

def api(region, key, path, body=None, timeout=2.0):
    conn = HTTPSConnection(HOSTS[region], timeout=timeout)
    try:
        headers = {'Content-Type':'application/json'}
        if key is not None:
            headers['Authorization'] = 'Bearer ' + key
        conn.request('GET' if body is None else 'POST', '/api/v1/' + path,
                     json.dumps(body).encode() if body is not None else None, headers)
        reply = conn.getresponse()
        if reply.status not in (200, 202):
            raise Problem('http_' + str(reply.status))
        return json.loads(reply.read(262144))
    finally:
        conn.close()

def supports_phone(region):
    # 公开能力接口不发送 Key。推送不可用或无法判断时，只使用灯效通道。
    try:
        server = api(region, None, 'server', timeout=3)
        envs = server.get('phonePushEnvironments')
        return (server.get('phonePush') is True and isinstance(envs, list)
                and any(env in ('production', 'sandbox') for env in envs))
    except Exception:
        return False

def light_name(identifier, name):
    suffix = identifier[-4:].upper()
    name = name.strip() if isinstance(name, str) else ''
    if not name or name == 'Signal ' + suffix or not name.isprintable() or KEY.search(name):
        return '开放灯 ' + suffix
    return name

def discover(region, key, *, check_server=True, timeout=7):
    check_key(region, key)
    lights = []
    for item in api(region, key, 'devices', timeout=timeout)['devices']:
        if (not isinstance(item, dict) or item.get('virtual') is not False
                or item.get('productID') != 'lightsmart.signal.v1'):
            continue
        identifier = item.get('id')
        if not isinstance(identifier, str) or not SIGNAL_ID.fullmatch(identifier):
            continue
        caps = item.get('api') if isinstance(item.get('api'), dict) else {}
        if any(light['id'] == identifier for light in lights):
            raise Problem('wrong_device')
        physical = caps.get('transport') == 'device'
        kinds = caps.get('kinds')
        effects = caps.get('signalEffectVersion')
        messages = caps.get('signalMessageVersion')
        ring=item.get('model')=='LS-SG02'
        if ring or 'ringVersion' in caps or 'taskSlots' in caps:
            supported=(physical and ring and type(caps.get('ringVersion')) is int and caps['ringVersion']==1
                       and type(caps.get('taskSlots')) is int and caps['taskSlots']==24)
            state=('offline' if caps.get('online') is not True else 'pending' if physical and ring and 'ringVersion' not in caps and 'taskSlots' not in caps else 'unsupported' if not supported
                   else 'pending' if caps.get('busy') is not False else 'ready')
            lights.append(dict(id=identifier,name=light_name(identifier,item.get('name')),state=state,
                               phone=False,ring=True))
            continue
        if item.get('model') != 'LS-SG01':
            continue
        supported = (physical and isinstance(kinds, list) and 'color' in kinds
                     and type(effects) is int and effects == 1)
        state = ('unsupported' if not supported else 'offline' if caps.get('online') is not True
                 else 'pending' if caps.get('busy') is not False else 'ready')
        lights.append(dict(id=identifier, name=light_name(identifier, item.get('name')), state=state,
                           phone=supported and type(messages) is int and messages == 1))
    if check_server and any(lamp['phone'] for lamp in lights) and not supports_phone(region):
        for lamp in lights:
            lamp['phone'] = False
    return lights

def selection(lights):
    # 仅记设备集合摘要。在线状态和列表顺序变化不能改变目标。
    members = sorted((x['id'], bool(x.get('ring')), x['name']) for x in lights)
    return hashlib.sha256(json.dumps(members, ensure_ascii=True).encode()).hexdigest()


def remember_choice(cfg, lights):
    meta = {}
    if load(meta, allow_ring=True) != cfg:
        raise Problem('wrong_device')
    tmp = STATE / ('choice-' + uuid.uuid4().hex + '.tmp')
    try:
        tmp.write_text(json.dumps([meta['vault'], selection(lights)]), encoding='ascii')
        tmp.replace(STATE / 'choice.json')
    finally:
        tmp.unlink(missing_ok=True)


def needs_choice(cfg, lights):
    available={(x['id'],bool(x.get('ring'))) for x in lights}
    if any((target[2],len(target)==4) not in available for target in targets(cfg)):
        return True
    if len(lights) == 1:
        return False
    meta = {}
    if load(meta, allow_ring=True) != cfg:
        return True
    try:
        return json.loads((STATE/'choice.json').read_bytes()) != [meta['vault'], selection(lights)]
    except (ValueError, OSError):
        return True


def authorize(cfg):
    # 每次实际发送前复查。旧配置遇到多灯或增减设备须重新确认，不回退到第一盏。
    lights = discover(*cfg[:2], check_server=False, timeout=1.6)
    confirmed=load(allow_ring=True)
    if cfg not in targets(confirmed) and cfg!=confirmed:
        raise Problem('wrong_device')
    if needs_choice(confirmed, lights):
        raise Problem('choose_device')
    lamp = next(x for x in lights if x['id'] == cfg[2])
    if lamp['state'] != 'ready':
        raise Problem(lamp['state'])
    if load(allow_ring=True) != confirmed:
        raise Problem('wrong_device')


def identify(region, key, identifier, lights=None):
    cfg = valid(region, key, identifier)
    if lights is None:
        lights = discover(region, key, check_server=False)
    matches = [lamp for lamp in lights if lamp['id'] == identifier]
    if len(matches) != 1:
        raise Problem('wrong_device')
    return (cfg+('LS-SG02',) if matches[0].get('ring') else cfg), matches[0]

QUESTION_LIMIT = 240


def question_preview(vault):
    # 新连接默认显示题干。已保存的选择只属于原连接，读取异常时保护隐私。
    if type(vault) is not int or vault <= 0:
        return False
    try:
        saved = json.loads((STATE/'choice-preview.json').read_bytes())
    except FileNotFoundError:
        return True
    except (OSError, ValueError, RecursionError):
        return False
    if (not isinstance(saved, dict) or set(saved) != {'revision','mode'}
            or not isinstance(saved['revision'], str) or not re.fullmatch(r'[1-9][0-9]{0,19}',saved['revision'])
            or saved['mode'] not in ('generic','question')):
        return False
    return saved['revision'] != str(vault) or saved['mode'] == 'question'


def choice_limit(region):
    # 旧服务不接收正文。先匿名检查，不能通过重发带正文的请求探测能力。
    try:
        caps = api(region, None, 'server', timeout=2)
        limit = caps.get('signalChoiceQuestionMaxLength')
        if (caps.get('phonePush') is True and type(caps.get('signalChoiceVersion')) is int
                and caps['signalChoiceVersion']==1 and type(limit) is int and limit>0):
            return min(QUESTION_LIMIT, limit)
    except Exception:
        pass
    return 0


def notify_choice(cfg, card, current, preview=None):
    # 仅复核已确认的实体灯。与颜色/任务快照分开发送，任何模式都只请求一次。
    lights = discover(*cfg[:2], check_server=False, timeout=2)
    if needs_choice(cfg, lights):
        return 'choose_device'
    selected = {item[2] for item in targets(cfg)}
    ready = [lamp['id'] for lamp in lights if lamp['id'] in selected and lamp['state'] == 'ready']
    if not ready:
        return 'cancelled'
    limit = choice_limit(cfg[0]) if preview else 0
    if not current():
        return 'cancelled'
    identifier = cfg[2] if cfg[2] in ready else ready[0]
    body = {'eventID':card}
    if limit:
        question = preview(limit)
        if question:
            body['question'] = question
    reply = api(*cfg[:2], 'devices/'+identifier+'/signal-choice', body, timeout=5)
    status = reply.get('channels', {}).get('phonePush')
    return status if status in ('accepted', 'not_enabled', 'duplicate', 'failed') else 'unknown'


def phone_receipt(reply, out):
    channels = reply.get('channels')
    status = channels.get('phonePush') if isinstance(channels, dict) else None
    if status in ('not_requested', 'not_enabled', 'queued', 'accepted', 'failed'):
        if out['phone'] in ('unknown', 'queued') or status == 'accepted':
            out['phone'] = status

def send(cfg, state, wait=False, *, trial=None, notify=False, receipt=None, confirmation_seconds=14):
    if len(cfg)!=3:
        raise Problem('wrong_device')
    region, key, device = valid(*cfg)
    if not isinstance(state, str) or state not in STATES:
        raise Problem('bad_state')
    if trial is None:
        authorize(cfg)
    rgb, mode = STATES[state]
    body = {'kind':'color', 'color':dict(zip(('red','green','blue'),[v/255 for v in bytes.fromhex(rgb)])),
            'brightness':0.6, 'effect':mode, 'requestID':uuid.uuid4().hex, 'ttlSeconds':15}
    path = 'devices/'+device+'/actions'
    if trial is not None and notify:
        body['message'] = TEST_MESSAGES[state]
        trial['phone'] = 'unknown'
    if receipt is not None:
        receipt['stamp'] = time.time()
    try:
        reply = api(region, key, path, body, timeout=8 if wait else 1.65)
    except Problem as exc:
        # 只在服务明确拒绝带文字的格式时降级，网络超时不能重发。
        if 'message' not in body or str(exc) not in ('http_400', 'http_422'):
            raise
        trial['phone'] = 'not_supported'
        notify = False
        reply = api(region, key, path, {k:v for k,v in body.items() if k!='message'}, timeout=5)
    action = reply['actionID']
    if not re.fullmatch(r'[a-f0-9]{32}', action) or reply.get('deviceID',device)!=device:
        raise Problem('receipt_error')
    if receipt is not None:
        receipt['action'] = action
    if trial is not None and notify:
        phone_receipt(reply, trial)
    deadline = time.monotonic()+confirmation_seconds
    while wait and reply['status']=='queued' and time.monotonic()<deadline:
        time.sleep(0.9)
        reply = api(region,key,'actions/'+action,timeout=4)
        if reply.get('actionID')!=action or reply.get('deviceID')!=device:
            raise Problem('receipt_error')
        if trial is not None and notify:
            phone_receipt(reply, trial)
    if reply['status'] not in ('device_applied','queued'):
        raise Problem('not_applied')
    return reply['status']

def setup():
    """兼容原先的 --setup 入口，统一启动原生配置器。"""
    import os
    os.startfile(str(ROOT / 'LightSmart.Signal.exe'))

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--setup']:
        setup()
    elif sys.argv[1:]==['--check']:
        try:
            cfg=load(allow_ring=True)
            lights=discover(*cfg[:2],check_server=False)
            if needs_choice(cfg,lights):raise Problem('choose_device')
            print(' '.join(identify(*item[:3],lights)[1]['state'] for item in targets(cfg)))
        except Problem as exc:
            print(str(exc))
        except Exception:
            print('network')
