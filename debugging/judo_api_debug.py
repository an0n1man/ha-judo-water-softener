#!/usr/bin/env python3
"""JUDO local REST protocol; standard library only, also used by the CLI."""
from dataclasses import dataclass
from datetime import date
import base64
import http.client
import ipaddress
import json
import logging
import re
import threading
import time

LOG = logging.getLogger(__name__)
MODELS = {0x33:'i-soft SAFE+',0x57:'i-soft SAFE+',0x42:'i-soft K SAFE+',0x67:'i-soft K SAFE+',
          0x32:'i-soft',0x53:'i-soft',0x43:'i-soft K',0x54:'i-soft K',
          0x58:'i-soft PRO',0x4b:'i-soft PRO',0x4c:'i-soft PRO L',0x6e:'i-soft PRO XL 70',0x69:'i-soft PRO XL 140',
          0x34:'SOFTwell P',0x59:'SOFTwell P',0x35:'SOFTwell S',0x63:'SOFTwell S',0x36:'SOFTwell K',0x5a:'SOFTwell K',0x47:'SOFTwell KP',0x62:'SOFTwell KP',0x48:'SOFTwell KS',0x64:'SOFTwell KS',0x44:'ZEWA i-SAFE / FILT / PROM-i-SAFE',0x41:'i-dos eco',0x3c:'i-fill'}
SAFE={0x33,0x57,0x42,0x67}; ALARM={0x32,0x53,0x43,0x54}; PRO={0x58,0x4b,0x4c}; XL={0x6e,0x69}; SOFT=SAFE|ALARM|PRO|XL; WELL=set(MODELS)-SOFT-{0x44,0x41,0x3c}
UNITS=['°dH','°eH','°fH','gpg','ppm','mmol','mval']
ERRORS=['too few bytes','internal checksum incorrect','unexpected data bytes','unexpected function code','device error response','formally correct response (reported as error)']

@dataclass(frozen=True)
class Command:
    name: str
    code: str
    write: bool=False
    lengths: tuple=(0,)
    fixed: str|None=None
    period: str|None=None
    def path(self, payload=None, day=None, model=None):
        if self.period:
            if payload is not None: raise ValueError('Use --date for statistics')
            d=day or date.today(); y=d.isocalendar().year if self.period=='week' else d.year
            year=y.to_bytes(2,'little' if model in PRO|XL else 'big').hex()
            prefix={'day':f'{d.day:02x}{d.month:02x}','week':f'{d.isocalendar().week:02x}','month':f'{d.month:02x}','year':''}[self.period]
            payload=prefix+year
        elif self.fixed is not None:
            if payload is not None and payload.upper()!=self.fixed: raise ValueError('Fixed command payload')
            payload=self.fixed
        else:
            if payload is None and self.write and any(self.lengths): raise ValueError('Explicit hex payload required')
            payload=payload or ''
        if not re.fullmatch(r'(?:[0-9a-fA-F]{2})*',payload): raise ValueError('Payload must be complete hex bytes')
        if len(payload)//2 not in self.lengths: raise ValueError(f'{self.name}: payload lengths {self.lengths} bytes')
        if self.name=='scene_read' and not 1<=int(payload,16)<=10: raise ValueError('Scene index 01..0A')
        if self.name=='absence_time_read' and not 0<=int(payload,16)<=6: raise ValueError('Absence slot 00..06')
        return self.code+'00'+payload.upper()

def commands(model):
    """Only documented operations for this device family; p. 8/10 share type 44."""
    c={}
    def add(name,code,write=False,lengths=(0,),fixed=None,period=None): c[name]=Command(name,code,write,lengths,fixed,period)
    def read(name,code,n=0): add(name,code,lengths=(n,))
    def write(name,code,*n,fixed=None): add(name,code,True,n or (0,),fixed)
    read('device_type','FF'); read('serial','06'); read('firmware','01'); read('commissioning','0E')
    if model in SOFT|WELL: read('operating_time','25'); read('soft_water','29')
    if model not in WELL: read('total_water','28')
    if model in SOFT:
        for name,code in [('hardness','51'),('salt','56'),('salt_warning','57'),('hardness_unit','23'),('service_phone','58')]: read(name,code)
        write('regenerate','35',1,fixed='00'); write('set_hardness','30',1,2); write('set_salt_warning','57',1); write('set_hardness_unit','24',1); write('set_service_phone','58',16)
        if model in SAFE|ALARM: write('set_salt','56',2)
        if model not in XL:
            for name,code,n in [('max_duration','3E',1),('limit_3f','3F',2),('limit_40','40',2)]:
                write('set_'+name,code,n)
                if model in PRO: read(name,code)
        if model in SAFE|PRO|XL: write('close_water','3C'); write('open_water','3D')
        if model in ALARM: write('set_leakage_alarm','3C'); write('reset_leakage_alarm','3D')
        if model in SAFE: write('set_holiday','41',0,1)
        if model in PRO: write('set_holiday','41',2); write('scene_activate','36',3); read('scene_read','37',1); write('scene_edit','37',14,17); write('scene_reset','38',1)
        if model in PRO|XL: read('status','69')
    if model==0x44:
        for name,code in [('reset_message','63'),('close_water','51'),('open_water','52'),('sleep_start','54'),('sleep_stop','55'),('holiday_start','57'),('holiday_stop','58'),('microleak_test','5C'),('learning_start','5D')]: write(name,code)
        for name,code,n in [('learning_ack','6B',1),('set_leakage_settings','50',7),('set_priority','6A',1),('set_sleep_duration','53',1),('set_holiday_type','56',1),('set_clock','5A',6),('set_microleak_mode','5B',1),('set_absence_limits','5F',6),('set_absence_time','61',7),('delete_absence_time','62',1)]: write(name,code,n)
        for name,code in [('absence_limits','5E'),('leakage_settings','68'),('sleep_duration','66'),('learning_status','64'),('microleak_mode','65'),('clock','59'),('status','69')]: read(name,code)
        read('absence_time_read','60',1)
    if model==0x41:
        read('clock','61'); read('status','43'); read('dosing','63'); write('set_clock','71',6); write('set_dosing','52',2); write('set_pump_mode','53',3)
    if model==0x3c:
        read('limits','42'); write('set_fill_valve','53',1); write('close_water','51'); write('open_water','52'); write('set_relay','54',1); write('set_limits','50',22)
    for prefix,start in [('water',0xFB)]+([('flow',0xF7),('salt_usage',0xF3)] if model in PRO|XL else []):
        for i,(period,n) in enumerate(zip(('day','week','month','year'),(4,3,3,2))): add(prefix+'_'+period,f'{start+i:02X}',lengths=(n,),period=period)
    return c

class ApiError(Exception):
    def __init__(self,message,status=None): super().__init__(message); self.status=status

def response_data(body, write=False):
    if not body.strip() and write: return b''
    try:
        obj=json.loads(body)
        if isinstance(obj,list) and len(obj)==1: obj=obj[0]
        if not isinstance(obj,dict): raise ValueError()
        v=obj['data']
        if not isinstance(v,str) or not re.fullmatch(r'(?:[0-9A-Fa-f]{2})*',v): raise ValueError()
        data=bytes.fromhex(v)
    except (ValueError,TypeError,KeyError) as e: raise ApiError('Invalid JSON/hex response') from e
    if len(data)==3 and data[:2]==b'\xff\x00' and data[2]<=5:
        raise ApiError(f'Device error {data.hex().upper()}: {ERRORS[data[2]]}')
    return data

class Client:
    def __init__(self,host,username,password,delay=5,timeout=10,retries=2):
        self.host=str(ipaddress.ip_address(host)); self.auth='Basic '+base64.b64encode(f'{username}:{password}'.encode('utf-8')).decode('ascii')
        self.delay=delay; self.timeout=timeout; self.retries=retries; self.lock=threading.Lock(); self.last=0
    def request(self,path,write=False):
        if not re.fullmatch(r'(?:[0-9A-Fa-f]{2}){2,80}',path): raise ValueError('Invalid command')
        with self.lock:
            for attempt in range(1, (1 if write else self.retries+1)+1):
                time.sleep(max(0,self.delay-(time.monotonic()-self.last)))
                start=time.monotonic(); status=None; body=''; retry_after=''; error=None
                conn=http.client.HTTPConnection(f'[{self.host}]' if ':' in self.host else self.host,timeout=self.timeout)
                try:
                    conn.request('GET','/api/rest/'+path,headers={'Authorization':self.auth,'Accept':'application/json, text/javascript','Cache-Control':'no-cache','Connection':'close'})
                    resp=conn.getresponse(); status=resp.status; retry_after=resp.getheader('Retry-After',''); body=resp.read(65536).decode('iso-8859-1')
                    if status!=200:
                        detail={400:'RestApiErrorInvalidMessage (-2): missing arguments or command not allowed',429:'RestApiErrorBufferBusy (-4): request not processed within 1.5 seconds (e.g. controller did not respond)',500:'RestApiErrorInvalidArgument (-1) or RestApiErrorBufferTooSmall (-3)'}.get(status,'')
                        raise ApiError(f'HTTP {status} {resp.reason} {detail}'.strip(),status)
                    data=response_data(body,write)
                except (OSError,http.client.HTTPException,ApiError) as exc: error=exc if isinstance(exc,ApiError) else ApiError(type(exc).__name__+': '+str(exc),status)
                finally: conn.close(); self.last=time.monotonic()
                LOG.log(logging.WARNING if error else logging.DEBUG,'GET /api/rest/%s write=%s attempt=%d http=%s latency_ms=%.1f retry_after=%r body=%r result=%s',path,write,attempt,status,(self.last-start)*1000,retry_after,body,error or 'OK')
                if error is None: return data
                if not write and status==429 and attempt<=self.retries:
                    try: wait=max(2,int(retry_after))
                    except ValueError: wait=2
                    time.sleep(wait); continue
                raise error
    def identify(self):
        d=self.request('FF00'); exact(d,1); model=d[0]
        if model not in MODELS: raise ApiError(f'Unsupported device type 0x{model:02X}')
        return model

def exact(b,n):
    if len(b)!=n: raise ApiError(f'Expected {n} bytes, got {len(b)}')
    return b

def le(b): return int.from_bytes(b,'little')
def decode(name,b,model):
    if name=='device_type': return {'device_type':f'0x{exact(b,1)[0]:02X}'}
    if name=='serial': return {'serial':str(le(exact(b,4)))}
    if name=='firmware':
        exact(b,3); return {'firmware':f'{b[2]}.{b[1]}.{b[0]}' if model in PRO|XL else f'{b[2]}.{b[1]:02d}{chr(b[0])}' if 97<=b[0]<=122 else b.hex()}
    if name=='commissioning':
        exact(b,4)
        if model in PRO|XL:
            try: return {'commissioning':date(le(b[2:]),b[1],b[0]).isoformat()}
            except ValueError: pass
        if model in {0x44,0x41}:
            from datetime import datetime, timezone
            return {'commissioning':datetime.fromtimestamp(int.from_bytes(b,'big'),timezone.utc).date().isoformat()}
        return {'commissioning_raw':b.hex()}
    if name in ('total_water','soft_water'):
        if model==0x41 and name=='total_water' and len(b)==8: b=b[:4]
        return {name:le(exact(b,4))}
    if name=='operating_time':
        exact(b,4); return {name:round(le(b[2:])*24+b[1]+b[0]/60,3)}
    if name=='salt':
        exact(b,6 if model in XL else 4); return {'salt_mass':le(b[:-2])/1000,'salt_days':le(b[-2:])}
    if name=='hardness': return {'hardness_raw':le(exact(b,2))}
    if name=='hardness_unit':
        x=exact(b,1)[0]; return {name:UNITS[x] if x<len(UNITS) else f'unknown_{x}'}
    if name in ('salt_warning','max_duration','sleep_duration','microleak_mode'): return {name:exact(b,1)[0]}
    if name in ('limit_3f','limit_40'): return {name:le(exact(b,2))}
    if name=='service_phone': return {name:exact(b,16).decode('ascii',errors='replace').strip(' \x00')}
    if name=='status' and model in PRO|XL:
        if len(b) not in (15,16): raise ApiError(f'Unexpected status length {len(b)}')
        return {'scene':b[0],'scene_options':b[1],'leakage_mask':b[2],'leakage_reason':b[3],'water_flow':le(b[4:6]),'flow_duration':le(b[6:8]),'flow_volume':le(b[8:10]),'water_temperature':le(b[10:12])}
    if name=='status' and model==0x44:
        v=le(exact(b,4)); return {'status_mask':v,'valve_open':bool(v&(1<<14)),'valve_closed':bool(v&(1<<15)),'holiday_active':bool(v&4),'sleep_active':bool(v&128),'leak_detected':bool(v&((1<<6)|(1<<8)|(1<<9)))}
    if name=='status' and model==0x41:
        exact(b,29); return {'pump_mode':b[1],'dosing_concentration':b[3],'error_code':le(b[5:7]),'warning_code':le(b[7:9]),'water_flow':le(b[17:19]),'dosing_remaining_raw':le(b[19:21]),'dosing_amount_raw':le(b[15:17])}
    if name=='absence_limits':
        exact(b,6); return dict(zip(('absence_flow','absence_volume','absence_duration'),[le(b[i:i+2]) for i in (0,2,4)]))
    if name=='leakage_settings':
        exact(b,7); return {'holiday_type':b[0],'limit_flow':le(b[1:3]),'limit_volume':le(b[3:5]),'limit_duration':le(b[5:7])}
    if name=='learning_status':
        exact(b,3); return {'learning_active':bool(b[0]),'learning_remaining':le(b[1:])}
    if name=='clock':
        from datetime import datetime
        exact(b,6); return {name:datetime(2000+b[2],b[1],b[0],b[3],b[4],b[5]).isoformat()}
    if name=='dosing':
        if len(b) not in (2,6): raise ApiError('Unexpected dosing length')
        return {'dosing_type':b[0],'dosing_container':{1:3,2:6,3:25,4:60}.get(b[1])}
    if name=='limits':
        exact(b,22); return {'fill_limits_raw':b.hex(),'max_fill_cycles':b[5],'max_fill_pressure':b[6]/10,'fill_pressure_hysteresis':b[7]/10,'max_fill_time_raw':b[10:12].hex(),'max_fill_volume_raw':b[12:14].hex()}
    if name.startswith(('water_','flow_','salt_usage_')) and name.rsplit('_',1)[-1] in ('day','week','month','year'):
        if len(b)%4: raise ApiError('Statistic response not divisible by four')
        if model in PRO|XL: return {'records':[{'index':b[i],'value':int.from_bytes(b[i+1:i+4],'big')} for i in range(0,len(b),4)]}
        # Legacy statistic response byte order is not explicitly documented.
        exact(b,{'day':32,'week':28,'month':124,'year':48}[name.rsplit('_',1)[-1]])
        return {'records_raw':[b[i:i+4].hex() for i in range(0,len(b),4)]}
    return {name+'_raw':b.hex()}
# Standalone CLI appended to the shared protocol module at packaging time.
import argparse
import os
import sys
from pathlib import Path

def main(argv=None):
    p=argparse.ArgumentParser(description='JUDO local REST API debugger (read-only by default).')
    p.add_argument('--list',action='store_true',help='List commands for detected model (or --model offline)')
    p.add_argument('--model',type=lambda x:int(x,16),help='Expected hexadecimal device type; offline with --list only')
    p.add_argument('--call',action='append',default=[],metavar='NAME[=HEX]',help='Select single command; repeatable')
    p.add_argument('--all-read',action='store_true',help='All documented read calls for detected model (default)')
    p.add_argument('--date',type=date.fromisoformat,default=date.today(),help='Reference date for statistics (YYYY-MM-DD)')
    p.add_argument('--allow-write',action='store_true',help='Permit explicitly named write calls, never bulk writes')
    p.add_argument('--execute-write',action='store_true',help='Second explicit acknowledgement: change the physical device')
    p.add_argument('--delay',type=float,default=5,help='Seconds between completed requests and next request (minimum 2)')
    p.add_argument('--timeout',type=float,default=10)
    p.add_argument('--retries',type=int,default=2,help='HTTP 429 retries for reads only')
    p.add_argument('--log-file',default='judo_api_debug.log')
    p.add_argument('--dry-run',action='store_true',help='Print planned URLs without executing them (requires --model)')
    a=p.parse_args(argv)
    if a.delay<2 or a.timeout<=0 or a.retries<0: p.error('Delay >=2, timeout >0, retries >=0 required')
    if a.model is not None and a.model not in MODELS: p.error('Unknown model')
    if a.dry_run and a.model is None: p.error('--dry-run requires --model')
    # Log every HTTP attempt; credentials are never included in the output.
    logging.basicConfig(level=logging.DEBUG,format='%(asctime)s %(levelname)s %(message)s',handlers=[logging.FileHandler(a.log_file,encoding='utf-8'),logging.StreamHandler(sys.stdout)],force=True)
    client=None
    offline=a.dry_run or (a.list and a.model is not None and not a.call and not a.all_read)
    try:
        if offline: model=a.model
        else:
            vals=[os.environ.get('JUDO_CONNECTIVITY_MODULE_'+k) for k in ('IP_ADDRESS','USERNAME','PASSWORD')]
            if any(v is None or v=='' for v in vals): p.error('Set all three JUDO_CONNECTIVITY_MODULE_* environment variables')
            client=Client(*vals,delay=a.delay,timeout=a.timeout,retries=a.retries)
            model=client.identify()
            if a.model is not None and a.model!=model: raise ApiError('Detected device does not match --model; aborting')
        catalog=commands(model); LOG.info('Device 0x%02X %s; reference date=%s',model,MODELS[model],a.date)
        if a.list:
            for name,c in catalog.items(): LOG.info('%-24s %-5s %s payload_bytes=%s%s',name,c.code+'00','WRITE' if c.write else 'READ',c.lengths,' (generated from --date)' if c.period else '')
            if not a.call and not a.all_read: return 0
        plan=[]
        if a.all_read or not a.call:
            for name,c in catalog.items():
                if c.write: continue
                if name=='scene_read': plan.extend((name,f'{i:02X}') for i in range(1,11))
                elif name=='absence_time_read': plan.extend((name,f'{i:02X}') for i in range(7))
                else: plan.append((name,None))
        for item in a.call:
            name,sep,payload=item.partition('='); plan.append((name,payload if sep else None))
        # Validate all selections before executing anything beyond identification.
        requests=[]
        for name,payload in dict.fromkeys(plan):
            if name not in catalog: p.error(f'{name} not documented for {MODELS[model]}')
            cmd=catalog[name]
            if cmd.write and not a.dry_run and not (a.allow_write and a.execute_write): p.error('Write calls require --allow-write AND --execute-write')
            if name in ('scene_read','absence_time_read') and payload is None: p.error(f'{name} needs a hex index')
            try: path=cmd.path(payload,a.date,model)
            except ValueError as e: p.error(str(e))
            requests.append((name,cmd,path))
        good=bad=0
        for name,cmd,path in requests:
            if a.dry_run:
                LOG.info('DRY RUN %-24s %s GET /api/rest/%s',name,'WRITE' if cmd.write else 'READ',path); continue
            try:
                b=client.request(path,cmd.write)
                result={'acknowledgement_raw':b.hex(),'physical_state_verified':False} if cmd.write else decode(name,b,model)
                LOG.info('PASS %-24s bytes=%s decoded=%s',name,len(b),json.dumps(result,ensure_ascii=False)); good+=1
            except (ApiError,ValueError,OverflowError) as e:
                LOG.error('FAIL %-24s %s',name,e); bad+=1
                if cmd.write or (isinstance(e,ApiError) and e.status in (401,403)): break
        LOG.info('SUMMARY passed=%d failed=%d planned=%d dry_run=%s',good,bad,len(requests),a.dry_run)
        return int(bad>0)
    except (ApiError,ValueError,OSError) as e:
        LOG.error('Aborted: %s',e); return 1
    except KeyboardInterrupt:
        LOG.warning('Interrupted; verify device state if a write was in progress'); return 130

if __name__=='__main__': sys.exit(main())
