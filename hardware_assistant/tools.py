"""Fixed, read-only inspection functions. No model-supplied paths or arguments."""
import json, os, re, shutil, subprocess
from pathlib import Path

# Resolve only trusted system directories, never a user-controlled PATH.
SYSTEM_PATH='/usr/sbin:/usr/bin:/sbin:/bin'
COMMANDS={
 'cpu': ('lscpu','--json'),
 'storage': ('lsblk','--json','--bytes','--nodeps','--output','NAME,TYPE,SIZE,ROTA,TRAN,MODEL'),
 'storage_basic': ('lsblk','--json','--bytes','--nodeps','--output','NAME,TYPE,SIZE,ROTA'),
 'pci': ('lspci','-mm'),
 'dmi_memory': ('dmidecode','--type','memory'),
}

def run(name):
    args=COMMANDS[name]; binary=shutil.which(args[0],path=SYSTEM_PATH)
    if not binary: raise OSError(f'{args[0]} is not installed')
    result=subprocess.run([binary,*args[1:]],capture_output=True,text=True,errors='replace',timeout=8,check=False,env={'PATH':SYSTEM_PATH,'LC_ALL':'C'},stdin=subprocess.DEVNULL,shell=False)
    if result.returncode: raise OSError(f'{args[0]} failed (exit {result.returncode}); may require permissions')
    if len(result.stdout)>1_000_000: raise OSError('Inspection output exceeded size limit')
    return result.stdout

def evidence(source,data,warnings=None): return {'source':source,'data':data,'warnings':warnings or []}

def cpu():
    raw=json.loads(run('cpu')); allowed={'Architecture','CPU(s)','Model name','Socket(s)','Core(s) per socket','Thread(s) per core','Vendor ID','CPU max MHz','CPU min MHz'}
    return evidence('lscpu --json',{r['field'].rstrip(':'):r['data'] for r in raw.get('lscpu',[]) if r['field'].rstrip(':') in allowed})

def memory():
    fields={}
    with open('/proc/meminfo') as f:
        for line in f:
            key,_,value=line.partition(':')
            if key in ('MemTotal','MemAvailable','SwapTotal','SwapFree'):
                m=re.fullmatch(r'\s*(\d+)\s+kB\s*',value)
                if m: fields[key+'_bytes']=int(m.group(1))*1024
    return evidence('/proc/meminfo',fields,['MemTotal is OS-visible RAM, not necessarily physical installed capacity.'])

def storage():
    warnings=[]
    try: raw=run('storage'); source='lsblk --json --bytes (full)'
    except OSError: raw=run('storage_basic');source='lsblk --json --bytes (basic)';warnings.append('Transport/model unavailable from this lsblk version.')
    devices=[]
    for d in json.loads(raw).get('blockdevices',[]):
        if d.get('type')!='disk': continue
        name=d.get('name'); tran=d.get('tran'); rota=d.get('rota'); rota=rota if isinstance(rota,bool) else (bool(int(rota)) if str(rota) in ('0','1') else None)
        kind='NVMe' if tran=='nvme' or re.fullmatch(r'nvme\d+n\d+',name or '') else ('non-rotational' if rota is False else 'rotational' if rota is True else 'unknown')
        devices.append({'name':name,'size_bytes':d.get('size'),'transport':tran,'rotational':rota,'kind':kind,'model':d.get('model')})
    return evidence(source,devices,warnings+['Non-rotational does not by itself prove NVMe or a physical SSD.'])

def gpu():
    import shlex
    devices=[]
    for line in run('pci').splitlines():
        try: fields=shlex.split(line)
        except ValueError: continue
        if len(fields)>=4 and any(s in fields[1].lower() for s in ('vga','3d controller','display controller')):
            devices.append({'pci_address':fields[0],'class':fields[1],'vendor':fields[2],'device':fields[3]})
    return evidence('lspci -mm',devices,['PCI listing identifies controllers, not dedicated VRAM or live utilization.'])

def capacity_bytes(s):
    m=re.fullmatch(r'(\d+)\s+(KB|MB|GB|TB)',s or '')
    return int(m.group(1))*1024**({'KB':1,'MB':2,'GB':3,'TB':4}[m.group(2)]) if m else None

def parse_dmi(raw):
    arrays=[]; slots=[]
    for block in re.split(r'(?=^Handle 0x)',raw,flags=re.M):
        attrs={}
        for line in block.splitlines():
            if line.startswith('\t') and not line.startswith('\t\t') and ':' in line:
                k,v=line.strip().split(':',1);attrs[k]=v.strip()
        if '\nPhysical Memory Array\n' in block:
            if attrs.get('Use')!='System Memory': continue
            handle=re.search(r'^Handle (0x[0-9A-Fa-f]+)',block,re.M)
            maxcap=capacity_bytes(attrs.get('Maximum Capacity')); count=attrs.get('Number Of Devices','')
            arrays.append({'handle':handle.group(1).lower() if handle else None,'max_bytes':maxcap,'reported_slots':int(count) if count.isdigit() else None})
        elif '\nMemory Device\n' in block:
            size=attrs.get('Size'); slots.append({'array':attrs.get('Array Handle','').lower(),'locator':attrs.get('Locator'),'installed_bytes':capacity_bytes(size),'state':'empty' if size=='No Module Installed' else 'populated' if capacity_bytes(size) else 'unknown','type':attrs.get('Type'),'form_factor':attrs.get('Form Factor'),'speed':attrs.get('Configured Memory Speed')})
    handles={a['handle'] for a in arrays if a['handle']}; slots=[s for s in slots if s['array'] in handles]
    complete=bool(arrays) and all(a['reported_slots'] is not None and sum(s['array']==a['handle'] for s in slots)==a['reported_slots'] for a in arrays) and all(s['state']!='unknown' for s in slots)
    maximum=sum(a['max_bytes'] for a in arrays) if arrays and all(a['max_bytes'] is not None for a in arrays) else None
    return {'arrays':arrays,'slots':slots,'installed_bytes':sum(s['installed_bytes'] or 0 for s in slots) if complete else None,'empty_slots':sum(s['state']=='empty' for s in slots) if complete else None,'reported_max_bytes':maximum,'inventory_complete':complete}

def memory_slots():
    return evidence('dmidecode --type memory',parse_dmi(run('dmi_memory')),['SMBIOS can be wrong or incomplete; slots may be soldered. Array maximum is not per-slot maximum. Confirm service manual before buying RAM. No automatic sudo.'])

def system():
    data={}
    for key in ('sys_vendor','product_name','board_vendor','board_name','bios_version'):
        try: data[key]=Path('/sys/class/dmi/id',key).read_text().strip()[:200]
        except OSError: pass
    return evidence('/sys/class/dmi/id (non-unique model fields only)',data,['Serial numbers and UUIDs are intentionally excluded.'])

TOOLS={'cpu':(cpu,'CPU model, architecture, core/thread counts'),'memory':(memory,'OS-visible RAM, available RAM and swap'),'storage':(storage,'Disk capacity, rotational status and NVMe transport'),'gpu':(gpu,'PCI graphics controllers and model'),'memory_slots':(memory_slots,'SMBIOS physical memory arrays, modules, slot counts, and reported total maximum; may need permission'),'system':(system,'Laptop and motherboard model, BIOS version')}

def invoke(name, args=None):
    if name not in TOOLS or args not in ({},None): return {'error':'Tool or arguments not allowed'}
    try: return TOOLS[name][0]()
    except (OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as e:
        return {'source':name,'error':str(e)[:250],'data':None}

def schemas():
    return [{'type':'function','function':{'name':k,'description':v[1],'parameters':{'type':'object','properties':{},'additionalProperties':False}}} for k,v in TOOLS.items()]
