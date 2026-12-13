"""Minimal Ollama client. Only loopback is permitted; no cloud endpoint."""
import json
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def chat(model, messages, tools=None):
    payload = {'model': model, 'messages': messages, 'stream': False, 'options': {'temperature': 0}}
    if tools is not None:
        payload['tools'] = tools
    req = Request('http://127.0.0.1:11434/api/chat', data=json.dumps(payload).encode(), headers={'Content-Type':'application/json'})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=120) as response:
        result = json.load(response)
    return result['message']
