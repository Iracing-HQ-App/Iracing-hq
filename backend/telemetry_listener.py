"""PC Helper: iRacing UI launcher, iRacingSim64DX11.exe exit watcher, and passive 1-2 Hz pyirsdk listener."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

try:
    import irsdk  # type: ignore
except Exception:  # pragma: no cover
    irsdk = None


def is_iracing_sim_running() -> bool:
    """Detect whether iRacingSim64DX11.exe is currently running on Windows."""
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq iRacingSim64DX11.exe", "/NH"],
            text=True,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return "iRacingSim64DX11.exe" in out
    except Exception:
        return False


def launch_iracing_ui(install_dir: Path | str) -> bool:
    """Best-effort launch/focus of iRacing UI if installed."""
    base = Path(install_dir)
    candidates = [
        base / "ui" / "iRacingUI.exe",
        base / "iRacingUI.exe",
    ]
    for exe in candidates:
        if exe.exists():
            try:
                subprocess.Popen(
                    [str(exe)],
                    cwd=str(exe.parent),
                    creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                )
                return True
            except Exception:
                return False
    return False


class TelemetrySessionRecorder:
    """Passive 1-2 Hz pyirsdk shared-memory listener recording lap-by-lap timing, running order, and player incidents."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_round_id: int | None = None
        self._active_phase: str | None = None  # "practice" | "race"
        self._sim_was_seen: bool = False
        self._lap_records: list[dict[str, Any]] = []
        self._last_lap_by_idx: dict[int, int] = {}
        self._driver_map: dict[int, dict[str, Any]] = {}
        self._on_exit_callback: Callable[[int, str], None] | None = None

    def start(
        self,
        round_id: int,
        phase: str,
        on_sim_exit: Callable[[int, str], None] | None = None,
    ) -> None:
        self.stop()
        with self._lock:
            self._active_round_id = round_id
            self._active_phase = phase
            self._sim_was_seen = False
            self._lap_records = []
            self._last_lap_by_idx = {}
            self._driver_map = {}
            self._on_exit_callback = on_sim_exit
            self._stop_event.clear()

        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> list[dict[str, Any]]:
        self._stop_event.set()
        if (
            self._thread is not None
            and self._thread.is_alive()
            and self._thread is not threading.current_thread()
        ):
            self._thread.join(timeout=1.5)
        self._thread = None
        with self._lock:
            return list(self._lap_records)

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active_round_id": self._active_round_id,
                "active_phase": self._active_phase,
                "sim_detected": self._sim_was_seen,
                "laps_recorded": len(self._lap_records),
                "records": list(self._lap_records),
            }

    def _poll_sdk(self, ir: Any) -> None:
        if not ir.is_initialized and not ir.startup():
            return
        if not ir.is_connected:
            return

        # Refresh driver info mapping from SessionInfo
        try:
            dinfo = ir["DriverInfo"]
            if isinstance(dinfo, dict):
                for d in dinfo.get("Drivers", []):
                    idx = int(d.get("CarIdx", -1))
                    if idx >= 0:
                        self._driver_map[idx] = {
                            "driver_name": str(d.get("UserName") or f"Car {idx}"),
                            "cust_id": int(d.get("UserID") or 0),
                            "is_player": int(d.get("IsSpectator", 0)) == 0
                            and idx == int(ir["PlayerCarIdx"] or -1),
                        }
        except Exception:
            pass

        try:
            laps_completed = ir["CarIdxLapCompleted"] or []
            last_lap_times = ir["CarIdxLastLapTime"] or []
            positions = ir["CarIdxPosition"] or []
            player_idx = int(ir["PlayerCarIdx"] or -1)
            player_inc = int(ir["PlayerCarMyIncidentCount"] or 0)
        except Exception:
            return

        with self._lock:
            for car_idx, lap_num in enumerate(laps_completed):
                if lap_num is None or lap_num <= 0:
                    continue
                prev = self._last_lap_by_idx.get(car_idx, 0)
                if lap_num > prev:
                    self._last_lap_by_idx[car_idx] = int(lap_num)
                    lt = (
                        float(last_lap_times[car_idx])
                        if car_idx < len(last_lap_times) and last_lap_times[car_idx]
                        else -1.0
                    )
                    pos = (
                        int(positions[car_idx])
                        if car_idx < len(positions) and positions[car_idx]
                        else 0
                    )
                    meta = self._driver_map.get(car_idx, {})
                    is_player = (car_idx == player_idx) or bool(meta.get("is_player"))
                    self._lap_records.append(
                        {
                            "lap_number": int(lap_num),
                            "car_idx": car_idx,
                            "driver_name": meta.get("driver_name", f"Car {car_idx}"),
                            "cust_id": int(meta.get("cust_id", 0)),
                            "is_player": is_player,
                            "lap_time_sec": lt if lt > 0 else None,
                            "running_position": pos if pos > 0 else None,
                            "player_incidents_cumulative": player_inc if is_player else None,
                        }
                    )

    def _run_loop(self) -> None:
        ir = irsdk.IRSDK() if irsdk is not None else None
        while not self._stop_event.is_set():
            running = is_iracing_sim_running()
            if running:
                with self._lock:
                    self._sim_was_seen = True
                if ir is not None:
                    self._poll_sdk(ir)
            else:
                cb = None
                rid = None
                phase = None
                with self._lock:
                    if self._sim_was_seen:
                        self._sim_was_seen = False
                        cb = self._on_exit_callback
                        rid = self._active_round_id
                        phase = self._active_phase
                if cb is not None and rid is not None and phase is not None:
                    try:
                        cb(rid, phase)
                    except Exception:
                        pass
                    break
            # 1-2 Hz passive polling (0.75s interval)
            self._stop_event.wait(0.75)

        if ir is not None:
            try:
                ir.shutdown()
            except Exception:
                pass


# Global singleton recorder for active session
telemetry_recorder = TelemetrySessionRecorder()
