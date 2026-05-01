"""
Plain asyncua client — NO OpenTelemetry code.

Run with auto-instrumentation:
    opentelemetry-instrument \
        --traces_exporter console \
        --metrics_exporter none \
        --logs_exporter none \
        --service_name prosys-sampler \
        python ~/prosys_plain_client.py
"""

import asyncio
import logging

from asyncua import Client, ua

ENDPOINT = "opc.tcp://localhost:53530/OPCUA/SimulationServer"

# BrowseNames we want to read under Objects -> Simulation.
# These match what the Prosys "Objects" tab shows.
WANTED_BROWSE_NAMES = ("Counter", "Random", "Sinusoid")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("prosys-client")


async def _find_simulation_folder(client: Client):
    """Return the 'Simulation' folder node under Objects, or None."""
    objects = client.nodes.objects
    for child in await objects.get_children():
        try:
            bname = await child.read_browse_name()
        except Exception:  # noqa: BLE001
            continue
        if bname.Name == "Simulation":
            return child
    return None


async def _discover_simulation_nodes(client: Client) -> dict:
    """
    Return a dict of {BrowseName: Node} for variables under Simulation.
    Logs the actual NodeIds so you can see what Prosys is using.
    """
    sim = await _find_simulation_folder(client)
    if sim is None:
        log.warning("No 'Simulation' folder found under Objects.")
        return {}

    log.info("Simulation folder NodeId: %s", sim.nodeid.to_string())

    discovered: dict = {}
    for child in await sim.get_children():
        try:
            bname = await child.read_browse_name()
        except Exception:  # noqa: BLE001
            continue
        log.info("  found: %-20s -> %s", bname.Name, child.nodeid.to_string())
        discovered[bname.Name] = child
    return discovered


async def _log_server_endpoints(client: Client) -> None:
    """
    Explicitly enumerate all endpoints exposed by the server BEFORE connecting
    to the session. This opens a temporary secure channel, calls GetEndpoints,
    then cleans up. Triggers the opcua.discover_endpoints instrumentation span
    with one event per discovered endpoint (security policy, mode, cert
    fingerprint, transport profile, application identity).
    """
    try:
        endpoints = await client.connect_and_get_server_endpoints()
    except Exception as exc:  # noqa: BLE001
        log.warning("Endpoint discovery failed: %s", exc)
        return

    log.info("Server exposes %d endpoint(s):", len(endpoints))
    for idx, ep in enumerate(endpoints):
        policy = (ep.SecurityPolicyUri or "").rsplit("#", 1)[-1] or "Unknown"
        mode = getattr(ep.SecurityMode, "name", str(ep.SecurityMode))
        log.info(
            "  [%02d] %s | policy=%s | mode=%s | level=%s",
            idx,
            ep.EndpointUrl,
            policy,
            mode,
            ep.SecurityLevel,
        )


async def main() -> None:
    client = Client(url=ENDPOINT)
    client.session_timeout = 30_000

    # --- 0. Endpoint discovery (BEFORE connect) ---
    # Exercises Client.connect_and_get_server_endpoints → emits
    # opcua.discover_endpoints span with per-endpoint events.
    await _log_server_endpoints(client)

    async with client:
        # --- 1. Core namespace read (works today, proves instrumentation) ---
        current_time = await client.get_node("i=2258").read_value()
        log.info("Server time: %s", current_time)

        # --- 2. Discover the real simulation NodeIds ---
        sim_nodes = await _discover_simulation_nodes(client)

        # --- 3. Read whichever ones we actually found ---
        for name in WANTED_BROWSE_NAMES:
            node = sim_nodes.get(name)
            if node is None:
                log.warning("%s not found — skipping.", name)
                continue
            try:
                value = await node.read_value()
                log.info("%-10s (%s) = %s", name, node.nodeid.to_string(), value)
            except Exception as exc:  # noqa: BLE001
                log.warning("%s read failed: %s", name, exc)

        # --- 4. Method call — browse for any Method under Objects ---
        try:
            parent, method = await _find_first_method(client.nodes.objects, max_depth=3)
            if method is not None:
                bname = await method.read_browse_name()
                log.info("Calling method: %s (%s)", bname.Name, method.nodeid.to_string())
                result = await parent.call_method(method)
                log.info("Method result: %s", result)
            else:
                log.info("No callable method discovered.")
        except Exception as exc:  # noqa: BLE001
            log.warning("Method call skipped (%s)", exc)


async def _find_first_method(root, max_depth: int = 3):
    """
    BFS for methods under `root`. Returns (parent, method) for the
    first method that takes zero input arguments; falls back to the
    first method found if none are argument-free.
    """
    frontier = [(root, 0)]
    any_method: tuple | None = None

    while frontier:
        node, depth = frontier.pop(0)
        try:
            children = await node.get_children()
        except Exception:  # noqa: BLE001
            continue
        for child in children:
            try:
                node_class = await child.read_node_class()
            except Exception:  # noqa: BLE001
                continue
            if node_class == ua.NodeClass.Method:
                if any_method is None:
                    any_method = (node, child)
                if await _method_has_no_input_args(child):
                    return node, child  # prefer this
            elif depth < max_depth:
                frontier.append((child, depth + 1))

    return any_method if any_method else (None, None)


async def _method_has_no_input_args(method_node) -> bool:
    """True if the method's InputArguments property is absent or empty."""
    try:
        props = await method_node.get_properties()
    except Exception:  # noqa: BLE001
        return False
    for prop in props:
        try:
            name = (await prop.read_browse_name()).Name
        except Exception:  # noqa: BLE001
            continue
        if name == "InputArguments":
            try:
                args = await prop.read_value()
            except Exception:  # noqa: BLE001
                return False
            return not args  # [] or None → no args required
    return True  # no InputArguments property → takes no args


if __name__ == "__main__":
    asyncio.run(main())