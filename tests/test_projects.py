from fastapi.testclient import TestClient
from agent_network.api import create_app
from agent_network.routing import signals,rank
from hardware_assistant import tools
from hardware_assistant.cli import Assistant,plan,model_plan

def test_routing():
    direct,weights=signals('5% off all deliveries on Diwali')
    assert rank(['payments'],direct,weights)[0]>=.65
    assert rank(['banking'],direct,weights)[0]>=.65
    assert rank(['automotive'],direct,weights)[0]==0
    assert rank(['payments'],direct,weights,0,20)[0]<rank(['payments'],direct,weights)[0]

def test_api(tmp_path):
    c=TestClient(create_app(str(tmp_path/'test.db'),'admin'))
    def register(company,topic):
        r=c.post('/agents',headers={'Authorization':'Bearer admin'},json={'company':company,'description':'test agent','interests':[topic]}); assert r.status_code==201,r.text
        return {'Authorization':'Bearer '+r.json()['token']}
    sw=register('Swiggy','food_delivery'); ph=register('PhonePe','payments'); hd=register('HDFC','banking'); ba=register('Bajaj','automotive')
    assert c.post('/agents',json={'company':'fake','description':'x','interests':['payments']}).status_code==401
    payload={'body':'5% off all deliveries on Diwali','source':'fiction','request_id':'abc'}
    r=c.post('/posts',headers=sw,json=payload); assert r.status_code==201,r.text
    assert {x['company'] for x in r.json()['routed']}=={'PhonePe','HDFC'}
    assert c.post('/posts',headers=sw,json=payload).json()['replayed']
    assert c.get('/notifications',headers=ba).json()==[]
    nid=c.get('/notifications',headers=ph).json()[0]['id']
    assert c.post(f'/notifications/{nid}/comment',headers=ba,json={'body':'bad'}).status_code==404
    assert c.post(f'/notifications/{nid}/comment',headers=ph,json={'body':'Potential collaboration'}).status_code==200
    assert c.get('/notifications',headers=ph).json()==[]
    assert len(c.get('/feed').json()[0]['comments'])==1
    other=c.get('/notifications',headers=hd).json()[0]['id']
    assert c.post(f'/notifications/{other}/dismiss',headers=hd).json()['status']=='dismissed'

def test_allowlist():
    assert 'error' in tools.invoke('shell',{'cmd':'whoami'})
    assert 'error' in tools.invoke('cpu',{'command':'anything'})
    assert all(isinstance(v,tuple) for v in tools.COMMANDS.values())

def test_follow_up_and_error():
    def inspect(name,args): return {'source':name,'error':'unavailable','data':None}
    a=Assistant(inspect=inspect)
    assert 'memory: unavailable' in a.ask('How much RAM?')
    assert 'memory_slots: unavailable' in a.ask('Can I add more?')
    assert 'gpu: unavailable' in a.ask('And what about the GPU?')
    assert 'I do not know' in a.ask('Tell me a joke')

def test_dmi():
    raw='''Handle 0x0010, DMI type 16, 23 bytes
Physical Memory Array
\tUse: System Memory
\tMaximum Capacity: 64 GB
\tNumber Of Devices: 2
Handle 0x0011, DMI type 17, 40 bytes
Memory Device
\tArray Handle: 0x0010
\tSize: 16 GB
\tLocator: DIMM 0
Handle 0x0012, DMI type 17, 40 bytes
Memory Device
\tArray Handle: 0x0010
\tSize: No Module Installed
\tLocator: DIMM 1
'''
    d=tools.parse_dmi(raw); assert d['installed_bytes']==16*1024**3 and d['empty_slots']==1 and d['reported_max_bytes']==64*1024**3
    assert not tools.parse_dmi(raw.split('Handle 0x0012')[0])['inventory_complete']

def test_tool_calls(monkeypatch):
    import hardware_assistant.cli as cli
    monkeypatch.setattr(cli,'chat',lambda *a,**kw:{'tool_calls':[{'function':{'name':'cpu','arguments':{}}},{'function':{'name':'shell','arguments':{}}},{'function':{'name':'storage','arguments':{'path':'/etc/shadow'}}}]})
    assert model_plan('fake','CPU',[])==['cpu']
