"""Download scheduled export slots into a fresh workflow staging directory."""
from pathlib import Path
import re
import subprocess
import sys


def fetch(slots, run=subprocess.run):
    failures=0
    for slot in slots.read_text().splitlines():
        if not re.fullmatch(r"[0-9]{14}",slot):
            raise ValueError("Invalid slot")
        dest=slots.parent/(slot+".export.CSV.zip")
        temp=dest.with_suffix(".part")
        url="https://data.gdeltproject.org/gdeltv2/"+dest.name
        for attempt in range(2):
            result=run(["curl","--silent","--show-error","--proto","=https","--max-time","10",
                        "--output",str(temp),"--write-out","%{http_code}",url],stdout=subprocess.PIPE)
            if not result.returncode and result.stdout==b"200":
                temp.replace(dest)
                break
            if result.returncode or result.stdout!=b"404":
                if attempt==0:
                    continue
                failures+=1
                if failures>4:
                    raise RuntimeError("More than four export downloads failed")
            (slots.parent/(slot+".404")).touch()
            break


if __name__=="__main__":
    fetch(Path(sys.argv[1]))
