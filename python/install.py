#!/usr/bin/env python3
"""Auto-installer for the Alpaca Trading MCP server.

Detects your OS and writes the server configuration into the Claude Desktop
config file, similar to the official alpacahq/alpaca-mcp-server install.py.

Usage:
    python install.py
"""

import json
import os
import platform
import subprocess
import sys
from pathlib import Path


def get_config_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    elif system == "Windows":
        return Path(os.environ.get("APPDATA", "")) / "Claude" / "claude_desktop_config.json"
    elif system == "Linux":
        return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"
    else:
        raise RuntimeError(f"Unsupported platform: {system}")


def find_uv() -> str:
    """Return path to uv binary, or raise if not installed."""
    for candidate in ["uv", str(Path.home() / ".cargo" / "bin" / "uv")]:
        try:
            subprocess.run([candidate, "--version"], capture_output=True, check=True)
            return candidate
        except (subprocess.CalledProcessError, FileNotFoundError):
            continue
    raise RuntimeError(
        "uv is not installed. Install it from https://docs.astral.sh/uv/#installation "
        "and re-run this script."
    )


def get_server_path() -> str:
    """Resolve absolute path to the server module for direct-Python installs."""
    return str(Path(__file__).parent / "src" / "alpaca_trading_mcp" / "server.py")


def prompt(msg: str, default: str = "") -> str:
    val = input(f"{msg} [{default}]: ").strip()
    return val if val else default


def main() -> None:
    print("\n  Alpaca Trading MCP — Installer\n" + "─" * 40)

    api_key = prompt("Alpaca API Key")
    secret_key = prompt("Alpaca Secret Key")
    paper = prompt("Paper trading? (yes/no)", "yes").lower().startswith("y")

    config_path = get_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    config: dict = {}
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text())
        except json.JSONDecodeError:
            print(f"  Warning: existing config at {config_path} is malformed — overwriting.")

    try:
        uv = find_uv()
        command = uv
        args = ["run", "--with", "alpaca-trading-mcp", "alpaca-mcp-server"]
    except RuntimeError:
        print("  uv not found — falling back to 'python' direct launch.")
        command = sys.executable
        args = [get_server_path()]

    mcp_entry = {
        "command": command,
        "args": args,
        "env": {
            "ALPACA_API_KEY": api_key,
            "ALPACA_SECRET_KEY": secret_key,
            "ALPACA_PAPER": "true" if paper else "false",
        },
    }

    config.setdefault("mcpServers", {})["alpaca-trading"] = mcp_entry
    config_path.write_text(json.dumps(config, indent=2))

    mode = "paper" if paper else "LIVE"
    print(f"\n  Installed! ({mode} trading mode)")
    print(f"  Config written to: {config_path}")
    print("  Restart Claude Desktop to activate the Alpaca Trading MCP server.\n")


if __name__ == "__main__":
    main()
