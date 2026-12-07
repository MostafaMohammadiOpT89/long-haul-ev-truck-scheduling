"""Portable fingerprints for the benchmark's text inputs."""
import hashlib
from pathlib import Path


def input_sha256(path):
    # Git commonly checks text out as CRLF on Windows and LF on Linux. Preserve
    # every data byte except that representation difference.
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
