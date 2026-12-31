"""源码命令行入口。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend" / "src"))

from dgutbot.agent.cli import run

if __name__ == "__main__":
    raise SystemExit(run())
