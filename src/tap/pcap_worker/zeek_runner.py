import asyncio
from pathlib import Path


class ZeekError(Exception):
    pass


async def run_zeek(zeek_binary: str, pcap_path: Path, out_dir: Path) -> None:
    proc = await asyncio.create_subprocess_exec(
        zeek_binary,
        "-r",
        str(pcap_path),
        "LogAscii::use_json=T",
        cwd=out_dir,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise ZeekError(stderr.decode(errors="replace").strip())
