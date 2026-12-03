"""Shared pieces for the level match tests. numpy and the daemon load inside the functions that
need them, so a test file that imports this module still loads, and skips, without them."""
import time

from g3xn import Pedal


def started_worker(vp):
    """A started PedalWorker on the virtual pedal `vp`, once it is connected and has read every
    slot's name. The caller stops it with worker.stop()."""
    from g3xn.daemon import PedalWorker
    worker = PedalWorker(lambda: Pedal(device=vp), lambda event: None)
    worker.start()
    deadline = time.time() + 10
    while time.time() < deadline:
        if worker.connection == "connected" and len(worker.names) == vp.patch_count and worker.doing is None:
            return worker
        time.sleep(0.02)
    worker.stop()
    raise RuntimeError("the pedal worker did not connect to the virtual pedal")
