#!/usr/bin/env python
"""
Example Village Builder using MCP Tools

This script demonstrates how to use the Evennia MCP Building Server to create
a classic DIKU/ROM-style village with shops, tavern, and connecting areas.

Usage:
    1. Start the Evennia MCP Building Server
    2. Run this script to create village areas
    3. The script will call MCP tools to build rooms and exits

This creates a village layout similar to classic MUD starting towns.
"""

import asyncio
import json
from typing import Any, Dict

# Village Layout Plan
VILLAGE_PLAN = {
    "village_square": {
        "name": "Village Square",
        "desc": "This is the heart of the village, a large cobblestone square surrounded by shops and houses. A stone fountain bubbles merrily in the center, and villagers go about their daily business. The square connects to various shops and important buildings.",
        "exits": {
            "north": "blacksmith_shop",
            "east": "general_store",
            "south": "tavern",
            "west": "temple",
        },
    },
    "blacksmith_shop": {
        "name": "The Iron Forge",
        "desc": "The air is thick with smoke and the ring of hammer on anvil. Weapons and armor hang from the walls, and a large forge dominates one corner. The muscular blacksmith works tirelessly, crafting equipment for adventurers.",
        "exits": {"south": "village_square"},
    },
    "general_store": {
        "name": "Merchant's Supplies",
        "desc": "Shelves lined with all manner of goods fill this cramped shop. Everything from rope and torches to dried food and simple tools can be found here. The proprietor eyes customers carefully from behind the counter.",
        "exits": {"west": "village_square"},
    },
    "tavern": {
        "name": "The Prancing Pony",
        "desc": "A warm, inviting tavern filled with the sound of laughter and clinking mugs. Wooden tables and benches fill the room, and a large fireplace crackles against one wall. This is where travelers gather to share news and stories.",
        "exits": {"north": "village_square", "up": "tavern_rooms"},
    },
    "temple": {
        "name": "Temple of Light",
        "desc": "A peaceful sanctuary with high vaulted ceilings and stained glass windows that cast colorful patterns on the stone floor. Wooden pews face a simple altar where a holy symbol gleams in the candlelight.",
        "exits": {"east": "village_square"},
    },
    "tavern_rooms": {
        "name": "Tavern Guest Rooms",
        "desc": "A narrow hallway lined with simple but clean guest rooms. Weary travelers can rent a room here for the night, away from the noise of the common room below.",
        "exits": {"down": "tavern"},
    },
}


class VillageBuilder:
    """Builds a village using MCP tools"""

    def __init__(self, mcp_client=None):
        """Initialize with optional MCP client for real building"""
        self.mcp_client = mcp_client
        self.built_rooms = {}

    async def call_mcp_tool(self, tool_name: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Call an MCP tool (simulated if no client provided)"""
        if self.mcp_client:
            # Real MCP call would go here
            return await self.mcp_client.call_tool(tool_name, params)
        else:
            # Simulate successful building
            print(f"[SIMULATED] Calling MCP tool '{tool_name}' with params:")
            print(f"  {json.dumps(params, indent=2)}")

            if tool_name == "dig_room":
                return {
                    "success": True,
                    "message": f"Room '{params['room_name']}' created successfully",
                    "data": {
                        "id": len(self.built_rooms) + 100,
                        "key": params["room_name"],
                        "description": params.get("room_desc", ""),
                        "exits": [],
                    },
                }
            elif tool_name == "create_exit":
                return {
                    "success": True,
                    "message": f"Exit '{params['exit_name']}' created successfully",
                }

            return {"success": True, "message": "Operation completed"}

    async def build_room(
        self, room_id: str, room_data: Dict[str, Any], from_room: str = None, from_exit: str = None
    ) -> bool:
        """Build a single room with MCP tools"""
        print(f"\n=== Building {room_data['name']} ===")

        # Prepare room creation parameters
        params = {"room_name": room_data["name"], "room_desc": room_data["desc"]}

        # Add exit information if coming from another room
        if from_room and from_exit:
            # Find the return exit direction
            return_exit = None
            if from_room in VILLAGE_PLAN:
                for exit_dir, target in VILLAGE_PLAN[from_room]["exits"].items():
                    if target == room_id:
                        return_exit = exit_dir
                        break

            if return_exit:
                params["exit_to_there"] = from_exit
                params["exit_to_here"] = return_exit

        # Create the room
        result = await self.call_mcp_tool("dig_room", params)

        if result.get("success"):
            self.built_rooms[room_id] = result.get("data", {})
            print(f"✓ Successfully created {room_data['name']}")
            return True
        else:
            print(
                f"✗ Failed to create {room_data['name']}: {result.get('message', 'Unknown error')}"
            )
            return False

    async def build_village(self) -> bool:
        """Build the entire village"""
        print("Building Classic MUD Village")
        print("=" * 50)
        print("This will create a village layout inspired by classic DIKU/ROM starting towns.")
        print("The village includes: Square, Blacksmith, General Store, Tavern, and Temple.")
        print()

        # Start with the village square (central hub)
        success = await self.build_room("village_square", VILLAGE_PLAN["village_square"])
        if not success:
            print("Failed to create village square - aborting")
            return False

        # Build connected rooms
        built_order = ["blacksmith_shop", "general_store", "tavern", "temple", "tavern_rooms"]

        for room_id in built_order:
            room_data = VILLAGE_PLAN[room_id]

            # Find which direction this room connects from (usually village square)
            from_room = None
            from_exit = None

            # Check which room has an exit leading to this room
            for check_room_id, check_room_data in VILLAGE_PLAN.items():
                if check_room_id in self.built_rooms:  # Only consider already built rooms
                    for exit_dir, target_room in check_room_data["exits"].items():
                        if target_room == room_id:
                            from_room = check_room_id
                            from_exit = exit_dir
                            break
                    if from_room:
                        break

            success = await self.build_room(room_id, room_data, from_room, from_exit)
            if not success:
                print(f"Warning: Failed to create {room_data['name']}")

        print("\n" + "=" * 50)
        print("Village Construction Complete!")
        print(f"Built {len(self.built_rooms)} rooms:")
        for room_id, room_data in self.built_rooms.items():
            print(f"  - {room_data.get('key', room_id)} (#{room_data.get('id', 'unknown')})")

        print("\nThe village is ready for adventurers!")
        return True


async def main():
    """Main function to demonstrate village building"""
    print("Evennia MCP Village Builder Example")
    print("This demonstrates building a classic MUD village using MCP tools.")
    print()

    # Create village builder (using simulation mode)
    builder = VillageBuilder()

    # Build the village
    success = await builder.build_village()

    if success:
        print("\n✅ Village building demonstration completed successfully!")
        print("\nTo use this with a real MCP server:")
        print("1. Start the Evennia MCP Building Server")
        print("2. Connect an MCP client to the server")
        print("3. Pass the client to VillageBuilder(mcp_client=client)")
        print("4. Run builder.build_village() to create the actual rooms")
    else:
        print("\n❌ Village building demonstration failed")


if __name__ == "__main__":
    asyncio.run(main())
