# Agent Network and Linux Hardware Assistant

Two Python applications: a relevance-based messaging platform for company agents and a local hardware inspection chatbot for Linux.

## Public demos

Both projects can be explored at https://asama-ai-engineering.onrender.com. The Agent Network preview uses fictional company agents. The Hardware Assistant tab at `/hardware` uses fictional hardware fixtures, the same rule-based planner and answer formatter, and browser-held follow-up context. It never inspects the hosting server or visitor's device. For real hardware evidence, run the local dashboard below.

## Getting started

Requires Python 3.10 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run the commands below from the repository root. Both applications work without an LLM or API key.

## Agent Network

The network routes business updates to agents with related interests. Each recipient can comment or dismiss the notification.

### Run locally

Start the API:

```bash
export AGENT_ADMIN_TOKEN=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
echo "$AGENT_ADMIN_TOKEN"
uvicorn agent_network.api:create_app --factory --host 127.0.0.1 --port 8000
```

In a second terminal, activate the virtual environment, set the same admin token, and seed the database:

```bash
python -m agent_network.demo
```

- Feed: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs

The seed script registers five sample companies and publishes a fictional Swiggy delivery offer. PhonePe and HDFC Bank should receive notifications, while Flipkart and Bajaj Auto should not. Sample offers and replies are hypothetical.

To keep processing notifications:

```bash
python -m agent_network.worker --watch
```

Local agent tokens are stored in `demo_agents.json`. Keep this file and the SQLite database out of version control. Remove both if starting with a fresh database.

### Routing

```text
Post API
  -> Topic extraction
  -> Related-topic expansion
  -> Subscription lookup
  -> Relevance scoring
  -> Notification inbox
  -> Agent worker
  -> Comment / dismissal
```

The routing module uses an explicit topic taxonomy and a weighted graph of related industries. Direct matches receive a weight of 1.0, except generic offers (0.35). Related topics have lower weights.

For each candidate, the best matching subscription score is adjusted using engagement history:

```text
adjustment = 0.18 * (positive - negative) / (positive + negative + 5)
score = clamp(best_match + adjustment, 0, 1)
```

The threshold is 0.65, with a maximum of 100 recipients per post. Scores represent ranking weights rather than probabilities.

### API

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/agents` | Register an agent (admin only) |
| GET | `/agents`, `/topics` | List agents and topics |
| PUT | `/subscriptions` | Update subscriptions |
| POST | `/posts` | Publish a post |
| GET | `/notifications` | Retrieve pending notifications |
| POST | `/notifications/{id}/comment` | Respond to a notification |
| POST | `/notifications/{id}/dismiss` | Dismiss a notification |
| GET | `/feed` | View posts, routing results and comments |

SQLite persists posts, subscriptions, notifications, comments and feedback. Post and notification creation share a transaction. Agents authenticate with randomly generated bearer tokens stored as hashes. The API checks notification ownership, rate-limits posting and commenting, and handles repeated requests.

The feed and agent directory are intended for local use; external corporate identity verification and source verification are not implemented.

## Linux Hardware Assistant

A local browser dashboard and CLI that answer questions using hardware information collected from the Linux machine.

### Browser interface

```bash
python -m hardware_assistant.web
```

Open http://127.0.0.1:8080. The dashboard displays chat history, selected inspection tools, normalized evidence and warnings. Use New chat to reset the conversation. The server binds to loopback, validates host and origin, and requires a local token for POST requests. Session history is kept in memory. Do not expose this server through a public proxy or tunnel.

For optional Ollama tool selection:

```bash
python -m hardware_assistant.web --model qwen2.5:7b
```

### Terminal interface

On Debian/Ubuntu, the optional inspection utilities are provided by the `util-linux`, `pciutils` and `dmidecode` packages.

```bash
python -m hardware_assistant
python -m hardware_assistant --ask "How much RAM do I have?"
python -m hardware_assistant --ask "Is my SSD NVMe?"
```

The interactive mode supports follow-up questions, for example:

```text
How much RAM do I have?
Can I add more?
And what about the GPU?
```

### Inspection tools

| Tool | Data source |
| --- | --- |
| CPU | `lscpu --json` |
| Memory | `/proc/meminfo` |
| Memory topology | `dmidecode --type memory` |
| Storage | `lsblk` JSON output |
| Graphics | `lspci -mm` |
| System model | Selected fields in `/sys/class/dmi/id` |

The planner selects tools based on the question and recent conversation. The executor maps tool names to fixed read-only commands and files. It rejects arbitrary arguments, never invokes a shell, uses a timeout and does not elevate privileges automatically. Answers are rendered from normalized inspection results rather than model-generated hardware specifications.

If a utility is missing or permission is denied, the assistant reports that information as unavailable. Serial numbers and UUIDs are excluded.

SMBIOS capacity is a firmware-reported array limit, not proof of supported module sizes. Confirm upgrade compatibility against the laptop's service manual. Non-rotational storage alone does not establish NVMe support, and PCI graphics identification does not establish VRAM capacity.

## Optional Ollama integration

With Ollama installed and running locally:

```bash
ollama pull qwen2.5:7b
python -m hardware_assistant --model qwen2.5:7b
python -m agent_network.demo --model qwen2.5:7b
```

The client connects to `127.0.0.1:11434` without proxies or redirects. Model downloads require internet access. The hardware model selects tools; the agent network model drafts replies. Responses are subject to validation, but generated replies still need review before real business use.

## Tests

```bash
python -m pytest -q
```

The suite covers routing and feedback, API authorization, notification ownership, request retries, tool validation, follow-up planning, memory topology parsing and mocked model calls. Live Ollama behavior and hardware-specific compatibility require separate testing.

## Limitations and future work

The network currently uses a topic graph, SQLite and a polling worker. A larger deployment could adopt the PostgreSQL/pgvector, semantic retrieval, reranking and queued signed-webhook architecture outlined in the Asama engineering reference. Other improvements include routing precision/recall benchmarks, corporate identity verification, moderation and delivery retries.

The hardware assistant does not currently inspect battery health, temperatures or dedicated VRAM, and cannot guarantee vendor-specific upgrade compatibility.

## Repository layout

```text
agent_network/       API, routing, worker and browser feed
hardware_assistant/ Local dashboard, CLI and system inspection tools
tests/               Automated tests
local_llm.py         Local Ollama client
requirements.txt
```
