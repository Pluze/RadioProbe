"""Check reconnect, radio task completion, boot continuity and post-warmup heap."""
import json
from pathlib import Path
import statistics
import sys
import time

from radioprobe import Device


def snapshot(board):
    info, = board.run("system.info")
    assert info["min_heap_bytes"] > 0
    assert 0 < info["largest_block_bytes"] <= info["free_heap_bytes"]
    return info


def exercise(board):
    for operation in ("sensor.start", "sensor.stop"):
        replies = list(board.run(operation))
        assert [f["type"] for f in replies] == ["accepted", "done"], replies
        assert replies[-1]["status"] == "complete", replies
    for operation in ("wifi.scan", "ble.observe"):
        replies = list(board.run(operation))
        assert replies[-1]["status"] == "complete"
        if operation == "ble.observe":
            assert len(replies) == 3 and replies[1]["devices"] >= 0
        assert [f["seq"] for f in replies[1:-1]] == list(range(len(replies) - 2))
    return snapshot(board)


def main(port):
    folder = Path("artifacts")
    folder.mkdir(exist_ok=True)
    started = time.monotonic()
    with Device(port) as board:
        baseline = exercise(board)
    heap = []
    with (folder / "stability.jsonl").open("w") as log:
        for cycle in range(30):
            with Device(port) as board:
                info = exercise(board)
            assert not board.stream.is_open
            assert info["boot"] == baseline["boot"], "Unexpected reboot"
            heap.append(info["free_heap_bytes"])
            record = {"cycle": cycle + 1, "elapsed_s": round(time.monotonic() - started, 2),
                      "largest_block_bytes": info["largest_block_bytes"],
                      "free_heap_bytes": heap[-1], "min_heap_bytes": info["min_heap_bytes"]}
            print(json.dumps(record), file=log, flush=True)
            print(f"Radio cycle {cycle + 1}/30: {heap[-1]} free bytes", flush=True)
    # Reject sustained loss of at least one 4 KiB page across the two windows.
    loss = statistics.median(heap[:5]) - statistics.median(heap[-5:])
    assert loss < 4096, f"Persistent heap loss: {loss} bytes"


if __name__ == "__main__":
    main(sys.argv[1])
