import asyncio
import os
import json
import httpx2

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    headers = {"Authorization": f"Bearer {os.environ['TWIGGY_TOKEN']}"}

    async with httpx2.AsyncClient(headers=headers) as client:
        async with streamable_http_client(
            "http://127.0.0.1:8000/mcp/",
            http_client=client
        ) as (read_stream, write_stream):

            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                print("1. ADDING PAV BHAJI...")
                added = await session.call_tool(
                    "add_to_cart",
                    {"dish_id": "D0101", "quantity": 1}
                )
                if added.is_error:
                    print("Add failed:", added.content)
                    return
                print(added.content)

                print("\n2. PLACING ORDER...")
                placed = await session.call_tool(
                    "place_order",
                    {"confirmed": True, "high_value_confirmed": False}
                )
                if placed.is_error:
                    print("Order failed:", placed.content)
                    return

                data = json.loads(placed.content[0].text)
                order_id = data["order_id"]
                print("Order:", data)

                print("\n3. STARTING SIMULATOR...")
                response = await client.post(
                    f"http://127.0.0.1:8000/api/orders/{order_id}/simulate"
                )
                print("Simulator:", response.status_code, response.text)

                if response.status_code != 200:
                    return

                print("\n4. TRACKING AUTOMATIC STATUS UPDATES...")
                for i in range(6):
                    result = await session.call_tool(
                        "track_order", {"order_id": order_id}
                    )
                    print(f"Check {i + 1}:", result.content)
                    await asyncio.sleep(3)

                print("\nLIFECYCLE TEST COMPLETED.")


if __name__ == "__main__":
    asyncio.run(main())
