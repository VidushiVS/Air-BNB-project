"""Play the part of the Rebooking agent and look for a home for CASE-1."""

import asyncio

from fastmcp import Client

import server


async def main():
    server.use_agent("rebooking")
    async with Client(server.mcp) as client:
        print("Tools:", [tool.name for tool in await client.list_tools()])
        result = await client.call_tool("search_homes", {"case_id": "CASE-1"})
        for home in result.structured_content["homes"]:
            print(home["listing_id"], home["total_price"], home["title"])


asyncio.run(main())
