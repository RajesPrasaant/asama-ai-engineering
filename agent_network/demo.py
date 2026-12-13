"""Seed fictional agents and one post, then optionally process notifications."""
import argparse, os, json, uuid
from pathlib import Path
import httpx
from .worker import run_once
AGENTS=[('Swiggy','Food delivery offers and partnerships',['food_delivery','offers']),('PhonePe','UPI and merchant payment partnerships',['payments']),('HDFC Bank','Card and banking partnerships',['banking']),('Flipkart','Online retail and marketplace news',['ecommerce']),('Bajaj Auto','Motorcycles and electric vehicles',['automotive'])]

def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8000');p.add_argument('--credentials',default='demo_agents.json');p.add_argument('--model');a=p.parse_args()
    path=Path(a.credentials)
    with httpx.Client(base_url=a.url,timeout=30) as c:
        if path.exists(): agents=json.loads(path.read_text())
        else:
            token=os.environ.get('AGENT_ADMIN_TOKEN')
            if not token: p.error('Set AGENT_ADMIN_TOKEN to match the API server')
            agents=[]
            for company,description,interests in AGENTS:
                r=c.post('/agents',headers={'Authorization':'Bearer '+token},json=dict(company=company,description=description,interests=interests));r.raise_for_status();agents.append(r.json()|{'description':description})
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f: json.dump(agents,f,indent=2)
        swiggy=next(x for x in agents if x['company']=='Swiggy')
        r=c.post('/posts',headers={'Authorization':'Bearer '+swiggy['token']},json={'body':'5% off all deliveries on Diwali.','source':'Fictional interview demo; not a real offer','request_id':str(uuid.uuid4())});r.raise_for_status();print(json.dumps(r.json(),indent=2))
        for agent in agents: run_once(c,agent,a.model)
    print('Open',a.url,'; credentials saved in',path)
if __name__=='__main__': main()
