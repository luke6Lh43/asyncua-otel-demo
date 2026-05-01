# asyncua OpenTelemetry Demo

Reference client for testing OpenTelemetry auto-instrumentation for [`asyncua`](https://github.com/FreeOpcUa/opcua-asyncio) (the Python OPC UA library). Produces a complete distributed trace of an OPC UA client lifecycle — from pre-connect endpoint discovery through session handshake, node operations, and disconnect — viewable in Jaeger or any OTLP-compatible backend.

Companion to the `opentelemetry-instrumentation-asyncua` package currently being developed on a feature branch of my fork of [`opentelemetry-python-contrib`](https://github.com/open-telemetry/opentelemetry-python-contrib).

🔗 **Instrumentation source:** [luke6Lh43/opentelemetry-python-contrib @ `add-asyncua-instrumentation`](https://github.com/luke6Lh43/opentelemetry-python-contrib/tree/add-asyncua-instrumentation/instrumentation/opentelemetry-instrumentation-asyncua)

## What Gets Traced

When you run the client with OpenTelemetry auto-instrumentation enabled, you will see a single unified trace containing:

    opcua.client (workflow root)
    ├── opcua.discover_endpoints
    │   ├── opcua.open_secure_channel
    │   └── opcua.get_endpoints             ← per-endpoint events
    │                                         (security policies, certs, app identity)
    └── opcua.session
        ├── opcua.connect
        │   ├── opcua.open_secure_channel   ← handshake decomposition
        │   ├── opcua.create_session
        │   └── opcua.activate_session
        ├── opcua.read × N                  ← node value reads
        ├── opcua.call_method                ← with error capture
        └── opcua.disconnect

Each span carries rich attributes: security policy URIs, security modes, certificate fingerprints (SHA-256 prefix), hashed authentication tokens, node identifiers, namespace indices, and server application metadata.

## Prerequisites

- **Python 3.10+**
- **Prosys OPC UA Simulation Server** (free edition) — or any OPC UA server of your choice. A free trial/edition is available from the [Prosys OPC download page](https://www.prosysopc.com/products/opc-ua-simulation-server/). You may need to provide an email address or contact their sales team to receive the download link.
- **[Jaeger](https://www.jaegertracing.io/download/)** with OTLP/gRPC receiver — or any OTLP-compatible trace backend

## Installation

### Step 1: Clone this demo

~~~bash
git clone https://github.com/luke6Lh43/asyncua-otel-demo.git
cd asyncua-otel-demo

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -r requirements.txt
~~~

### Step 2: Install the instrumentation package (from fork)

The `opentelemetry-instrumentation-asyncua` package is not yet on PyPI. Install it directly from the feature branch of my fork:

~~~bash
git clone -b add-asyncua-instrumentation \
  https://github.com/luke6Lh43/opentelemetry-python-contrib.git

pip install -e ./opentelemetry-python-contrib/instrumentation/opentelemetry-instrumentation-asyncua
~~~

Verify the install:

~~~bash
python -c "from opentelemetry.instrumentation.asyncua import AsyncuaInstrumentor; print('OK')"
~~~

## Running the Demo

### 1. Start the OPC UA server

Launch the Prosys OPC UA Simulation Server. By default it exposes an endpoint at `opc.tcp://<hostname>:53530/OPCUA/SimulationServer`.

Update the endpoint URL in `prosys_plain_client.py` if yours differs.

> **Note:** The free edition of the Prosys OPC UA Simulation Server can be requested from the [Prosys OPC website](https://www.prosysopc.com/products/opc-ua-simulation-server/). Access may require submitting an email address or contacting their sales team — the download link is then provided by email.

### 2. Start Jaeger

~~~bash
docker run --rm -d --name jaeger \
  -p 16686:16686 \
  -p 4317:4317 \
  jaegertracing/jaeger:latest
~~~

Jaeger UI: http://localhost:16686

### 3. Run the client with auto-instrumentation

~~~bash
export OTEL_SERVICE_NAME=prosys-sampler
export OTEL_TRACES_EXPORTER=otlp
export OTEL_METRICS_EXPORTER=none
export OTEL_LOGS_EXPORTER=none
export OTEL_EXPORTER_OTLP_PROTOCOL=grpc
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317

opentelemetry-instrument python prosys_plain_client.py
~~~

### 4. View the trace

Open Jaeger at http://localhost:16686, select the `prosys-sampler` service, and click **Find Traces**. Click the `opcua.client` trace to see the full waterfall.

## Debugging: Console Exporter

To see trace JSON directly in your terminal without Jaeger:

~~~bash
export OTEL_TRACES_EXPORTER=console
opentelemetry-instrument python prosys_plain_client.py
~~~

## What the Client Does

`prosys_plain_client.py` performs:

1. **Endpoint discovery** via `connect_and_get_server_endpoints()` — enumerates all endpoints with their security policies, modes, certificates, and supported user token types.
2. **Connection** (default unsecured policy) to the Prosys simulation server.
3. **Browse** the ObjectsFolder for simulation nodes in namespace 3.
4. **Multiple reads** of simulation variables (Counter, Random, Sawtooth, Sinusoid, Square, Triangle).
5. **Method call** on a non-implemented method to demonstrate error capture (produces a span with `ERROR` status).
6. **Clean disconnect**.

## Expected Output

You should see a single trace with approximately 21 spans, ~400 ms total duration, rooted at `opcua.client`, with all discovery and session activity nested beneath it.

## Status

This demo accompanies active upstream contribution work. The `opentelemetry-instrumentation-asyncua` package is being prepared for a pull request to [`opentelemetry-python-contrib`](https://github.com/open-telemetry/opentelemetry-python-contrib). Once merged and released on PyPI, the installation step above will simplify to a single `pip install opentelemetry-instrumentation-asyncua`.

## References

- [OpenTelemetry Python Contrib](https://github.com/open-telemetry/opentelemetry-python-contrib)
- [asyncua](https://github.com/FreeOpcUa/opcua-asyncio) — the OPC UA Python library being instrumented
- [OPC UA Specification](https://opcfoundation.org/about/opc-technologies/opc-ua/)
- [Prosys OPC UA Simulation Server](https://www.prosysopc.com/products/opc-ua-simulation-server/)
- [Jaeger Tracing](https://www.jaegertracing.io/)