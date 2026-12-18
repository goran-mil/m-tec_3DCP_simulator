"""Web UI section that looks like the machine's control panel.

Buttons, selector switches and the potentiometer call the model's panel_*
methods; lamps, the display and the machine view show the tag values.
Element names follow the wiring diagram (SPlan duo-mix 3DCP+). The layout is
NOT the real panel layout. The panel only acts in auto mode.
"""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

from .model import DIAL_MAX, MixerModel

LAMP_OFF = "#4b5563"  # unlit lamp
GREEN, AMBER, BLUE = "#4ade80", "#fbbf24", "#38bdf8"


class _Lamp:
    """A round control lamp, lit while a condition is TRUE."""

    def __init__(self, lit: Callable[[], bool], color: str, label: str = "") -> None:
        self.lit = lit
        self.color = color
        self.state: bool | None = None
        with ui.column().classes("items-center gap-1"):
            self.element = ui.element("div").classes("w-5 h-5 rounded-full border-2 border-gray-800")
            self.element.style(f"background-color: {LAMP_OFF}")
            if label:
                ui.label(label).classes("text-xs text-gray-800 text-center leading-tight")

    def update(self) -> None:
        state = bool(self.lit())
        if state != self.state:
            self.state = state
            if state:
                self.element.style(f"background-color: {self.color}; box-shadow: 0 0 10px 3px {self.color}")
            else:
                self.element.style(f"background-color: {LAMP_OFF}; box-shadow: none")


def build_panel(model: MixerModel, updaters: list[Callable[[], None]]) -> None:
    v = model.values
    lamps: list[_Lamp] = []
    controls: list = []  # disabled in manual mode

    def press(key: str) -> Callable[[], None]:
        return lambda: model.panel_press(key)

    def push_button(key: str, label: str, icon: str, lamp_tag: str | None, lamp_color: str) -> None:
        """Push button with its control lamp above it."""
        with ui.column().classes("items-center gap-1 w-24"):
            if lamp_tag:
                lamps.append(_Lamp(lambda: v[lamp_tag], lamp_color))
            else:
                ui.element("div").classes("h-5")
            button = ui.button(icon=icon, on_click=press(key)).props(f'round size=lg color=grey-9 aria-label="{label}"')
            button.tooltip(f"{label} (toggles on/off in local mode)")
            controls.append(button)
            ui.label(label).classes("text-xs font-bold text-gray-800 text-center leading-tight")

    with ui.card().classes("w-full bg-slate-300 border-4 border-slate-500 shadow-lg"):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Control panel duo-mix 3DCP+").classes("text-lg font-bold text-slate-800")
            ui.label(
                "Functions from the operating instructions and wiring diagram; layout and details are a best guess."
            ).classes("text-xs text-slate-600")
            manual_note = ui.label("Manual mode: panel disabled (switch on Auto mode)").classes(
                "bg-amber-400 text-black text-xs px-2 rounded font-bold"
            )

        with ui.row().classes("w-full items-stretch gap-4 no-wrap overflow-x-auto"):
            # --- power: display, control lamp, on/off, emergency stop -------------
            with ui.card().classes("bg-slate-200 items-center gap-2"):
                display = ui.label("").classes(
                    "bg-black text-red-500 font-mono font-bold text-5xl px-3 py-1 rounded w-44 text-right "
                    "whitespace-pre tracking-widest border-4 border-gray-700"
                )
                display.tooltip("4-digit display: error number, '6' = waiting for remote release, water value")
                with ui.row().classes("items-end gap-4"):
                    lamps.append(_Lamp(lambda: v["state_machine_on"], GREEN, "Control ON"))
                    with ui.column().classes("items-center gap-1 bg-gray-800 rounded-xl p-2"):
                        on = ui.button("I", on_click=_feedback(model.panel_on, "On refused: error cause present"))
                        on.props('round color=green-7 size=md aria-label="On"').tooltip("On (dual push button)")
                        off = ui.button("0", on_click=model.panel_off).props('round color=red-8 size=md aria-label="Off"')
                        off.tooltip("Off (dual push button)")
                        controls.extend([on, off])
                    with ui.column().classes("items-center gap-1"):
                        estop = ui.button("STOP", on_click=lambda: _toggle_estop(model)).classes(
                            "w-20 h-20 rounded-full border-8 border-yellow-400 font-bold"
                        )
                        estop.props('round color=red-9 unelevated aria-label="Emergency stop"')
                        estop.tooltip("Emergency stop chain (emergency_stop_ok, error 9). Click again to release.")
                        ui.label("Emergency stop").classes("text-xs font-bold text-gray-800")

            # --- selector switches ----------------------------------------------
            with ui.card().classes("bg-slate-200 gap-3 justify-center"):
                ui.label("Selector local / remote").classes("text-xs font-bold text-gray-800")
                local_sel = ui.toggle(
                    {False: "REMOTE", True: "LOCAL"},
                    value=v["state_loc_remote"],
                    on_change=lambda e: model.panel_set_local(e.value),
                ).props("toggle-color=amber-7 color=grey-7 text-color=white")
                ui.label("Mixing pump on FC / mains").classes("text-xs font-bold text-gray-800")
                fc_sel = ui.toggle(
                    {True: "FC", False: "MAINS"},
                    value=v["state_mp_fc_net"],
                    on_change=lambda e: model.panel_set_fc(e.value),
                ).props("toggle-color=amber-7 color=grey-7 text-color=white")
                controls.extend([local_sel, fc_sel])

            # --- mixing pump ----------------------------------------------------
            with ui.card().classes("bg-slate-200 items-center"):
                ui.label("Mixing pump").classes("text-sm font-bold text-gray-800")
                with ui.row().classes("items-start gap-2 no-wrap"):
                    push_button("pump_fwd", "Forward", "rotate_right", "state_light_fc_fwd", GREEN)
                    push_button("pump_rwd", "Reverse", "rotate_left", "state_light_fc_rwd", AMBER)
                    with ui.column().classes("items-center gap-1"):
                        knob = ui.knob(
                            v["dial_value_mixingpump"] / DIAL_MAX * 100,
                            min=0,
                            max=100,
                            step=1,
                            show_value=True,
                            on_change=lambda e: model.panel_set_dial(e.value),
                        ).props('size=80px color=grey-9 track-color=grey-5 font-size=16px')
                        knob.tooltip("Potentiometer: pump speed in local mode on FC (dial_value_mixingpump)")
                        controls.append(knob)
                        ui.label("Speed %").classes("text-xs font-bold text-gray-800")

            # --- mixer and water ------------------------------------------------
            with ui.card().classes("bg-slate-200 items-center"):
                ui.label("Mixer and water").classes("text-sm font-bold text-gray-800")
                with ui.row().classes("items-start gap-2 no-wrap"):
                    push_button("mixer", "Mixer", "blender", "state_light_mixer", GREEN)
                    push_button("waterpump", "Water pump", "water_drop", "state_light_waterpump", BLUE)
                    push_button("valve", "Water flow (solenoid valve)", "water", "state_light_solenoidvalve", BLUE)
                    with ui.column().classes("items-center gap-1 w-28"):
                        lamps.append(_Lamp(lambda: v["state_light_waterset_on"], AMBER))
                        with ui.row().classes("gap-1 no-wrap bg-gray-800 rounded-full p-1"):
                            down = ui.button(icon="remove", on_click=press("water_down")).props('round color=grey-9 aria-label="Water set value down"')
                            up = ui.button(icon="add", on_click=press("water_up")).props('round color=grey-9 aria-label="Water set value up"')
                            controls.extend([down, up])
                        ui.label("Water set value −/+").classes("text-xs font-bold text-gray-800 text-center")
                    with ui.column().classes("items-center gap-1 w-20 pt-1"):
                        lamps.append(_Lamp(lambda: v["state_light_wetmaterialprobe"], GREEN))
                        ui.label("Wet material probe").classes("text-xs font-bold text-gray-800 text-center")

            # --- machine view ---------------------------------------------------
            with ui.card().classes("bg-slate-200 min-w-56 gap-1"):
                ui.label("Machine").classes("text-sm font-bold text-gray-800")
                ui.label("Pump hopper (wet material)").classes("text-xs text-gray-700")
                hopper = ui.linear_progress(value=0, show_value=False, size="18px").props("color=brown-5 rounded")
                values = ui.label("").classes("font-mono text-sm whitespace-pre text-gray-900")
                mode = ui.label("").classes("text-xs text-gray-700")

    last: dict[str, object] = {}

    def changed(key: str, value) -> bool:
        if last.get(key) == value:
            return False
        last[key] = value
        return True

    def update() -> None:
        for lamp in lamps:
            lamp.update()
        text = model.display_text().rjust(4)
        if changed("display", text):
            display.set_text(text)
        if changed("auto", model.auto_mode):
            for control in controls:
                control.enable() if model.auto_mode else control.disable()
            manual_note.set_visibility(not model.auto_mode)
        if changed("local", v["state_loc_remote"]):
            local_sel.set_value(v["state_loc_remote"])
        if changed("fc", v["state_mp_fc_net"]):
            fc_sel.set_value(v["state_mp_fc_net"])
        dial = round(v["dial_value_mixingpump"] / DIAL_MAX * 100)
        if changed("dial", dial) and round(knob.value or 0) != dial:
            knob.set_value(dial)
        estop_pressed = not v["emergency_stop_ok"]
        if changed("estop", estop_pressed):
            estop.set_text("PRESSED" if estop_pressed else "STOP")

        level = round(model.hopper_level)
        if changed("hopper", level):
            hopper.set_value(level / 100)
        speed = 100 * v["actual_value_mixingpump"] / model.scale.mixingpump_raw_max
        text = (
            f"Hopper    {level:5d} %\n"
            f"Pump      {speed:5.0f} %\n"
            f"Pressure  {v['actual_value_pressure']:5.1f} bar\n"
            f"Water     {v['actual_value_water_flow']:5.0f} l/h"
        )
        if changed("values", text):
            values.set_text(text)
        if v["state_loc_remote"]:
            mode_text = f"Local operation, water set value {model.local_water_setpoint:.0f} l/h"
        else:
            mode_text = "Remote operation (PLC): " + ("running" if model.remote_run else "waiting for Remote_start")
        if changed("mode", mode_text):
            mode.set_text(mode_text)

    updaters.append(update)


def _feedback(action: Callable[[], bool], refused: str) -> Callable[[], None]:
    def run() -> None:
        if not action():
            ui.notify(refused, type="warning")

    return run


def _toggle_estop(model: MixerModel) -> None:
    if model.is_active("emergency_stop"):
        model.clear("emergency_stop")
    else:
        model.trigger("emergency_stop")
