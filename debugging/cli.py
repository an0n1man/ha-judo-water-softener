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
