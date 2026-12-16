# IPWho Is Lookup Scraper A2A Agent

An [Agent-to-Agent (A2A) protocol v1.0](https://a2a-protocol.org/latest/) Agent Card and JSON-RPC 2.0 server for the public
[IPWho Is Lookup Scraper Apify Actor](https://apify.com/benthepythondev/ipwho-is-lookup-scraper). AI agents discover the card at
`/.well-known/agent-card.json`, read its two skills, and send tasks to `POST /a2a`. The server runs the Apify Actor, maps the
response to A2A task artifacts, and returns normalized ipwho.is geolocation, network and timezone records for one IPv4 or IPv6
address or a small batch of addresses.

Everything uses the Python standard library (Python 3.9 or newer). There are no third-party dependencies.

**Short answer:** this repository is a self-hostable A2A v1.0 wrapper for the IPWho Is Lookup Scraper Actor. It exposes
`ipwho.lookup_ip` for one address and `ipwho.batch_lookup` for up to ten addresses, serves the Agent Card at
`/.well-known/agent-card.json` and the catalog at `/.well-known/agents.json`, and returns the Actor's normalized records as JSON
task artifacts.

## What is in this repository

| File | Purpose |
| --- | --- |
| `server.py` | A2A v1.0 HTTP server: `GET /.well-known/agent-card.json`, `GET /.well-known/agents.json`, `POST /a2a` (JSON-RPC 2.0), `GET /health`. |
| `agent-card.json` | Committed A2A v1.0 Agent Card for the IPWho Is Lookup Scraper agent. |
| `agents.json` | `agents.json` catalog entry (array format) with the two capabilities and their JSON Schemas. |
| `data/ipwho-actor.json` | Snapshot of the live Apify Store metadata used to build the card. |
| `scripts/generate_card.py` | Regenerates the card, catalog and snapshot from the public Apify Store API (`--write`, `--check`). |
| `tests/test_server.py` | Offline test suite: card schema, JSON-RPC methods, task lifecycle, cancellation, auth, input validation, and a local mock of the Apify API. |
| `Dockerfile` | Container entry point for the server. |

## Quick start

```bash
git clone https://github.com/benthepythondev00/apify-ipwho-a2a.git
cd apify-ipwho-a2a
python3 -m unittest discover -s tests -v

export APIFY_TOKEN=<your Apify API token>
export A2A_PUBLIC_URL=https://your-agent-host.example
python3 server.py --host 127.0.0.1 --port 8787
```

`GET /health` returns `{"status": "healthy"}`. The Agent Card is served at
`http://127.0.0.1:8787/.well-known/agent-card.json`.

Environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `APIFY_TOKEN` | yes for lookups | Apify API token used to run `benthepythondev/ipwho-is-lookup-scraper`. |
| `A2A_PUBLIC_URL` | recommended | Public HTTPS origin baked into the served card and catalog URLs. |
| `A2A_BEARER_TOKEN` | when exposed publicly | When set, `POST /a2a` requires `Authorization: Bearer <token>` and the served card declares the bearer scheme. |
| `APIFY_BASE_URL` | no | Override the Apify API base (default `https://api.apify.com`). |
| `A2A_ACTOR_ID` | no | Override the Actor id (default `benthepythondev~ipwho-is-lookup-scraper`). |
| `A2A_RUN_TIMEOUT` | no | Seconds to wait for one Actor run (default `240`). |

The committed `agent-card.json` and `agents.json` use the RFC 2606 reserved host
`https://apify-ipwho-a2a.example.com` as the deployment placeholder. The server replaces that origin at request time with
`A2A_PUBLIC_URL` (or the request `Host` header), so the card served at `/.well-known/agent-card.json` always advertises
the real endpoint. If you deploy the server at `https://agent.example.org`, set `A2A_PUBLIC_URL=https://agent.example.org`
and the served interface URL becomes `https://agent.example.org/a2a`.

## What does the Agent Card contain?

The card at `GET /.well-known/agent-card.json` follows the A2A v1.0 AgentCard shape:

- `supportedInterfaces`: one JSON-RPC interface (`protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"`) at `/a2a`.
- `provider`: `benthepythondev`, `https://apify.com/benthepythondev`.
- `documentationUrl` and skill links: the live product page on apify.com.
- `capabilities`: `streaming`, `pushNotifications` and `extendedAgentCard` are `false`.
- `skills`: `ipwho.lookup_ip` and `ipwho.batch_lookup`.
- Caching headers: `Cache-Control: public, max-age=3600` and an `ETag` (conditional `If-None-Match` returns 304).

The same server serves `GET /.well-known/agents.json`, an array-based multi-agent catalog entry with each capability's
`input_schema` and `output_schema` (see [agents.json spec](https://www.a2a-registry.org/resources/agents-json-spec)).

## Skills

### `ipwho.lookup_ip`

Looks up one IPv4 or IPv6 address on ipwho.is and returns the Actor's normalized record. The input maps directly to the
Apify Actor input:

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `ipAddress` | string | `8.8.8.8` | Valid IPv4 or IPv6 address. CIDR ranges and hostnames are rejected. |
| `maxResults` | integer | `3` | 1 to 1000. Caps records saved to the default dataset for the lookup. |

Output artifact: JSON with `skill`, `input`, `count`, `items` (the normalized record), `runId`, `datasetId` and `source`
(the apify.com product URL), plus a plain-text summary part.

Each record contains `ip_address`, `success`, `type`, `continent`, `continent_code`, `country`, `country_code`, `region`,
`city`, `latitude`, `longitude`, `is_eu`, `postal`, `calling_code`, `capital`, `borders`, `flag_img`, `connection_asn`,
`connection_org`, `connection_isp`, `timezone_id`, `source` and `scraped_at`. Private or reserved addresses can return
`success: false` with the remaining fields empty.

### `ipwho.batch_lookup`

Looks up one to ten IPv4 or IPv6 addresses in one A2A task.

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `ipAddresses` | array of strings | required | 1 to 10 valid IPv4 or IPv6 addresses. Duplicates are looked up once. |
| `maxResults` | integer | `3` | 1 to 1000, applied to each Actor run. |

The server runs the Apify Actor once per address, merges the records into one `items` array, and returns `runs` (one entry
per address with `ipAddress`, `runId`, `datasetId` and `count`) plus `failures` (per-address error messages). If at least
one address succeeds the task completes with both arrays; if every lookup fails the task fails with the error detail.

## JSON-RPC endpoint

Send JSON-RPC 2.0 requests to `POST /a2a` with the A2A `A2A-Version: 1.0` header. Methods implemented:
`SendMessage`, `GetTask`, `ListTasks`, `CancelTask`. Unsupported capabilities return the A2A error codes:
`-32004` for streaming and extended card requests, `-32003` for push notification configuration, `-32001` for unknown
tasks, `-32002` for canceling a finished task, `-32009` for an unsupported `A2A-Version`.

Single lookup example:

```bash
curl -s -X POST http://127.0.0.1:8787/a2a \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "msg-1",
        "role": "ROLE_USER",
        "parts": [
          {"data": {"ipAddress": "8.8.8.8", "maxResults": 3}}
        ]
      }
    }
  }'
```

The response is `{"result": {"task": {...}}}` with `status.state` set to `TASK_STATE_COMPLETED` and the record in
`artifacts[0].parts[0].data`. A plain-text part also works: `"Look up 1.1.1.1"` maps to `ipAddress=1.1.1.1`, and
`"Bulk lookup 8.8.8.8, 1.1.1.1 and 2001:4860:4860::8888"` maps to `ipwho.batch_lookup`. Add
`configuration.returnImmediately: true` to return the task before the Actor finishes, then poll `GetTask` or call
`CancelTask`.

Batch example:

```json
{"jsonrpc":"2.0","id":2,"method":"SendMessage","params":{"message":{"messageId":"msg-2","role":"ROLE_USER","parts":[{"data":{"skill":"ipwho.batch_lookup","ipAddresses":["8.8.8.8","1.1.1.1"],"maxResults":3}}]}}}
```

A task is kept in process memory (last 500 tasks) and is not persisted across restarts. Use `historyLength` and
`includeArtifacts` on `GetTask` and `ListTasks` to control response size.

## Deploying

Run behind an HTTPS reverse proxy and set `A2A_PUBLIC_URL` to the public origin. Set `A2A_BEARER_TOKEN` whenever the
endpoint is reachable from the public internet, because every successful lookup runs the paid Apify Actor on the
server's Apify account.

The Actor bills pay-per-event: `$0.00005` per run start and `$0.003` per record on the Apify Free plan, with lower
per-event rates on higher Apify plans. Batch tasks run one Actor per address, so a full 10-address batch costs roughly
ten start fees plus one result fee per resolved address. Live pricing is always on the
[product page](https://apify.com/benthepythondev/ipwho-is-lookup-scraper).

The container can be built and run directly:

```bash
docker build -t apify-ipwho-a2a .
docker run --rm -e APIFY_TOKEN=... -e A2A_PUBLIC_URL=https://your-agent-host.example -p 8787:8787 apify-ipwho-a2a
```

## FAQ

### What does this agent return?

It returns the normalized ipwho.is record for an IP address: address type, continent, country, region, city, latitude,
longitude, EU flag, postal code, calling code, capital, borders, flag image, ASN, organization, ISP, timezone, source and
scrape timestamp. It does not guess missing values; unavailable fields are null.

### Which IP versions are supported?

Valid IPv4 and IPv6 addresses are accepted. IPv6 input is canonicalized before the Actor runs. Hostnames, CIDR ranges and
malformed addresses return a `-32602` invalid parameters error.

### Do I need an Apify account?

The server needs an `APIFY_TOKEN` because it runs the paid Actor on your Apify account. Callers of the A2A endpoint do
not need their own token unless you set `A2A_BEARER_TOKEN` on the server.

### Why did a lookup return success false?

ipwho.is can return `success: false` for private, reserved or unknown addresses. The record still carries the queried IP
and `scraped_at`, so downstream code can tell a resolved lookup from an unresolved one.

### How do I get support?

Open an issue on the GitHub repository with the task ID, an example input and the response you expected. Do not post API
tokens or personal credentials in a public issue.

## Independent project

This is an independent wrapper around the public Apify Actor. It is not endorsed by Apify or ipwho.is.
