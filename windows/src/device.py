"""Windows 开放灯配置器。仅操作用户选定的实体开放灯。"""
import ctypes as c
from ctypes import wintypes as w
from http.client import HTTPSConnection
import json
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

def valid(region, key, device):
    check_key(region, key)
    if not isinstance(device, str) or not SIGNAL_ID.fullmatch(device):
        raise Problem('wrong_device')
    return region, key, device

def load(metadata=None):
    ptr = c.POINTER(Credential)()
    if not adv.CredReadW(TARGET, 1, 0, c.byref(ptr)):
        raise Problem('missing' if c.get_last_error() == 1168 else 'vault_error')
    try:
        obj = ptr.contents
        if metadata is not None:
            metadata['vault'] = (obj.written.dwHighDateTime << 32) | obj.written.dwLowDateTime
        return valid(*json.loads(c.string_at(obj.data, obj.size).decode('utf-16-le')))
    finally:
        adv.CredFree(ptr)

def save(cfg):
    raw = json.dumps(valid(*cfg)).encode('utf-16-le')
    buf = c.create_string_buffer(raw)
    cred = Credential(kind=1, target=TARGET, user='codex', persist=2,
                      size=len(raw), data=c.cast(buf, c.c_void_p))
    try:
        if not adv.CredWriteW(c.byref(cred), 0) or load() != cfg:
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

def discover(region, key, *, check_server=True):
    check_key(region, key)
    lights = []
    for item in api(region, key, 'devices', timeout=7)['devices']:
        if (not isinstance(item, dict) or item.get('virtual') is not False
                or item.get('model') != 'LS-SG01' or item.get('productID') != 'lightsmart.signal.v1'):
            continue
        identifier = item.get('id')
        if not isinstance(identifier, str) or not SIGNAL_ID.fullmatch(identifier):
            continue
        caps = item.get('api') if isinstance(item.get('api'), dict) else {}
        kinds = caps.get('kinds')
        effects = caps.get('signalEffectVersion')
        messages = caps.get('signalMessageVersion')
        supported = (isinstance(kinds, list) and 'color' in kinds
                     and type(effects) is int and effects == 1)
        state = ('unsupported' if not supported else 'offline' if caps.get('online') is not True
                 else 'pending' if caps.get('busy') else 'ready')
        lights.append(dict(id=identifier, name=light_name(identifier, item.get('name')), state=state,
                           phone=supported and type(messages) is int and messages == 1))
    if check_server and any(lamp['phone'] for lamp in lights) and not supports_phone(region):
        for lamp in lights:
            lamp['phone'] = False
    return lights

def identify(region, key, identifier):
    cfg = valid(region, key, identifier)
    matches = [lamp for lamp in discover(region, key, check_server=False) if lamp['id'] == identifier]
    if len(matches) != 1:
        raise Problem('wrong_device')
    return cfg, matches[0]

def phone_receipt(reply, out):
    channels = reply.get('channels')
    status = channels.get('phonePush') if isinstance(channels, dict) else None
    if status in ('not_requested', 'not_enabled', 'queued', 'accepted', 'failed'):
        if out['phone'] in ('unknown', 'queued') or status == 'accepted':
            out['phone'] = status

def send(cfg, state, wait=False, *, trial=None, notify=False, receipt=None):
    region, key, device = valid(*cfg)
    if not isinstance(state, str) or state not in STATES:
        raise Problem('bad_state')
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
    deadline = time.monotonic()+14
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
