"""OPC UA server tested with an asyncua client, the way the PLC uses it."""

import asyncio
import socket

import pytest
from asyncua import Client, ua

from simulator.config import Config
from simulator.model import MixerModel
from simulator.opcua_server import VARIANT_TYPES, MixerOpcUaServer
from simulator.tags import GVL_NODE_ID, NAMESPACE_URI, NODE_ID_PREFIX, PLC_TAGS, PLC_WRITTEN, TAGS


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
async def sim():
    cfg = Config()
    cfg.opcua.bind_host = "127.0.0.1"
    cfg.opcua.advertised_host = "127.0.0.1"
    cfg.opcua.port = free_port()
    cfg.simulation.tick_s = 0.05
    model = MixerModel(cfg)
    server = MixerOpcUaServer(cfg, model)
    await server.start()
    try:
        yield cfg, model, server
    finally:
        await server.stop()


@pytest.fixture
async def client(sim):
    cfg, _, _ = sim
    async with Client(cfg.endpoint_url, timeout=5) as c:
        yield c


async def node(c: Client, name: str):
    idx = await c.get_namespace_index(NAMESPACE_URI)
    return c.get_node(ua.NodeId(NODE_ID_PREFIX + name, idx))


async def test_endpoint_is_security_none_anonymous(sim, client):
    cfg, _, _ = sim
    endpoints = await client.get_endpoints()
    assert all(e.SecurityPolicyUri.endswith("#None") for e in endpoints)
    assert any(t.TokenType == ua.UserTokenType.Anonymous for e in endpoints for t in e.UserIdentityTokens)
    assert endpoints[0].EndpointUrl == cfg.endpoint_url


async def test_all_97_nodes_exist_with_correct_types(client):
    for tag in PLC_TAGS:
        n = await node(client, tag.name)
        assert await n.read_data_type_as_variant_type() == VARIANT_TYPES[tag.dtype], tag.name
        value = await n.read_data_value()
        assert value.Value.VariantType == VARIANT_TYPES[tag.dtype], tag.name


async def test_gvl_folder_node(client):
    idx = await client.get_namespace_index(NAMESPACE_URI)
    gvl = client.get_node(ua.NodeId(GVL_NODE_ID, idx))
    children = await gvl.get_children()
    assert len(children) == len(TAGS)


async def test_read_all_in_one_request(client):
    """The PLC reads the nodes with ReadList (several nodes per request)."""
    nodes = [await node(client, t.name) for t in PLC_TAGS]
    values = await client.read_values(nodes)
    assert len(values) == 97


async def test_plc_written_nodes_are_writable(sim, client):
    _, model, _ = sim
    values = {"Livebit2machine": True, "Remote_start": True, "set_value_mixingpump": 12345, "set_value_water_flow": 250.5}
    for name in PLC_WRITTEN:
        tag_type = VARIANT_TYPES[next(t.dtype for t in TAGS if t.name == name)]
        await (await node(client, name)).write_value(ua.Variant(values[name], tag_type))
    for name in PLC_WRITTEN:
        assert model.values[name] == pytest.approx(values[name]), name


async def test_status_nodes_are_read_only(client):
    n = await node(client, "Ready_for_operation")
    with pytest.raises(ua.UaStatusCodeError):
        await n.write_value(ua.Variant(True, ua.VariantType.Boolean))


async def test_livebit_toggles(client):
    n = await node(client, "Livebit2extern")
    first = await n.read_value()
    for _ in range(30):
        await asyncio.sleep(0.1)
        if await n.read_value() != first:
            return
    pytest.fail("Livebit2extern did not toggle within 3 s")


async def test_client_count(sim, client):
    _, model, _ = sim
    await asyncio.sleep(0.2)
    assert model.client_count == 1


async def test_start_stop_over_opcua(client):
    speed = await node(client, "set_value_mixingpump")
    start = await node(client, "Remote_start")
    mixer = await node(client, "aut_mixer")
    await speed.write_value(ua.Variant(20000, ua.VariantType.UInt16))
    await start.write_value(ua.Variant(True, ua.VariantType.Boolean))
    await asyncio.sleep(0.3)
    assert await mixer.read_value() is True
    await start.write_value(ua.Variant(False, ua.VariantType.Boolean))
    await asyncio.sleep(0.3)
    assert await mixer.read_value() is False


async def test_ui_change_visible_to_client(sim, client):
    _, model, _ = sim
    model.trigger("emergency_stop")
    await asyncio.sleep(0.2)
    assert await (await node(client, "emergency_stop_ok")).read_value() is False
    assert await (await node(client, "error_no")).read_value() == 9


async def test_headless_run_serves_and_stops_on_cancel():
    """--no-ui path: server runs until the task is cancelled (Ctrl+C), then stops."""
    from simulator.__main__ import run_headless

    cfg = Config()
    cfg.opcua.bind_host = "127.0.0.1"
    cfg.opcua.advertised_host = "127.0.0.1"
    cfg.opcua.port = free_port()
    cfg.simulation.tick_s = 0.05
    task = asyncio.create_task(run_headless(MixerOpcUaServer(cfg, MixerModel(cfg))))
    try:
        for _ in range(50):  # wait for the server to listen
            await asyncio.sleep(0.1)
            try:
                async with Client(cfg.endpoint_url, timeout=5) as c:
                    assert await (await node(c, "Remote_connected")).read_value() is True
                    break
            except OSError:
                continue
        else:
            pytest.fail("headless server did not start")
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    with pytest.raises(OSError):  # port closed after stop
        async with Client(cfg.endpoint_url, timeout=2):
            pass
