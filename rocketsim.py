

import streamlit as st
import plotly.graph_objects as go
from dataclasses import dataclass, field
from typing import List, Dict, Optional


@dataclass
class Task:
    name: str
    priority: float
    power_cost: float
    duration: int
    earliest_start: int
    deadline: int
    reward: float
    conditions: Dict[str, bool]
    remaining: int = field(init=False)
    status: str = field(default="PENDING")

    def __post_init__(self):
        self.remaining = self.duration


class OrbitModel:
    def __init__(self, period_seconds: int):
        self.period = period_seconds

    def phase(self, t: int) -> float:
        return (t % self.period) / self.period * 360.0

    def is_sunlight(self, t: int) -> bool:
        return self.phase(t) < 180.0

    def target_visible(self, t: int) -> bool:
        return 60.0 < self.phase(t) < 140.0


class PowerSystem:
    def __init__(self, max_battery: float, initial_battery: float, safe_threshold: float):
        self.max_battery = max_battery
        self.battery = initial_battery
        self.safe_threshold = safe_threshold

    def update(self, sunlight: bool, load: float, solar_rate: float, dt: int):
        if sunlight:
            self.battery += solar_rate * dt
        self.battery -= load * dt / 100.0
        self.battery = max(0.0, min(self.max_battery, self.battery))

    def safe_mode(self) -> bool:
        return self.battery < self.safe_threshold


class MissionPlanner:
    def __init__(self, orbit: OrbitModel, power: PowerSystem, cfg: Dict):
        self.orbit = orbit
        self.power = power
        self.cfg = cfg

    def feasible(self, task: Task, current_time: int) -> bool:
        if current_time < task.earliest_start or current_time > task.deadline:
            return False
        if task.conditions.get("sunlight", False) and not self.orbit.is_sunlight(current_time):
            return False
        if task.conditions.get("target_visible", False) and not self.orbit.target_visible(current_time):
            return False
        if self.power.battery < task.power_cost * 1.2:
            return False
        return True

    def score(self, task: Task, current_time: int) -> float:
        time_pressure = max(0.0, (task.deadline - current_time) / task.deadline)
        return (
            self.cfg["PRIORITY_WEIGHT"] * task.priority
            + task.reward
            - self.cfg["POWER_WEIGHT"] * task.power_cost
            - self.cfg["TIME_WEIGHT"] * time_pressure
        )

    def explain(self, task: Task, current_time: int) -> str:
        return (
            f"Priority={task.priority}, "
            f"Reward={task.reward}, "
            f"PowerCost={task.power_cost}, "
            f"Score={round(self.score(task, current_time), 2)}"
        )

    # ✅ FIXED METHOD
    def select(self, tasks: List[Task], current_time: int) -> Optional[Task]:
        candidates = [
            task for task in tasks
            if task.status == "PENDING" and self.feasible(task, current_time)
        ]
        return (
            max(candidates, key=lambda task: self.score(task, current_time))
            if candidates else None
        )


# ============================================================
# EXECUTOR
# ============================================================

class Executor:
    def __init__(self):
        self.active_task: Optional[Task] = None

    def step(self, task: Optional[Task], dt: int):
        if self.active_task and self.active_task.remaining <= 0:
            self.active_task.status = "DONE"
            self.active_task = None

        if not self.active_task and task:
            task.status = "RUNNING"
            self.active_task = task

        if self.active_task:
            self.active_task.remaining -= dt


# ============================================================
# SIMULATOR
# ============================================================

class Simulator:
    def __init__(self, cfg: Dict):
        self.cfg = cfg
        self.time = 0

        self.orbit = OrbitModel(cfg["ORBIT_PERIOD"])
        self.power = PowerSystem(
            cfg["MAX_BATTERY"],
            cfg["INITIAL_BATTERY"],
            cfg["SAFE_MODE_THRESHOLD"]
        )

        self.planner = MissionPlanner(self.orbit, self.power, cfg)
        self.executor = Executor()
        self.tasks = self._init_tasks()
        self.history = []

    def _init_tasks(self) -> List[Task]:
        return [
            Task("Earth Imaging", 0.9, 10, 200, 300, 2000, 40,
                 {"sunlight": True, "target_visible": True}),
            Task("Downlink", 0.7, 8, 150, 500, 2500, 30, {}),
            Task("Battery Balancing", 0.6, 2, 300, 0, 4000, 20, {}),
            Task("Thermal Check", 0.5, 1, 100, 0, 5000, 10, {}),
        ]

    def step(self):
        sunlight = self.orbit.is_sunlight(self.time)
        selected = self.planner.select(self.tasks, self.time)
        self.executor.step(selected, self.cfg["TIME_STEP"])

        load = selected.power_cost if selected and selected.status == "RUNNING" else 0.0
        self.power.update(
            sunlight,
            load,
            self.cfg["SOLAR_CHARGE_RATE"],
            self.cfg["TIME_STEP"]
        )

        self.history.append({
            "Time (s)": self.time,
            "Battery (%)": round(self.power.battery, 2),
            "Sunlight": sunlight,
            "Task": self.executor.active_task.name if self.executor.active_task else "IDLE"
        })

        self.time += self.cfg["TIME_STEP"]


# ============================================================
# CONFIG UI
# ============================================================

class MissionConfigUI:
    def __init__(self):
        if "config" not in st.session_state:
            st.session_state.config = {
                "TIME_STEP": 10,
                "MAX_BATTERY": 100.0,
                "INITIAL_BATTERY": 80.0,
                "SAFE_MODE_THRESHOLD": 20.0,
                "SOLAR_CHARGE_RATE": 0.04,
                "ORBIT_PERIOD": 5400,
                "PRIORITY_WEIGHT": 1.5,
                "POWER_WEIGHT": 0.8,
                "TIME_WEIGHT": 1.2,
            }

    def render(self):
        cfg = st.session_state.config
        st.sidebar.header("Mission Configuration")

        with st.sidebar.expander("Simulation"):
            cfg["TIME_STEP"] = st.slider("Time Step (s)", 1, 60, cfg["TIME_STEP"])

        with st.sidebar.expander("Power System"):
            cfg["MAX_BATTERY"] = st.slider("Max Battery (%)", 10.0, 200.0, cfg["MAX_BATTERY"])
            cfg["INITIAL_BATTERY"] = st.slider("Initial Battery (%)", 0.0, cfg["MAX_BATTERY"], cfg["INITIAL_BATTERY"])
            cfg["SAFE_MODE_THRESHOLD"] = st.slider("Safe Mode Threshold (%)", 0.0, 50.0, cfg["SAFE_MODE_THRESHOLD"])
            cfg["SOLAR_CHARGE_RATE"] = st.slider("Solar Charge Rate", 0.0, 0.2, cfg["SOLAR_CHARGE_RATE"])

        with st.sidebar.expander("Orbit"):
            cfg["ORBIT_PERIOD"] = st.slider("Orbit Period (s)", 1000, 12000, cfg["ORBIT_PERIOD"])

        with st.sidebar.expander("Planner Behavior"):
            cfg["PRIORITY_WEIGHT"] = st.slider("Priority Weight", 0.0, 3.0, cfg["PRIORITY_WEIGHT"])
            cfg["POWER_WEIGHT"] = st.slider("Power Penalty", 0.0, 3.0, cfg["POWER_WEIGHT"])
            cfg["TIME_WEIGHT"] = st.slider("Time Urgency", 0.0, 3.0, cfg["TIME_WEIGHT"])

        if st.sidebar.button("Reset Mission"):
            st.session_state.sim = Simulator(cfg)


# ============================================================
# UI
# ============================================================

class MissionUI:
    def __init__(self, sim: Simulator):
        self.sim = sim

    def render(self):
        st.set_page_config(layout="wide")
        st.title("Autonomous Mission Planning System")

        if self.sim.power.safe_mode():
            st.error("⚠ SAFE MODE: Battery Critical")
        elif self.sim.executor.active_task:
            st.success(f"Executing: {self.sim.executor.active_task.name}")
            st.caption(self.sim.planner.explain(self.sim.executor.active_task, self.sim.time))
        else:
            st.info("Idle – No feasible task")

        col1, col2 = st.columns(2)
        with col1:
            self.render_power()
        with col2:
            self.render_orbit()

        self.render_timeline()
        self.render_tasks()

    def render_power(self):
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=[h["Time (s)"] for h in self.sim.history],
            y=[h["Battery (%)"] for h in self.sim.history],
            name="Battery (%)"
        ))
        st.plotly_chart(fig, width="stretch")

    def render_orbit(self):
        st.metric("Orbit Phase (deg)", round(self.sim.orbit.phase(self.sim.time), 2))
        st.metric("Sunlight", self.sim.orbit.is_sunlight(self.sim.time))
        st.metric("Target Visible", self.sim.orbit.target_visible(self.sim.time))

    def render_timeline(self):
        st.subheader("Recent Timeline")
        st.table(self.sim.history[-10:])

    def render_tasks(self):
        st.subheader("Task Queue")
        for task in self.sim.tasks:
            st.write(f"{task.name} | {task.status} | Remaining: {task.remaining}")


# ============================================================
# MAIN
# ============================================================

def main():
    MissionConfigUI().render()

    if "sim" not in st.session_state:
        st.session_state.sim = Simulator(st.session_state.config)

    sim = st.session_state.sim

    if st.button("Advance Simulation Step"):
        sim.step()

    MissionUI(sim).render()


if __name__ == "__main__":
    main()
