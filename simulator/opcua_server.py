"""OPC UA server that looks like the mixer's CODESYS server to the PLC.

The address space is generated from tags.TAGS:
  Objects / GVL_OPC (ns=<idx>;s=|var|B-Fortis CC-Slim S04.Application.GVL_OPC)
            / <tag>  (ns=<idx>;s=|var|B-Fortis CC-Slim S04.Application.GVL_OPC.<tag>)
with <idx> the index of NAMESPACE_URI (the PLC resolves it at runtime).

Security policy None, anonymous login. The server binds to bind_host:port but
advertises advertised_host:port in its endpoint URL.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from asyncua import Server, ua
from asyncua.common.callback import CallbackType

from .config import Config
from .model import MixerModel
from .tags import BOOL, GVL_NODE_ID, NAMESPACE_URI, REAL, TAGS, TAGS_BY_NAME, UINT

log = logging.getLogger(__name__)

VARIANT_TYPES = {BOOL: ua.VariantType.Boolean, UINT: ua.VariantType.UInt16, REAL: ua.VariantType.Float}


class MixerOpcUaServer:
    def __init__(self, config: Config, model: MixerModel) -> None:
        self.config = config
        self.model = model
        self.server = Server()
        self.namespace_index: int | None = None
        self._node_ids: dict[str, ua.NodeId] = {}  # tag name -> NodeId
        self._names: dict[ua.NodeId, str] = {}  # NodeId -> tag name
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        cfg = self.config.opcua
        await self.server.init()
        self.server.set_endpoint(self.config.endpoint_url)  # advertised URL
        self.server.socket_address = (cfg.bind_host, cfg.port)  # where we listen
        self.server.set_server_name(cfg.server_name)
        await self.server.set_application_uri(cfg.application_uri)
        self.server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
        self.server.set_identity_tokens([ua.AnonymousIdentityToken])

        await self._build_address_space()
        self.server.subscribe_server_callback(CallbackType.PostWrite, self._on_post_write)

        await self.server.start()
        log.info(
            "OPC UA server listening on %s:%s, endpoint %s, namespace %s = %s",
            cfg.bind_host, cfg.port, self.config.endpoint_url, self.namespace_index, NAMESPACE_URI,
        )
        self._task = asyncio.create_task(self._run(), name="mixer-simulation")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self.server.stop()
        log.info("OPC UA server stopped")

    async def _build_address_space(self) -> None:
        idx = await self.server.register_namespace(NAMESPACE_URI)
        self.namespace_index = idx
        objects = self.server.nodes.objects
        gvl = await objects.add_object(ua.NodeId(GVL_NODE_ID, idx), ua.QualifiedName("GVL_OPC", idx))
        for tag in TAGS:
            node_id = ua.NodeId(tag.node_id, idx)
            variant = ua.Variant(self.model.values[tag.name], VARIANT_TYPES[tag.dtype])
            node = await gvl.add_variable(node_id, ua.QualifiedName(tag.name, idx), variant)
            await node.set_writable(tag.writable)
            self._node_ids[tag.name] = node_id
            self._names[node_id] = tag.name

    # --- client writes -------------------------------------------------------
    async def _on_post_write(self, event, _dispatcher=None) -> None:
        """Copy values written by clients into the model."""
        params = event.request_params
        results = event.response_params or []
        for write_value, status in zip(params.NodesToWrite, results):
            if write_value.AttributeId != ua.AttributeIds.Value or not status.is_good():
                continue
            name = self._names.get(write_value.NodeId)
            if name is not None and write_value.Value.Value is not None:
                self.model.client_write(name, write_value.Value.Value.Value)

    # --- cyclic -------------------------------------------------------------
    def client_count(self) -> int:
        """Number of open client sessions. Uses asyncua internals (kept in one place)."""
        return len(getattr(self.server.iserver, "_external_sessions", {}))

    async def _run(self) -> None:
        tick = self.config.simulation.tick_s
        while True:
            try:
                await self.step(time.monotonic())
            except Exception:  # keep the simulation alive, log the problem
                log.exception("simulation step failed")
            await asyncio.sleep(tick)

    async def step(self, now: float) -> None:
        """One simulation step: tick the model, copy changed values to the server."""
        self.model.client_count = self.client_count()
        self.model.tick(now)
        await self.flush()

    async def flush(self) -> None:
        """Write changed model values into the address space."""
        changed = self.model.pop_changed()
        if not changed:
            return
        stamp = datetime.now(timezone.utc)
        for name, value in changed.items():
            tag_type = VARIANT_TYPES[TAGS_BY_NAME[name].dtype]
            data_value = ua.DataValue(ua.Variant(value, tag_type), SourceTimestamp=stamp, ServerTimestamp=stamp)
            await self.server.write_attribute_value(self._node_ids[name], data_value)

