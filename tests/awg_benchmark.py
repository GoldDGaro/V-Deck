"""Opt-in A/B comparison of client AWG processes. Only run in a disposable Linux VM."""

import argparse
import asyncio
import ctypes
import json
import os
import socket
import statistics
import tempfile
import time
from pathlib import Path

from awg_resume_lab import isolated_peer, make_service
from vdeck.models import Protocol

MIB = 1024**2
RATE = 8 * MIB
BLOCK = b"V-Deck01" * 4096
TRANSFER = 48 * MIB
TICKS = os.sysconf("SC_CLK_TCK")


def peer_listener(pid):
    """Only the private TCP listener is created in the peer network namespace."""
    libc = ctypes.CDLL(None, use_errno=True)

    def enter(fd):
        if libc.setns(fd, 0x40000000) != 0:
            raise OSError(ctypes.get_errno(), "Cannot enter lab namespace")

    with (
        open("/proc/self/ns/net", "rb", buffering=0) as current,
        open(f"/proc/{pid}/ns/net", "rb", buffering=0) as peer,
    ):
        enter(peer.fileno())
        try:
            return socket.create_server(("10.99.0.1", 0))
        finally:
            enter(current.fileno())


async def send_data(reader, writer):
    try:
        await reader.readexactly(1)
        start = time.monotonic()
        for offset in range(0, TRANSFER, len(BLOCK)):
            writer.write(BLOCK)
            await writer.drain()
            await asyncio.sleep(max(0, start + (offset + len(BLOCK)) / RATE - time.monotonic()))
    except BaseException:
        writer.transport.abort()
        raise
    finally:
        writer.close()
        await writer.wait_closed()


def cpu_seconds(pid):
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / TICKS  # utime + stime, all threads


def rss_mib(pid):
    lines = Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()
    return int(next(row for row in lines if row.startswith("Rss:")).split()[1]) / 1024


async def measure(pid, work):
    samples = []
    task = asyncio.create_task(work)
    start, cpu = time.monotonic(), cpu_seconds(pid)
    while not task.done():
        samples.append(rss_mib(pid))
        await asyncio.wait({task}, timeout=0.1)
    await task
    seconds = time.monotonic() - start
    return {
        "seconds": round(seconds, 3),
        "cpu_percent": round(100 * (cpu_seconds(pid) - cpu) / seconds, 3),
        "rss_mib": round(statistics.median(samples), 3),
        "max_sample_mib": round(max(samples), 3),
    }


async def download(address):
    reader, writer = await asyncio.open_connection(*address)
    try:
        writer.write(b"s")
        for _ in range(TRANSFER // len(BLOCK)):
            assert await reader.readexactly(len(BLOCK)) == BLOCK
        assert not await reader.read(1)
    finally:
        writer.close()
        await writer.wait_closed()


async def trial(root, awg, client, config, address):
    root.mkdir()
    service = make_service(root, awg, client)
    source = root / "bench.conf"
    source.write_text(config)
    try:
        profile = service.store.import_connection(Protocol.AMNEZIAWG, source, "benchmark")
        reply = await service.connect(profile.id)
        assert reply["success"], reply.get("code")
        runtime = service.store.load_runtime()
        pid = runtime.process["pid"]
        assert Path(f"/proc/{pid}/exe").samefile(client)
        await asyncio.sleep(1)
        idle = await measure(pid, asyncio.sleep(4))
        load = await measure(pid, asyncio.wait_for(download(address), 25))
        assert (await service.disconnect())["success"]
        return {"idle": idle, "download": load}
    finally:
        await service.shutdown(uninstall=True)


async def compare(root, args, config, pid):
    listener = peer_listener(pid)
    address = listener.getsockname()
    results = {"old": [], "new": []}
    async with await asyncio.start_server(send_data, sock=listener):
        for cycle in range(args.pairs):
            for label in ("old", "new") if cycle % 2 == 0 else ("new", "old"):
                work = root / f"{cycle}-{label}"
                sample = await trial(work, args.awg, getattr(args, label), config, address)
                print("TRIAL", label, cycle, json.dumps(sample), flush=True)
                results[label].append(sample)
    for label, rows in results.items():
        for phase in ("idle", "download"):
            print(
                "MEDIAN",
                label,
                phase,
                json.dumps({k: round(statistics.median(row[phase][k] for row in rows), 3) for k in rows[0][phase]}),
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", default="bin/amneziawg-go")
    parser.add_argument("--awg", default="bin/awg")
    parser.add_argument("--pairs", type=int, choices=range(1, 21), default=4)
    args = parser.parse_args()
    for key in ("old", "new", "awg"):
        setattr(args, key, str(Path(getattr(args, key)).resolve(strict=True)))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        with isolated_peer(root, args.awg, args.new, with_pid=True) as (_, _, config, pid):
            asyncio.run(compare(root, args, config, pid))


if __name__ == "__main__":
    main()
