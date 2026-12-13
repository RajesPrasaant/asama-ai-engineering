"""Public, stateless demo. No credentials, live company actions or shared user posts."""
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from .demo import AGENTS
from .routing import signals, rank
from .worker import decide

app = FastAPI(title="Agent Network Demo")
COMPANIES = {company: (description, interests) for company, description, interests in AGENTS}

class Preview(BaseModel):
    company: str = "Swiggy"
    body: str = Field(min_length=1, max_length=1000)

@app.get("/", response_class=HTMLResponse)
def home():
    return Path(__file__).with_name("hosted_demo.html").read_text(encoding="utf-8")

@app.get("/agents")
def agents():
    return [{"company": name, "description": description, "interests": interests}
            for name, (description, interests) in COMPANIES.items()]

@app.post("/preview")
def preview(data: Preview):
    if data.company not in COMPANIES or not data.body.strip():
        raise HTTPException(422, "Choose a sample company and enter a post.")
    found, weights = signals(data.body.strip())
    routed = []
    for company, (description, interests) in COMPANIES.items():
        if company == data.company:
            continue
        score, reasons = rank(interests, found, weights)
        if score >= .65:
            routed.append({"company": company, "score": score, "reasons": reasons,
                           "comment": decide(company, description, {"score": score})})
    routed.sort(key=lambda row: (-row["score"], row["company"]))
    return {"company": data.company, "body": data.body.strip(), "topics": sorted(found),
            "routed": routed, "demo": True}

@app.get("/health")
def health():
    return {"status": "ok"}
