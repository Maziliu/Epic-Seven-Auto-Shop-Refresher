import csv
import os
import sys
from fcntl import LOCK_EX, flock
from pathlib import Path
from tempfile import TemporaryDirectory


def appendSession(row: dict[str, str | int | float]) -> None:
    if getattr(sys, "frozen", False):
        executableDirectory = Path(sys.executable).resolve().parent
        # The Makefile puts the packaged executable in the repository's dist folder.
        directory = (
            executableDirectory.parent if executableDirectory.name == "dist"
            else executableDirectory
        )
    else:
        directory = Path(__file__).resolve().parent.parent
    path = directory / "refresh_sessions.csv"
    # Lock the directory so the lock survives an atomic CSV replacement.
    directoryFd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        flock(directoryFd, LOCK_EX)
        writeSession(path, row)
    finally:
        os.close(directoryFd)


def writeSession(path: Path, row: dict[str, str | int | float]) -> None:
    columns = list(row)
    with path.open("a+", encoding="utf-8", newline="") as csvFile:
        csvFile.seek(0)
        reader = csv.DictReader(csvFile)
        existingColumns = reader.fieldnames
        if existingColumns is None or existingColumns == columns:
            csvFile.seek(0, os.SEEK_END)
            writer = csv.DictWriter(csvFile, fieldnames=columns)
            if existingColumns is None:
                writer.writeheader()
            writer.writerow(row)
            return

        if not set(existingColumns).issubset(columns):
            raise OSError(f"Unexpected columns in {path}")
        with TemporaryDirectory(dir=path.parent) as temporaryDirectory:
            replacement = Path(temporaryDirectory) / path.name
            with replacement.open("w", encoding="utf-8", newline="") as updatedFile:
                writer = csv.DictWriter(updatedFile, fieldnames=columns)
                writer.writeheader()
                writer.writerows(reader)
                writer.writerow(row)
            replacement.replace(path)
