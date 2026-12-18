# SPDX-License-Identifier: MIT
"""Opt-in isolated process workers for Blender-independent terrain calculations."""
import multiprocessing
import time
import traceback
from dataclasses import asdict, is_dataclass


def _generate_heightfield_worker(config_values, sender):
    """Spawn target: import only pure terrain code; never touch Blender data."""
    try:
        from . import TerrainConfig, generate_heightfield
        result = generate_heightfield(TerrainConfig(**config_values))
        sender.send((True, result))
    except BaseException:
        try:
            sender.send((False, traceback.format_exc()))
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        sender.close()


def generate_heightfield_process_steps(config, poll_seconds=0.1):
    """Yield modal progress while an isolated process computes the base field.

    The returned field has the same list/NumPy representation as the synchronous
    engine API. Closing the generator terminates the worker, which makes Blender's
    Escape cancellation effective even while numerical code is still running.
    """
    if not is_dataclass(config):
        raise TypeError("Process generation requires a serializable TerrainConfig dataclass")
    interval = float(poll_seconds)
    if interval < 0.02 or interval > 2.0:
        raise ValueError("Worker poll interval must be between 0.02 and 2 seconds")
    config_values = asdict(config)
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
                succeeded, payload = receiver.recv()
                process.join()
                if not succeeded:
                    raise RuntimeError("Isolated terrain worker failed:\n" + str(payload))
                if process.exitcode != 0:
                    raise RuntimeError(
                        "Isolated terrain worker returned data but exited with code %s"
                        % process.exitcode
                    )
                return payload
            if not process.is_alive():
                process.join()
                if receiver.poll():
                    succeeded, payload = receiver.recv()
                    if succeeded:
                        return payload
                    raise RuntimeError("Isolated terrain worker failed:\n" + str(payload))
                raise RuntimeError(
                    "Isolated terrain worker exited with code %s without returning a field"
                    % process.exitcode
                )
            elapsed = time.monotonic() - started_at
            yield {
                "stage": "base",
                "progress": 0.15,
                "message": "Generating base terrain in an isolated process (%.0f s)" % elapsed,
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
