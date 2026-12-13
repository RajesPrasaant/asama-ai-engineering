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


# Public hardware simulation: inject fixtures, never invoke real system tools.
from copy import deepcopy
from typing import Literal
from hardware_assistant.cli import Assistant

ToolName = Literal["cpu", "memory", "memory_slots", "storage", "gpu", "system"]
GIB = 1024 ** 3
SAMPLES = {
    "cpu": {"source": "sample: lscpu --json", "data": {"Architecture": "x86_64", "CPU(s)": "12", "Model name": "Fictional six-core processor", "Core(s) per socket": "6", "Thread(s) per core": "2"}},
    "memory": {"source": "sample: /proc/meminfo", "data": {"MemTotal_bytes": 15 * GIB + 512 * 1024**2, "MemAvailable_bytes": 8 * GIB, "SwapTotal_bytes": 2 * GIB}, "warnings": ["Fictional OS-visible capacity; not a measurement."]},
    "memory_slots": {"source": "sample: dmidecode --type memory", "data": {"installed_bytes": 16 * GIB, "empty_slots": 1, "reported_max_bytes": 32 * GIB, "inventory_complete": True, "slots": [{"locator": "DIMM 0", "state": "populated", "installed_bytes": 16 * GIB, "type": "DDR4", "form_factor": "SODIMM"}, {"locator": "DIMM 1", "state": "empty", "installed_bytes": None, "type": "DDR4", "form_factor": "SODIMM"}]}, "warnings": ["Simulated firmware data; real permissions and vendor limits may differ."]},
    "storage": {"source": "sample: lsblk JSON", "data": [{"name": "nvme0n1", "size_bytes": 512000000000, "kind": "NVMe", "transport": "nvme", "model": "Fictional 512 GB SSD"}]},
    "gpu": {"source": "sample: lspci -mm", "data": [{"vendor": "Example", "device": "Integrated graphics", "class": "VGA controller"}], "warnings": ["PCI identification alone does not establish VRAM capacity."]},
    "system": {"source": "sample: /sys/class/dmi/id", "data": {"sys_vendor": "Example Systems", "product_name": "DemoBook 14", "board_name": "Sample board", "bios_version": "1.0-demo"}},
}

def sample_inspect(name, args=None):
    if name not in SAMPLES or args not in ({}, None):
        return {"error": "Tool or arguments not allowed"}
    return deepcopy(SAMPLES[name])

class HardwarePreview(BaseModel):
    question: str = Field(min_length=1, max_length=1500)
    previous: list[ToolName] = Field(default_factory=list, max_length=6)

@app.get("/hardware", response_class=HTMLResponse)
def hardware_home():
    return Path(__file__).with_name("hosted_hardware.html").read_text(encoding="utf-8")

@app.post("/hardware/preview")
def hardware_preview(data: HardwarePreview):
    if not data.question.strip():
        raise HTTPException(422, "Enter a question.")
    assistant = Assistant(inspect=sample_inspect)
    assistant.previous = list(dict.fromkeys(data.previous))
    answer = assistant.ask(data.question.strip())
    return {"answer": "Sample device only — not a real hardware measurement.\n\n" + answer,
            "evidence": assistant.last_evidence, "previous": assistant.previous, "demo": True}
