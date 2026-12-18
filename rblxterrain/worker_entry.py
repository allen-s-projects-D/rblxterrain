# SPDX-License-Identifier: MIT
"""Pure numerical entry point for the optional background Blender worker."""
import json
import pickle
import sys
import traceback
from pathlib import Path

_PREFIX = "RBLX_TERRAIN_WORKER:"


def _emit(message):
    sys.stdout.write(_PREFIX + json.dumps(message, allow_nan=False) + "\n")
    sys.stdout.flush()


def main():
    try:
        if "--" not in sys.argv:
            raise RuntimeError("Worker arguments must follow Blender's -- separator")
        arguments = sys.argv[sys.argv.index("--") + 1:]
        if len(arguments) not in (2, 3):
            raise RuntimeError(
                "Worker expects config/result paths for heightfields or config/input/result paths for grid operations"
            )
        package_parent = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(package_parent))

        if len(arguments) == 2:
            config_path, result_path = arguments
            from rblxterrain import TerrainConfig
            from rblxterrain.engine import generate_heightfield_steps
            with open(config_path, "r", encoding="utf-8") as stream:
                config_values = json.load(stream)
            steps = generate_heightfield_steps(TerrainConfig(**config_values))
            _emit({
                "kind": "progress", "stage": "base", "progress": 0.0,
                "message": "Starting isolated base heightfield generation",
            })
        else:
            config_path, input_path, result_path = arguments
            from rblxterrain.workers import _run_grid_task_steps
            with open(config_path, "r", encoding="utf-8") as stream:
                task_config = json.load(stream)
            with open(input_path, "rb") as stream:
                grid = pickle.load(stream)
            task = task_config.get("task")
            steps = _run_grid_task_steps(
                task, grid, task_config.get("parameters", {})
            )
            _emit({
                "kind": "progress",
                "stage": "erosion" if task == "hydraulic_erosion" else "thermal",
                "progress": 0.0,
                "message": "Starting isolated %s terrain stage" % task,
            })

        while True:
            try:
                update = next(steps)
            except StopIteration as completed:
                with open(result_path, "wb") as stream:
                    pickle.dump(completed.value, stream, protocol=pickle.HIGHEST_PROTOCOL)
                _emit({"kind": "result"})
                return
            _emit({
                "kind": "progress",
                "stage": str(update.get("stage", "base")),
                "progress": float(update.get("progress", 0.0)),
                "message": str(update.get("message", "Generating terrain")),
            })
    except BaseException:
        try:
            _emit({"kind": "error", "traceback": traceback.format_exc()})
        except BaseException:
            traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
