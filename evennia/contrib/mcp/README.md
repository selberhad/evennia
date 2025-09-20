# Evennia MCP (Model Context Protocol) Integration

This contrib provides Model Context Protocol (MCP) server functionality for Evennia, enabling external applications and AI agents to interact with your MUD through structured tool interfaces.

## Overview

The MCP integration transforms Evennia into a tool server that external applications can connect to via Server-Sent Events (SSE). This enables:

- **AI Agent Integration**: Connect autonomous AI agents to your MUD for world-building and exploration
- **External Tooling**: Build admin interfaces, mobile apps, or other external applications
- **Structured API Access**: Type-safe, documented tool interfaces instead of raw telnet commands
- **Real-time Communication**: SSE transport for low-latency interactions

## Architecture

- **JWT Authentication**: Secure token-based authentication with character context
- **SSE Transport**: Real-time bidirectional communication via Server-Sent Events
- **Tool-based Interface**: Structured commands exposed as MCP tools with schemas
- **Django Integration**: Built on Evennia's web framework for seamless integration

## Installation & Setup

### 1. Enable the Contrib

Add the MCP contrib to your game's `settings.py`:

```python
# Add MCP URLs to your web interface
INSTALLED_APPS = [
    # ... other apps
    'evennia.contrib.mcp',
]

# Include MCP authentication URLs
urlpatterns = [
    # ... other URLs
    url(r'^mcp-auth/', include('evennia.contrib.mcp.auth_urls')),
]
```

### 2. Run MCP Server

Start the MCP server (typically on port 8080):

```bash
python evennia/contrib/mcp/building_server.py
```

### 3. Authentication Endpoint

The JWT auth endpoint will be available at:
```
POST http://localhost:4001/mcp-auth/token/
```

## Available Tools

### Building Tools
- **`dig_room`**: Create new rooms with optional exits and teleportation
- **`create_exit`**: Connect rooms with directional exits  
- **`set_description`**: Update object descriptions
- **`create_object`**: Create objects, NPCs, or items with full customization

### Inspection Tools
- **`examine_object`**: Get detailed technical information about objects
- **`find_objects`**: Search for objects by name and type

### Utility Tools
- **`execute_command`**: Run arbitrary Evennia commands
- **`teleport`**: Move between locations quickly
- **`python_exec`**: Execute Python code with persistent state
- **`help`**: Access Evennia's help system

### Character Management
- **`create_character`**: Create new characters for agent use
- **`delete_character`**: Remove characters (with confirmation)
- **`destroy_object`**: Delete objects (with confirmation)

## Usage Examples

### Basic Connection (Node.js)

```javascript
import { Client } from "@modelcontextprotocol/sdk/client";
import { SSEClientTransport } from "@modelcontextprotocol/sdk/client/sse.js";

// Authenticate
const authResponse = await fetch('http://127.0.0.1:4001/mcp-auth/token/', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    username: 'your_username',
    password: 'your_password', 
    character_id: 1
  })
});
const { token } = await authResponse.json();

// Connect to MCP server
const transport = new SSEClientTransport(new URL('http://localhost:8080/sse'), {
  eventSourceInit: { headers: { Authorization: `Bearer ${token}` } },
  requestInit: { headers: { Authorization: `Bearer ${token}` } }
});

const client = new Client({ name: "MyApp", version: "1.0.0" });
await client.connect(transport);

// Use tools
const result = await client.callTool({
  name: "dig_room",
  arguments: { 
    room_name: "Test Chamber",
    room_desc: "A simple test room",
    teleport: true
  }
});
```

### Creating a Simple Builder

```javascript
// Create a room
await client.callTool({
  name: "dig_room", 
  arguments: {
    room_name: "Village Square",
    room_desc: "The heart of the village, where merchants gather",
    exit_to_there: "square",
    exit_to_here: "out"
  }
});

// Add an NPC  
await client.callTool({
  name: "create_object",
  arguments: {
    obj_name: "Village Elder", 
    description: "A wise old man who knows the village's secrets",
    typeclass: "evennia.contrib.rpg.llm.llm_npc.LLMNPC",
    drop: true
  }
});
```

## Development Patterns

### Tool Response Format

All tools return a standardized `BuildingResult`:

```python
{
    "success": bool,      # Operation succeeded
    "message": str,       # Human-readable result  
    "data": dict | None,  # Structured data (optional)
    "error": str | None   # Error message if failed
}
```

### Adding Custom Tools

```python
@self.app.tool()
async def my_custom_tool(
    param: str,
    ctx: Context = None,
) -> BuildingResult:
    """
    Description of what this tool does.
    Shows up in MCP tool listings and documentation.
    """
    # Get authenticated character from JWT context
    executor = await self._executor_from_ctx(ctx)
    
    # Your implementation here
    result = await executor.execute_some_action(param)
    
    return BuildingResult(
        success=True,
        message="Action completed successfully",
        data={"result": result}
    )
```

### Security Considerations

- **JWT Validation**: All tools extract character/account context from JWT tokens
- **Permission Checks**: Validate user permissions before operations  
- **Confirmation Required**: Destructive operations require explicit `confirm=True`
- **Input Sanitization**: Use proper quoting for command parameters
- **Logging**: Security-sensitive operations are logged via `ev_logger.log_sec()`

## Configuration

### Server Settings

The MCP server can be configured via environment variables or command-line arguments:

```bash
# Default configuration
python building_server.py --host 0.0.0.0 --port 8080 --auth-url http://127.0.0.1:4001/mcp-auth/token/
```

### JWT Token Settings

Tokens include character context and expire after a configurable period. Configure in your Evennia settings:

```python
# JWT configuration (optional)
MCP_JWT_SECRET_KEY = 'your-secret-key'  # Defaults to Django SECRET_KEY
MCP_JWT_ALGORITHM = 'HS256'
MCP_TOKEN_EXPIRE_HOURS = 24
```

## Advanced Usage

### Multi-Agent Coordination

Create separate characters for different agents:

```javascript
// Create specialized agent characters
const builderChar = await client.callTool({
  name: "create_character",
  arguments: { char_name: "BuilderAgent", description: "Autonomous builder" }
});

const explorerChar = await client.callTool({
  name: "create_character", 
  arguments: { char_name: "ExplorerAgent", description: "Area explorer" }
});
```

### Python Scripting Integration

Execute complex operations via Python:

```javascript
await client.callTool({
  name: "python_exec",
  arguments: {
    code: `
# Create a complete village
rooms = ["Village Square", "Blacksmith Shop", "Tavern", "Temple"]
for i, room_name in enumerate(rooms):
    room = create_object("typeclasses.rooms.Room", key=room_name)
    room.db.desc = f"This is the {room_name.lower()}"
    print(f"Created {room_name} (#{room.id})")
    `
  }
});
```

## Testing

Run the included tests:

```bash
python manage.py test evennia.contrib.mcp.tests
```

For integration testing with actual agents, see the example scripts in the main project's `agents/` directory.

## Troubleshooting

### Common Issues

**MCP Server Won't Start**
- Check port 8080 isn't in use: `lsof -i :8080`
- Verify Evennia is running on port 4001
- Check authentication endpoint is accessible

**JWT Authentication Fails** 
- Verify username/password are correct
- Check character_id exists and user has access
- Confirm auth endpoint URL is correct (`http://127.0.0.1:4001/mcp-auth/token/`)

**Tools Return Permission Errors**
- Verify JWT token includes correct character context
- Check character has necessary permissions for the operation
- Some tools require Developer or Admin permissions

### Debug Logging

Enable debug logging for troubleshooting:

```python
import logging
logging.getLogger('evennia.contrib.mcp').setLevel(logging.DEBUG)
```

## Related Documentation

- [AGENTS.md](../../AGENTS.md) - Complete guide for developing AI agents
- [Model Context Protocol Specification](https://modelcontextprotocol.io/docs) - Official MCP documentation
- [FastMCP Framework](https://github.com/jlowin/fastmcp) - The underlying MCP server framework

## License

This contrib is part of Evennia and follows the same BSD license.