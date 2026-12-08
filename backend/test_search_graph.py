
import asyncio

from graph.workflow import research_graph
from mcp_client.mcp_client import ArxivMCPClient


async def main():
    client = ArxivMCPClient()

    # Connect MCP before starting the graph
    await client.connect()

    try:
        result = await research_graph.ainvoke(
            {
                "query": "machine learning",
                "task": "search",
            },
            config={
                "configurable": {
                    "mcp_client": client
                }
            },
        )

        print("\nSearch Agent Output:")
        print(result["output"])

    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
