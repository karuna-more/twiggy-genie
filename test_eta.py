import asyncio, os, json, httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    headers = {"Authorization": f"Bearer {os.environ['TWIGGY_TOKEN']}"}

    async with httpx2.AsyncClient(headers=headers) as client:
        async with streamable_http_client(
            "http://127.0.0.1:8000/mcp/",
            http_client=client
        ) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                added = await session.call_tool(
                    "add_to_cart",
                    {"dish_id": "D0101", "quantity": 1}
                )
                if added.is_error:
                    print("Cart error:", added.content)
                    return

                placed = await session.call_tool(
                    "place_order",
                    {"confirmed": True, "high_value_confirmed": False}
                )
                if placed.is_error:
                    print("Order error:", placed.content)
                    return

                data = json.loads(placed.content[0].text)
                order_id = data["order_id"]
                print("New order:", order_id)

                response = await client.get(
                    f"http://127.0.0.1:8000/api/orders/{order_id}"
                )
                print("\nETA RESULT:")
                print(json.dumps(response.json(), indent=2))

asyncio.run(main())
