"""Hardware contract smoke test. Run with a port argument."""
import hashlib
from pathlib import Path
import sys
from radioprobe import Device
from radioprobe.sdr import integrated_stream, unified_capture

with Device(sys.argv[1]) as board:
    info, = board.run("system.info")
    assert info["protocol"] == 1
    assert 0 < info["largest_block_bytes"] <= info["free_heap_bytes"]
    elf = Path(__file__).resolve().parents[3] / "artifacts/build/RadioProbe.ino.elf"
    if len(sys.argv)>2:
        elf = Path(sys.argv[2])
    expected = hashlib.sha256(elf.read_bytes()).hexdigest()
    if info.get("firmware") != "0.1" or info.get("elf_sha256") != expected:
        raise RuntimeError("Board differs from the local firmware build. Check the uploaded image.")
    print(f"Verified firmware 0.1 ELF SHA-256 {expected}", flush=True)
    assert info["uptime_ms"] >= 0 and info["reset_reason"] >= 0
    assert info["die_c"] is None or -30 <= info["die_c"] <= 125
    assert "ble.scan" in info["capabilities"]
    assert {"rf.energy", "ble.raw","rf.watch","wifi.activity"} <= set(info["capabilities"])
    assert {"ble.ext", "wifi.csi", "gatt.read"} <= set(info["capabilities"])
    assert {"ble.trend","wpan.frames"} <= set(info["capabilities"])
    assert {"sensor.burst","sdr.iq"} <= set(info["capabilities"])
    request = board.send("sdr.iq",mhz=2443,rate=40,count=4096)
    assert board.receive()==dict(type="error",id=request,code="invalid_iq")
    for rate in (16,40,80):
        burst = unified_capture(board,2437,rate,4096,10)
        assert burst.iq.size==4096 and burst.source=="RadioProbe"
    assert info["iq_wide"] and info["iq_dual"]
    continuous = unified_capture(board, 2300, 16, 28672, 10, pair20=True, wide=True)
    assert continuous.banks and len(continuous.iq)==28672
    split = continuous.banks["handoff"]
    for section in (continuous.iq[:split], continuous.iq[split:]):
        assert section.real.max()>section.real.min()
        assert section.imag.max()>section.imag.min()
        assert not all(x == i/512 for i,x in enumerate(section[:64]))
    assert {"sdr.ring", "sdr.freeze", "sdr.stream"} <= set(info["capabilities"])
    for op, args in (("sdr.ring", dict(rate=16, count=8193)), ("sdr.stream", dict(rate=16))):
        request = board.send(op, mhz=2437, duration_ms=500, **args)
        assert board.receive() == dict(type="error", id=request, code="invalid_iq")
    window = unified_capture(board, 2437, 40, 8192, 10, 500)
    assert window.iq.size == 8192 and window.ring
    stream = integrated_stream(board, 2442, 500)
    assert len(stream["rows"]) == 2000
    assert next(iter(board.run("system.info")))["boot"] == info["boot"]
    print("IQ validation and 3 rates passed",flush=True)
    wpan = list(board.run("wpan.frames"))
    assert wpan[-1]["status"] == "complete"
    assert [x["channel"] for x in wpan[1:-1]] == list(range(11,27))
    for i,x in enumerate(wpan[1:-1]):
        assert x["seq"] == i and 200 <= x["span_ms"] < 1000
        assert x["frames"] == sum(x[k] for k in ("beacon","data","ack","command","other"))
        assert (x["frames"] == 0) == (x["peak_dbm"] is None)
        assert (x["frames"] == 0) == (x["mean_lqi"] is None)
        assert not x["frames"] or 0 <= x["mean_lqi"] <= 255
    print("WPAN frames",sum(x["frames"] for x in wpan[1:-1]),flush=True)
    trend = list(board.run("ble.trend"))
    assert trend[-1]["status"] == "complete" and trend[-1]["dropped"] >= 0
    assert len(trend) <= 98
    for i,x in enumerate(trend[1:-1]):
        assert x["seq"] == i and x["bin_ms"] == 1000 and len(x["tag"]) == 12
        assert len(x["peaks_dbm"]) == 8
        for key in ("gap_ms","jitter_ms"):
            assert (x[key] is None) == (x["reports"] == 1)
            assert x[key] is None or 0 <= x[key] <= 8000
        assert 1 <= sum(v is not None for v in x["peaks_dbm"]) <= x["reports"]
    print("Trend rows",len(trend)-2,flush=True)
    job = board.send("wifi.sense", ssid_hex="00")
    assert board.receive() == {"id":job,"type":"error","code":"invalid_target"}
    assert {"wifi.list", "wifi.check", "wifi.path", "wifi.sense"} <= set(info["capabilities"])
    for row in list(board.run("wifi.list"))[1:-1]:
        assert len(bytes.fromhex(row["ssid_hex"])) <= 32 and "bssid" not in row
        assert row["open"] == (row["auth_mode"] == 0)
    for row in list(board.run("wifi.scan"))[1:-1]:
        assert not {"ssid_hex", "ssid", "bssid"} & row.keys()
    for params in ({}, {"ssid_hex":"00", "samples":1}, {"ssid_hex":"41", "samples":241}):
        for operation in ("wifi.check", "wifi.path"):
            job = board.send(operation, **params)
            assert board.receive() == {"id":job,"type":"error","code":"invalid_target"}
    for channel in (0, 15, False, 2.5):
        job = board.send("wifi.path", ssid_hex="41", samples=1, channel=channel)
        assert board.receive() == {"id":job,"type":"error","code":"invalid_target"}
    job = board.send("gatt.read")
    assert board.receive() == {"id":job,"type":"error","code":"invalid_target"}
    job = board.send("gatt.read", tag="000000000000", profile="fixture")
    assert board.receive()["type"] == "accepted"
    assert board.receive()["code"] == "unknown_or_expired_tag"
    ext = list(board.run("ble.ext"))
    assert ext[-1]["status"] == "complete" and ext[-1]["dropped"] >= 0
    for i,x in enumerate(ext[1:-1]):
        assert x["seq"] == i and len(bytes.fromhex(x["data_hex"])) <= 251
        assert bool(x["event"] & 16) == x["legacy"]
        assert bool(x["event"] & 1) == x["connectable"]
        assert x["reports"] >= 1 and x["primary_phy"] in (1,3)
    activity = list(board.run("wifi.activity"))[1:-1]
    assert [x["channel"] for x in activity] == list(range(1,12))*2
    for i,x in enumerate(activity):
        assert x["seq"] == i and 175 <= x["span_ms"] < 1000
        assert x["frames"] == x["mgmt"] + x["ctrl"] + x["data"]
        assert (x["frames"] == 0) == (x["peak_dbm"] is None)
    watch = list(board.run("rf.watch"))[1:-1]
    assert len(watch) == 32 and len({x["channel"] for x in watch}) == 1
    for i,x in enumerate(watch):
        assert x["seq"] == i and 11 <= x["channel"] <= 26
        assert x["center_mhz"] == 2405 + 5*(x["channel"]-11)
        assert x["threshold_dbm"] == -75 and x["samples"] == 32 and x["dwell_us"] == 2048
        assert x["min_dbm"] <= x["peak_dbm"] and 0 <= x["hits"] <= 32
        assert (x["hits"] > 0) == (x["peak_dbm"] >= -75)
        assert (x["hits"] == 32) == (x["min_dbm"] >= -75)
    print("Activity frames, watch MHz, hits",sum(x["frames"] for x in activity),
          watch[0]["center_mhz"],sum(x["hits"] for x in watch),flush=True)
    csi = list(board.run("wifi.csi"))[1:-1]
    assert [x["channel"] for x in csi] == [1,6,11]*4
    for i,x in enumerate(csi):
        assert x["seq"] == i and 200 <= x["span_ms"] < 1000
        assert len(x["rms"]) == 8 and (x["frames"] == 0) == (x["mean_dbm"] is None)
        assert all(v is None or 0 <= v <= 182 for v in x["rms"])
    print("Extended reports and CSI windows",len(ext)-2, sum(x["frames"] for x in csi),flush=True)
    # Both stacks are warm. CSI left the station off. A completed or
    # cancelled survey must return to the same idle memory budget before BLE.
    idle, = board.run("system.info")
    for op in ("wifi.scan", "wifi.list"):
        assert list(board.run(op))[-1]["status"] == "complete"
        after, = board.run("system.info")
        assert after["free_heap_bytes"] >= idle["free_heap_bytes"] - 8192
        job = board.send(op)
        assert board.receive()["type"] == "accepted"
        cancel = board.send("job.cancel", job_id=job)
        assert board.receive() == {"id": cancel, "type": "result", "requested": True}
        assert board.receive() == {"id": job, "type": "done", "status": "cancelled"}
        after, = board.run("system.info")
        assert after["free_heap_bytes"] >= idle["free_heap_bytes"] - 8192
        assert after["boot"] == idle["boot"]
        assert list(board.run("ble.observe"))[-1]["status"] == "complete"
    for op in ["rf.energy", "ble.raw", "rf.energy"]:
        output = list(board.run(op))
        assert output[0]["type"] == "accepted" and output[-1]["status"] == "complete"
        samples = output[1:-1]
        assert [x["seq"] for x in samples] == list(range(len(samples)))
        if op == "rf.energy":
            assert len(samples) == 32
            for x in samples:
                assert x["first_channel"] == 11 and x["dwell_us"] == 2048
                assert len(x["power_dbm"]) == 16
                assert all(-128 <= power <= 127 for power in x["power_dbm"])
                assert x["span_ms"] >= 31
        else:
            assert len(samples) <= 128 and output[-1]["dropped"] >= 0
            for x in samples:
                assert len(bytes.fromhex(x["tag"])) == 6 and x["reports"] > 0
                assert all(len(bytes.fromhex(x[k])) <= 31 for k in ("adv_hex", "rsp_hex"))
                assert (x["last_ms"] - x["first_ms"]) % 2**32 <= 5000
        assert next(board.run("system.info"))["boot"] == info["boot"]
    details = list(board.run("ble.scan"))
    assert details[0]["type"] == "accepted" and details[-1]["status"] == "complete"
    for seq, sample in enumerate(details[1:-1]):
        assert sample["seq"] == seq and sample["type"] == "sample"
        assert len(bytes.fromhex(sample["tag"])) == 6
        assert len(bytes.fromhex(sample["name_hex"])) <= 29
        assert -127 <= sample["rssi_dbm"] <= 127
        assert -1 <= sample["company_id"] <= 65535
        assert -1 <= sample["appearance"] <= 65535
        assert all(isinstance(sample[k], str) for k in ("service", "service_data_uuid"))
    summary = list(board.run("ble.observe"))
    assert len(summary) == 3 and summary[1]["devices"] >= 0
    assert next(board.run("system.info"))["boot"] == info["boot"]
    job = board.send("ble.observe")
    busy = board.send("wifi.scan")
    cancel = board.send("job.cancel", job_id=job)
    replies = [board.receive() for _ in range(4)]
    grouped = {key: [f for f in replies if f["id"] == key] for key in (job, busy, cancel)}
    assert grouped[job] == [
        {"id": job, "type": "accepted", "queued": True},
        {"id": job, "type": "done", "status": "cancelled"},
    ], replies
    assert grouped[busy] == [{"id": busy, "type": "error", "code": "busy"}], replies
    assert grouped[cancel] == [{"id": cancel, "type": "result", "requested": True}], replies
    for op in ("rf.energy", "ble.raw", "ble.ext", "wifi.csi","rf.watch","wifi.activity","wpan.frames","ble.trend"):
        job = board.send(op)
        assert board.receive()["type"] == "accepted"
        if op in ("rf.energy","rf.watch","wifi.activity","wpan.frames"):
            assert board.receive()["seq"] == 0
        cancel = board.send("job.cancel", job_id=job)
        reply = board.receive()
        while reply["type"] == "sample":
            reply = board.receive()
        assert reply == {"id": cancel, "type": "result", "requested": True}
        terminal = board.receive()
        assert terminal["id"] == job and terminal["status"] == "cancelled"
    try:
        assert list(board.run("sensor.start"))[-1]["status"] == "complete"
        job = board.send("rf.energy")
        assert board.receive()["type"] == "accepted"
        assert board.receive() == {
            "id": job, "type": "done", "status": "error", "code": "sensor_active"
        }
    finally:
        assert list(board.run("sensor.stop"))[-1]["status"] == "complete"
    assert len(list(board.run("rf.energy"))) == 34
    assert next(board.run("system.info"))["boot"] == info["boot"]
    print("PASS radio transitions, packet data, sweeps, busy, cancellation and sensor exclusion")
