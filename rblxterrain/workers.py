# SPDX-License-Identifier: MIT
"""Opt-in isolated process workers for Blender-independent terrain calculations."""
import multiprocessing
import time
import traceback
from dataclasses import asdict, is_dataclass


def _generate_heightfield_worker(config_values, sender):
    """Spawn target: import only pure terrain code; never touch Blender data."""
    try:
        from . import TerrainConfig
        from .engine import generate_heightfield_steps
        steps = generate_heightfield_steps(TerrainConfig(**config_values))
        sender.send(("progress", {
            "stage": "heightfield",
            "progress": 0.0,
            "message": "Starting isolated base heightfield generation",
        }))
        while True:
            try:
                update = next(steps)
            except StopIteration as completed:
                sender.send(("result", completed.value))
                break
            sender.send(("progress", update))
    except BaseException:
        try:
            sender.send(("error", traceback.format_exc()))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        sender.close()


def _generate_heightfield_blender_steps(config_values, interval):
    """Run pure numerical work in a second background Blender executable.

    multiprocessing.spawn re-executes Blender as generic Python and cannot load
    its compiled _bpy module. Starting a second Blender executable gives the
    isolated child its own embedded Python runtime, while worker_entry.py itself
    imports no bpy APIs or accesses scene data.
    """
    import bpy
    import json
    import os
    import pickle
    import queue
    import subprocess
    import tempfile
    import threading

    blender_binary = getattr(bpy.app, "binary_path", "")
    if not blender_binary or not os.path.isfile(blender_binary):
        raise RuntimeError("Blender's executable path is unavailable for isolated generation")
    worker_script = os.path.join(os.path.dirname(__file__), "worker_entry.py")
    if not os.path.isfile(worker_script):
        raise RuntimeError(
            "The isolated worker entry script is missing from the installed extension: "
            + worker_script
        )

    with tempfile.TemporaryDirectory(prefix="rblxterrain-worker-") as temp_directory:
        config_path = os.path.join(temp_directory, "terrain-config.json")
        result_path = os.path.join(temp_directory, "heightfield.pickle")
        with open(config_path, "w", encoding="utf-8") as stream:
            json.dump(config_values, stream, allow_nan=False)

        command = [
            blender_binary, "--background", "--factory-startup",
            "--python", worker_script, "--", config_path, result_path,
        ]
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
        except OSError as exc:
            raise RuntimeError("Could not start the isolated Blender worker: %s" % exc) from exc

        messages = queue.Queue()
        output_tail = []

        def collect_output():
            try:
                for line in process.stdout:
                    messages.put(line.rstrip("\r\n"))
            finally:
                messages.put(None)

        reader = threading.Thread(
            target=collect_output, name="RBLXTerrainWorkerOutput", daemon=True
        )
        reader.start()
        reader_finished = False
        last_progress = 0.0
        started_at = time.monotonic()
        result_announced = False
        try:
            while True:
                try:
                    line = messages.get(timeout=interval)
                except queue.Empty:
                    if process.poll() is not None and reader_finished:
                        raise RuntimeError(
                            "Isolated Blender worker exited with code %s without a result. Output: %s"
                            % (process.returncode, "\n".join(output_tail[-20:]))
                        )
                    elapsed = time.monotonic() - started_at
                    yield {
                        "stage": "base", "progress": last_progress,
                        "message": "Isolated Blender worker running (%.0f s)" % elapsed,
                    }
                    continue

                if line is None:
                    reader_finished = True
                    if process.poll() is not None and not result_announced:
                        raise RuntimeError(
                            "Isolated Blender worker exited with code %s without a result. Output: %s"
                            % (process.returncode, "\n".join(output_tail[-20:]))
                        )
                    continue

                prefix = "RBLX_TERRAIN_WORKER:"
                if not line.startswith(prefix):
                    output_tail.append(line)
                    if len(output_tail) > 40:
                        del output_tail[:-40]
                    continue

                try:
                    message = json.loads(line[len(prefix):])
                except (TypeError, ValueError) as exc:
                    raise RuntimeError("Isolated worker returned malformed progress JSON") from exc

                message_type = message.get("kind")
                if message_type == "progress":
                    last_progress = max(
                        0.0, min(1.0, float(message.get("progress", last_progress)))
                    )
                    yield {
                        "stage": "base", "progress": last_progress,
                        "message": str(message.get("message", "Generating base terrain")),
                    }
                elif message_type == "error":
                    process.wait(timeout=10.0)
                    raise RuntimeError(
                        "Isolated Blender worker failed:\n"
                        + str(message.get("traceback", "unknown error"))
                    )
                elif message_type == "result":
                    result_announced = True
                    process.wait(timeout=10.0)
                    if process.returncode != 0:
                        raise RuntimeError(
                            "Isolated Blender worker returned a field but exited with code %s"
                            % process.returncode
                        )
                    if not os.path.isfile(result_path):
                        raise RuntimeError("Isolated Blender worker did not write its result file")
                    with open(result_path, "rb") as stream:
                        return pickle.load(stream)
                else:
                    raise RuntimeError("Isolated Blender worker returned an unknown message type")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except (OSError, ValueError):
                    pass
            reader.join(timeout=1.0)


def _generate_heightfield_spawn_steps(config_values, interval):
    """Use multiprocessing spawn when running in standalone Python."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_generate_heightfield_worker,
        args=(config_values, sender),
        name="RBLXTerrainHeightfieldWorker",
        daemon=True,
    )
    started = False
    try:
        process.start()
        started = True
        sender.close()
        started_at = time.monotonic()
        while True:
            if receiver.poll(interval):
                try:
                    message_type, payload = receiver.recv()
                except EOFError as exc:
                    process.join()
                    raise RuntimeError(
                        "Isolated terrain worker closed its pipe with exit code %s"
                        % process.exitcode
                    ) from exc
                if message_type == "progress":
                    yield {
                        "stage": "base",
                        "progress": max(0.0, min(1.0, float(payload.get("progress", 0.0)))),
                        "message": str(payload.get("message", "Generating base terrain in an isolated process")),
                    }
                    continue
                process.join()
                if message_type == "error":
                    raise RuntimeError("Isolated terrain worker failed:\n" + str(payload))
                if message_type != "result":
                    raise RuntimeError("Isolated terrain worker returned an unknown message type")
                if process.exitcode != 0:
                    raise RuntimeError(
                        "Isolated terrain worker returned data but exited with code %s"
                        % process.exitcode
                    )
                return payload
            if not process.is_alive():
                process.join()
                if receiver.poll():
                    continue
                raise RuntimeError(
                    "Isolated terrain worker exited with code %s without returning a field"
                    % process.exitcode
                )
            elapsed = time.monotonic() - started_at
            yield {
                "stage": "base", "progress": 0.0,
                "message": "Starting isolated base terrain worker (%.0f s)" % elapsed,
            }
    finally:
        if started and process.is_alive():
            process.terminate()
            process.join(timeout=5.0)
        if started and not process.is_alive():
            try:
                process.close()
            except ValueError:
                pass
        receiver.close()
        if not sender.closed:
            sender.close()



def _run_grid_task_steps(task, grid, parameters):
    """Run a pure numerical grid stage and return its resulting field."""
    from .engine import iter_hydraulic_erosion, iter_thermal_erosion
    task_name = str(task)
    options = dict(parameters or {})
    if task_name == "hydraulic_erosion":
        steps = iter_hydraulic_erosion(
            grid,
            iterations=options["iterations"],
            rain=options["rain"],
            capacity=options["capacity"],
            deposition=options["deposition"],
            seed=options["seed"],
            inertia=options["inertia"],
            evaporation=options["evaporation"],
            min_slope=options["minimum_slope"],
        )
        return (yield from steps)
    if task_name == "thermal_scree":
        from .geology import iter_scree_transport
        result = grid
        thermal_iterations = int(options.get("iterations", 0))
        scree_iterations = int(options.get("scree_iterations", 0))
        split_progress = thermal_iterations > 0 and scree_iterations > 0
        if thermal_iterations:
            thermal_steps = iter_thermal_erosion(
                result,
                thermal_iterations,
                float(options["talus"]),
                float(options["strength"]),
            )
            while True:
                try:
                    update = next(thermal_steps)
                except StopIteration as completed:
                    result = completed.value
                    break
                yield {
                    **update,
                    "progress": float(update.get("progress", 0.0)) * (0.5 if split_progress else 1.0),
                }
        if scree_iterations:
            scree_steps = iter_scree_transport(
                result,
                float(options["spacing_x"]),
                float(options["spacing_y"]),
                talus_angle_degrees=float(options["scree_angle"]),
                strength=float(options["scree_strength"]),
                iterations=scree_iterations,
                height_scale=float(options["height_scale"]),
            )
            while True:
                try:
                    update = next(scree_steps)
                except StopIteration as completed:
                    result = completed.value
                    break
                yield {
                    **update,
                    "progress": (0.5 if split_progress else 0.0)
                    + float(update.get("progress", 0.0)) * (0.5 if split_progress else 1.0),
                }
        return result
    raise ValueError("Unsupported isolated terrain grid task: %s" % task_name)


def _generate_grid_worker(task, grid, parameters, sender):
    try:
        sender.send(("progress", {
            "stage": "erosion" if task == "hydraulic_erosion" else "thermal",
            "progress": 0.0,
            "message": "Starting isolated %s terrain stage" % task,
        }))
        steps = _run_grid_task_steps(task, grid, parameters)
        while True:
            try:
                update = next(steps)
            except StopIteration as completed:
                sender.send(("result", completed.value))
                break
            sender.send(("progress", update))
    except BaseException:
        try:
            sender.send(("error", traceback.format_exc()))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        sender.close()


def _generate_grid_spawn_steps(task, grid, parameters, interval):
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_generate_grid_worker,
        args=(task, grid, parameters, sender),
        name="RBLXTerrainGridWorker",
        daemon=True,
    )
    started = False
    last_progress = 0.0
    try:
        process.start()
        started = True
        sender.close()
        started_at = time.monotonic()
        while True:
            if receiver.poll(interval):
                try:
                    message_type, payload = receiver.recv()
                except EOFError as exc:
                    process.join()
                    raise RuntimeError(
                        "Isolated terrain grid worker closed its pipe with exit code %s"
                        % process.exitcode
                    ) from exc
                if message_type == "progress":
                    last_progress = max(
                        last_progress,
                        max(0.0, min(1.0, float(payload.get("progress", 0.0)))),
                    )
                    yield {
                        "stage": str(payload.get("stage", task)),
                        "progress": last_progress,
                        "message": str(payload.get("message", "Processing terrain grid")),
                    }
                    continue
                process.join()
                if message_type == "error":
                    raise RuntimeError("Isolated terrain grid worker failed:\n" + str(payload))
                if message_type != "result":
                    raise RuntimeError("Isolated terrain grid worker returned an unknown message type")
                if process.exitcode != 0:
                    raise RuntimeError(
                        "Isolated terrain grid worker returned data but exited with code %s"
                        % process.exitcode
                    )
                return payload
            if not process.is_alive():
                process.join()
                if receiver.poll():
                    continue
                raise RuntimeError(
                    "Isolated terrain grid worker exited with code %s without returning a field"
                    % process.exitcode
                )
            elapsed = time.monotonic() - started_at
            yield {
                "stage": "erosion" if task == "hydraulic_erosion" else "thermal",
                "progress": last_progress,
                "message": "Isolated %s worker running (%.0f s)" % (task, elapsed),
            }
    finally:
        if started and process.is_alive():
            process.terminate()
            process.join(timeout=5.0)
        if started and not process.is_alive():
            try:
                process.close()
            except ValueError:
                pass
        receiver.close()
        if not sender.closed:
            sender.close()


def _generate_grid_blender_steps(task, grid, parameters, interval):
    """Run an isolated grid operation in a background Blender executable."""
    import bpy
    import json
    import os
    import pickle
    import queue
    import subprocess
    import tempfile
    import threading

    blender_binary = getattr(bpy.app, "binary_path", "")
    if not blender_binary or not os.path.isfile(blender_binary):
        raise RuntimeError("Blender's executable path is unavailable for isolated grid generation")
    worker_script = os.path.join(os.path.dirname(__file__), "worker_entry.py")
    if not os.path.isfile(worker_script):
        raise RuntimeError("The isolated worker entry script is missing: " + worker_script)

    with tempfile.TemporaryDirectory(prefix="rblxterrain-grid-worker-") as temp_directory:
        config_path = os.path.join(temp_directory, "grid-config.json")
        input_path = os.path.join(temp_directory, "grid-input.pickle")
        result_path = os.path.join(temp_directory, "grid-result.pickle")
        with open(config_path, "w", encoding="utf-8") as stream:
            json.dump(
                {"task": str(task), "parameters": dict(parameters or {})},
                stream, allow_nan=False,
            )
        with open(input_path, "wb") as stream:
            pickle.dump(grid, stream, protocol=pickle.HIGHEST_PROTOCOL)

        command = [
            blender_binary, "--background", "--factory-startup",
            "--python", worker_script, "--", config_path, input_path, result_path,
        ]
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
        except OSError as exc:
            raise RuntimeError("Could not start the isolated Blender grid worker: %s" % exc) from exc

        messages = queue.Queue()
        output_tail = []

        def collect_output():
            try:
                for line in process.stdout:
                    messages.put(line.rstrip("\r\n"))
            finally:
                messages.put(None)

        reader = threading.Thread(
            target=collect_output, name="RBLXTerrainGridWorkerOutput", daemon=True
        )
        reader.start()
        reader_finished = False
        last_progress = 0.0
        started_at = time.monotonic()
        result_announced = False
        try:
            while True:
                try:
                    line = messages.get(timeout=interval)
                except queue.Empty:
                    if process.poll() is not None and reader_finished:
                        raise RuntimeError(
                            "Isolated Blender grid worker exited with code %s without a result. Output: %s"
                            % (process.returncode, "\n".join(output_tail[-20:]))
                        )
                    yield {
                        "stage": "erosion" if task == "hydraulic_erosion" else "thermal",
                        "progress": last_progress,
                        "message": "Isolated %s worker running (%.0f s)" % (
                            task, time.monotonic() - started_at
                        ),
                    }
                    continue
                if line is None:
                    reader_finished = True
                    if process.poll() is not None and not result_announced:
                        raise RuntimeError(
                            "Isolated Blender grid worker exited with code %s without a result. Output: %s"
                            % (process.returncode, "\n".join(output_tail[-20:]))
                        )
                    continue

                prefix = "RBLX_TERRAIN_WORKER:"
                if not line.startswith(prefix):
                    output_tail.append(line)
                    if len(output_tail) > 40:
                        del output_tail[:-40]
                    continue
                try:
                    message = json.loads(line[len(prefix):])
                except (TypeError, ValueError) as exc:
                    raise RuntimeError("Isolated grid worker returned malformed progress JSON") from exc

                kind = message.get("kind")
                if kind == "progress":
                    last_progress = max(0.0, min(1.0, float(message.get("progress", last_progress))))
                    yield {
                        "stage": str(message.get("stage", task)),
                        "progress": last_progress,
                        "message": str(message.get("message", "Processing terrain grid")),
                    }
                elif kind == "error":
                    process.wait(timeout=10.0)
                    raise RuntimeError(
                        "Isolated Blender grid worker failed:\n"
                        + str(message.get("traceback", "unknown error"))
                    )
                elif kind == "result":
                    result_announced = True
                    process.wait(timeout=10.0)
                    if process.returncode != 0:
                        raise RuntimeError(
                            "Isolated Blender grid worker exited with code %s"
                            % process.returncode
                        )
                    if not os.path.isfile(result_path):
                        raise RuntimeError("Isolated Blender grid worker did not write its result file")
                    with open(result_path, "rb") as stream:
                        return pickle.load(stream)
                else:
                    raise RuntimeError("Isolated Blender grid worker returned an unknown message type")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except (OSError, ValueError):
                    pass
            reader.join(timeout=1.0)


def generate_grid_process_steps(task, grid, parameters=None, poll_seconds=0.1):
    """Isolate an expensive hydraulic or thermal/scree grid transformation."""
    interval = float(poll_seconds)
    if interval < 0.02 or interval > 2.0:
        raise ValueError("Worker poll interval must be between 0.02 and 2 seconds")
    if task not in ("hydraulic_erosion", "thermal_scree"):
        raise ValueError("Unsupported isolated grid task: %s" % task)
    try:
        import bpy
    except ImportError:
        bpy = None
    if bpy is not None and getattr(bpy.app, "binary_path", None):
        return (yield from _generate_grid_blender_steps(task, grid, parameters, interval))
    return (yield from _generate_grid_spawn_steps(task, grid, parameters, interval))

def generate_heightfield_process_steps(config, poll_seconds=0.1):
    """Yield progress while an isolated process calculates the base heightfield.

    Blender starts a separate background Blender executable because Python's
    spawn re-exec path cannot import the embedded _bpy module. Standalone Python
    callers use multiprocessing.spawn. Closing this generator terminates the
    child, making Escape cancellation effective while the numerical stage runs.
    """
    if not is_dataclass(config):
        raise TypeError("Process generation requires a serializable TerrainConfig dataclass")
    interval = float(poll_seconds)
    if interval < 0.02 or interval > 2.0:
        raise ValueError("Worker poll interval must be between 0.02 and 2 seconds")
    config_values = asdict(config)
    try:
        import bpy
    except ImportError:
        bpy = None
    if bpy is not None and getattr(bpy.app, "binary_path", None):
        return (yield from _generate_heightfield_blender_steps(config_values, interval))
    return (yield from _generate_heightfield_spawn_steps(config_values, interval))
