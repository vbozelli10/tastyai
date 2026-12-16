"""The real `tastyai-mcp` command, started as a child process over stdio (design D2, D3, D10).

No test in this module opens an index in the test process: the child needs it.
"""

import asyncio
import json
import subprocess
import sys

import pytest

from tastyai.recipes_mcp.__main__ import BUILD_COMMAND, EXIT_NO_INDEX

COMMAND = [sys.executable, "-m", "tastyai.recipes_mcp"]
TOOLS = {"search_recipes", "get_recipe", "compare_recipes"}


# ---------------------------------------------------------------- 3.2 index missing


def test_index_missing_exits_with_the_build_command(tmp_path):
    done = subprocess.run([*COMMAND, "--data-dir", str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert done.returncode == EXIT_NO_INDEX != 0
    assert BUILD_COMMAND in done.stderr and "not found" in done.stderr
    assert done.stdout == ""


# ---------------------------------------------------------------- 3.3 only protocol messages on standard output


@pytest.mark.slow
def test_startup_and_a_call_write_only_protocol_messages_to_standard_output(small_index):
    """Speak the protocol by hand so every line the server writes can be inspected."""
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "search_recipes", "arguments": {"query": "chicken dinner", "limit": 2}}},
    ]
    process = subprocess.Popen(
        [*COMMAND, "--data-dir", str(small_index["child"].data_dir)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        lines = []
        for request in requests:
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            if "id" in request:  # wait for the answer before sending the next message
                while True:
                    line = process.stdout.readline()
                    assert line, f"server stopped: {process.stderr.read()[-2000:]}"
                    lines.append(line)
                    if json.loads(line).get("id") == request["id"]:
                        break
        process.stdin.close()
        lines += process.stdout.readlines()
        process.wait(timeout=30)
    finally:
        process.kill()
    messages = [json.loads(line) for line in lines]  # every line is JSON
    assert all(m.get("jsonrpc") == "2.0" for m in messages)
    answer = next(m for m in messages if m.get("id") == 2)
    assert answer["result"]["structuredContent"]["count"] == 2
    assert "ready" in process.stderr.read()  # logging went to standard error


# ---------------------------------------------------------------- 10.1 the real server on the real index


@pytest.mark.slow
@pytest.mark.full_data
def test_real_server_over_stdio_lists_tools_and_searches(full_paths):
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    if not full_paths.qdrant.exists():
        pytest.skip("search index missing: run `tastyai-data run index`")

    async def session():
        transport = StdioTransport(command=COMMAND[0], args=COMMAND[1:], cwd=str(full_paths.data_dir.parent))
        async with Client(transport, init_timeout=120) as client:
            tools = {t.name for t in await client.list_tools()}
            found = await client.call_tool(
                "search_recipes", {"query": "low-carb Italian dinner", "max_total_minutes": 30, "low_carb": True}
            )
            return tools, found.structured_content

    tools, content = asyncio.run(session())
    assert tools == TOOLS
    assert content["count"] == 10
    assert all(r["total_minutes"] <= 30 and r["low_carb"] for r in content["recipes"])
