"""NiceGUI web UI: control panel, live values of every tag, manual set, alarm scenarios."""

from __future__ import annotations

import time
from collections.abc import Callable

from nicegui import ui

from .config import Config
from .model import SCENARIOS, MixerModel
from .panel import build_panel
from .opcua_server import MixerOpcUaServer
from .tags import BOOL, GROUPS, REAL, TAGS, Tag

REFRESH_S = 0.25  # UI refresh interval


def _format(tag: Tag, value) -> str:
    if tag.dtype == BOOL:
        return "TRUE" if value else "FALSE"
    if tag.dtype == REAL:
        return f"{value:.2f}"
    return str(value)


def _range_text(tag: Tag) -> str:
    if tag.range_min is None:
        return ""
    return f"{tag.range_min:g} … {tag.range_max:g}"


def build_ui(config: Config, model: MixerModel, server: MixerOpcUaServer) -> None:
    @ui.page("/")
    def index() -> None:
        updaters: list[Callable[[], None]] = []  # called every REFRESH_S

        # --- header ---------------------------------------------------------
        with ui.header().classes("items-center bg-slate-800 gap-4"):
            ui.label(config.web.title).classes("text-xl font-bold")
            ui.label(
                f"Only ONE of simulator and real mixer may be on the PLC network (same IP {config.opcua.advertised_host})!"
            ).classes("bg-amber-500 text-black px-2 py-1 rounded font-bold")

        # --- control panel of the machine (top) --------------------------------
        build_panel(model, updaters)

        # --- status and global controls --------------------------------------
        with ui.row().classes("w-full items-center gap-6"):
            ui.label(f"Endpoint: {config.endpoint_url}").classes("font-mono")
            clients = ui.badge("")
            heartbeat = ui.badge("")
            livebit = ui.badge("Livebit2extern")
            error = ui.badge("")

        def update_status() -> None:
            now = time.monotonic()
            count = model.client_count
            clients.set_text(f"Clients: {count}")
            clients.props(f"color={'positive' if count else 'grey'}")
            if count == 0:
                heartbeat.set_text("PLC heartbeat: no client")
                heartbeat.props("color=grey")
            elif model.heartbeat_alive(now):
                heartbeat.set_text("PLC heartbeat: alive")
                heartbeat.props("color=positive")
            else:
                heartbeat.set_text("PLC heartbeat: MISSING")
                heartbeat.props("color=negative")
            livebit.props(f"color={'positive' if model.values['Livebit2extern'] else 'grey'}")
            if model.values["error"]:
                error.set_text(f"ERROR {model.values['error_no']}")
                error.props("color=negative")
            else:
                error.set_text(f"No error (last: {model.values['last_errors']})")
                error.props("color=positive")

        updaters.append(update_status)

        with ui.row().classes("w-full items-center gap-6"):
            auto = ui.switch("Auto mode", value=model.auto_mode, on_change=lambda e: model.set_auto_mode(e.value))
            ui.switch(
                "Livebit2extern toggling",
                value=model.livebit_enabled,
                on_change=lambda e: setattr(model, "livebit_enabled", e.value),
            )
            ui.button("Reset error", on_click=lambda: _notify_reset(model.reset())).props("color=primary")
            ui.button("Restore healthy state", on_click=model.set_healthy_state).props("outline")
            ui.label("Auto mode off = manual: nothing changes unless set here (except the live bit).").classes("text-gray-500")
        updaters.append(lambda: auto.set_value(model.auto_mode))

        # --- alarm scenarios ---------------------------------------------------
        with ui.card().classes("w-full"):
            ui.label("Alarm scenarios (switch on = cause present; the error stays until 'Reset error')").classes(
                "font-bold"
            )
            with ui.row().classes("gap-6"):
                for scenario in SCENARIOS:
                    _scenario_switch(model, scenario, updaters)

        # --- tag groups ----------------------------------------------------------
        for group in GROUPS:
            tags = [t for t in TAGS if t.group == group]
            if not tags:
                continue
            with ui.expansion(f"{group} ({len(tags)})", value=True).classes("w-full border rounded"):
                with ui.grid(columns="minmax(16rem,auto) 7rem 13rem 5rem 8rem 7rem 1fr").classes(
                    "w-full items-center gap-x-4 gap-y-1"
                ):
                    for header in ("Tag", "Value", "Set", "Unit", "Range", "Access", "Description"):
                        ui.label(header).classes("font-bold text-gray-600")
                    for tag in tags:
                        _tag_row(model, tag, updaters)

        def refresh() -> None:
            for update in updaters:
                update()

        ui.timer(REFRESH_S, refresh)


def _notify_reset(done: bool) -> None:
    ui.notify("Error reset" if done else "Reset refused: a cause is still present", type="positive" if done else "warning")


def _scenario_switch(model: MixerModel, scenario, updaters: list) -> None:
    def on_change(e) -> None:
        if e.value == model.is_active(scenario.key):
            return  # value set by the refresh, not by the user
        if e.value:
            model.trigger(scenario.key)
        else:
            model.clear(scenario.key)

    switch = ui.switch(f"{scenario.label} [{scenario.error_no}]", value=model.is_active(scenario.key), on_change=on_change)
    updaters.append(lambda: switch.set_value(model.is_active(scenario.key)))


def _tag_row(model: MixerModel, tag: Tag, updaters: list) -> None:
    name_label = ui.label(tag.name).classes("font-mono")
    value_label = ui.label("").classes("font-mono")

    last = {"text": None}

    def update() -> None:
        value = model.values[tag.name]
        text = _format(tag, value)
        if text == last["text"]:
            return  # unchanged: send nothing to the browser
        last["text"] = text
        value_label.set_text(text)
        if tag.dtype == BOOL:
            value_label.classes(replace="font-mono " + ("text-green-700 font-bold" if value else "text-gray-500"))

    updaters.append(update)

    # Set control: bools toggle, numbers via input + Enter / button
    if tag.dtype == BOOL:
        ui.button("Toggle", on_click=lambda: model.set_from_ui(tag.name, not model.values[tag.name])).props(
            "dense outline size=sm"
        ).classes("justify-self-start px-2")
    else:
        with ui.row().classes("items-center gap-1 no-wrap"):
            number = ui.number(placeholder="new value", format="%.2f" if tag.dtype == REAL else "%d").props(
                "dense outlined"
            ).classes("w-28")

            def apply() -> None:
                if number.value is not None:
                    model.set_from_ui(tag.name, number.value)
                    number.set_value(None)

            number.on("keydown.enter", apply)
            ui.button(icon="send", on_click=apply).props("dense flat size=sm")

    ui.label(tag.unit)
    ui.label(_range_text(tag)).classes("text-sm")
    with ui.row().classes("gap-1"):
        if tag.plc_writes:
            ui.badge("PLC writes", color="blue")
        elif tag.writable:
            ui.badge("writable", color="grey")
        else:
            ui.badge("read-only", color="grey-5").props("outline")
        if not tag.in_plc_table:
            ui.badge("extra", color="orange")
    ui.label(tag.description).classes("text-sm text-gray-600")
    name_label.tooltip(tag.node_id)
