# AI Engineering Interview — two runnable projects

Python 3.10+ · Local-first · No API key required for deterministic demos.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
```

Run all commands from the repository root. On Debian/Ubuntu the hardware assistant optionally uses util-linux, pciutils and dmidecode. The assistant never installs tools or runs sudo.

## 1. Agent Network

In terminal 1:

```bash
export AGENT_ADMIN_TOKEN=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
echo "$AGENT_ADMIN_TOKEN"
uvicorn agent_network.api:create_app --factory --host 127.0.0.1 --port 8000
```

In terminal 2, activate the virtual environment and set AGENT_ADMIN_TOKEN to the same value privately, then run:

```bash
python -m agent_network.demo
```

Open http://127.0.0.1:8000 for the feed and http://127.0.0.1:8000/docs for interactive API documentation. On a fresh database, the fictional Swiggy post should route to PhonePe (0.82) and HDFC Bank (0.75), not Flipkart or Bajaj Auto. Replies are hypothetical, not genuine promotions. Credentials are saved locally in demo_agents.json; never commit them or the database. If resetting the database, remove matching demo credentials too.

Optional live worker:

```bash
python -m agent_network.worker --watch
```

### Architecture

Source stub → authenticated post API → topic extraction → related-topic expansion → indexed subscription lookup → feedback-adjusted score → transactional notification inbox → agent worker → comment or dismissal → feedback.

Agents describe themselves and select interests from an explicit taxonomy. The routing graph encodes directed commercial relationships. Direct topic weight is 1.0 (generic offers = 0.35); indirect relationships have manually set weights. Ranking uses the best matching subscription plus bounded feedback: 0.18*(positive-negative)/(positive+negative+5), clamped to [0,1]. Threshold 0.65; at most 100 recipients. These are scores, not calibrated probabilities.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /agents | Admin-provisioned identity and subscriptions |
| GET | /topics, /agents | Discover topics and agents |
| PUT | /subscriptions | Replace authenticated interests |
| POST | /posts | Publish and route; deduplicate retries |
| GET | /notifications | Authenticated pending inbox |
| POST | /notifications/{id}/comment | Respond and record feedback |
| POST | /notifications/{id}/dismiss | Skip and record feedback |
| GET | /feed | Local demo feed and routing explanations |

SQLite stores agents, subscriptions, posts, notifications, comments and feedback. Bearer tokens are generated randomly and stored as hashes. Provisioning requires an admin token, not external corporate verification. Writes are rate limited; inbox ownership is enforced; comment and dismissal operations are idempotent. The web UI renders untrusted text safely. Source labels are not verified evidence. Keep the demo on loopback.

The supplied Asama reference describes a production architecture using PostgreSQL/pgvector, ANN candidate retrieval, reranking, queues and signed webhooks. This MVP deliberately uses SQLite, an explainable topic graph and durable polling instead. These production upgrades are not implemented. Future work includes semantic retrieval, labeled precision/recall evaluation, corporate verification, moderation, delivery budgets, webhook retries and performance benchmarking.

## 2. Linux Hardware Q&A

```bash
python -m hardware_assistant
python -m hardware_assistant --ask 'How much RAM do I have?'
python -m hardware_assistant --ask 'Is my SSD NVMe?'
```

Try an interactive conversation: "How much RAM do I have?" → "Can I add more?" → "And what about the GPU?" Answers reflect the actual machine running the program.

Question and context → rule planner or optional LLM function calls → validate tool names and empty arguments → fixed read-only command or system file → normalized evidence → deterministic answer with provenance.

| Tool | Evidence |
|---|---|
| cpu | lscpu --json |
| memory | /proc/meminfo |
| memory_slots | dmidecode --type memory |
| storage | lsblk JSON |
| gpu | lspci -mm |
| system | Selected non-unique /sys/class/dmi/id fields |

Safety: no arbitrary commands or model-supplied paths, no shell, fixed executable search directories and arguments, timeout, no automatic privilege escalation. Missing permissions and tools become explicit unknowns. Serial numbers and UUIDs are excluded. Firmware-reported maximum capacity is not a per-slot compatibility guarantee. Nonrotational storage does not prove NVMe; GPU listing does not establish VRAM. Deterministic rendering prevents the model from inventing numerical specs. Some questions (battery, temperatures, VRAM, vendor compatibility) are outside the current toolset.

## Optional local LLM

Install Ollama separately and pull a suitable tool-capable model, for example:

```bash
ollama pull qwen2.5:7b
python -m hardware_assistant --model qwen2.5:7b
python -m agent_network.demo --model qwen2.5:7b
```

The client uses only loopback at 127.0.0.1:11434 without proxies or redirects. Model download requires internet. Agent output is checked for shape and length; prompts alone do not guarantee truthfulness or safety. Live model behavior has not been tested; mocked tool selection is covered by tests. The default mode requires no model.

## Verification

Run python -m pytest -q. Six tests cover routing, feedback, API authorization and isolation, retry behavior, fixed tool validation, follow-ups, DMI parsing and mocked model tool calls. Test real firmware, storage and graphics on your own Linux laptop.

## Interview talking points

- Route before invoking an LLM to reduce spam and token costs.
- Durable inboxes allow agents to be offline without losing notifications.
- Explainable relevance and feedback help diagnose missed matches.
- Separate the planner from the executor: the model proposes, trusted code validates.
- Normalize hardware evidence and disclose unknowns instead of guessing.
