"""
FastMCP Server for Evennia Building Functionality

This contrib provides a FastMCP server that exposes Evennia's building commands
through MCP tools, particularly focused on room and exit creation for building
MUD areas like villages.

Installation:
    pip install fastmcp

Usage:
    from evennia.contrib.mcp.building_server import EvenniaBuilderServer
    server = EvenniaBuilderServer()
    server.run()

The server exposes tools for:
- Room creation (@dig)
- Exit management (@open)
- Object creation (@create)
- Object inspection (@examine, @find)  
- Setting descriptions (@desc)
- Help system access (help topics and commands)
- General command execution (any Evennia command)
"""

import logging
import re
from typing import Any, Dict, List, Optional

import jwt as jwt_lib

try:
    from fastmcp import FastMCP
    from fastmcp.server.auth import JWTVerifier
    from fastmcp.server.context import Context
    from pydantic import BaseModel, Field
except ImportError:
    raise ImportError("FastMCP is required for this contrib. Install with: pip install fastmcp")

from django.conf import settings
from asgiref.sync import sync_to_async

from evennia import AccountDB, ObjectDB
from evennia.utils import create, logger as ev_logger
# Using execute_cmd instead of importing individual command classes

logger = logging.getLogger(__name__)

# Regex for extracting dbrefs from command output
_DBREF_RE = re.compile(r"#(\d+)")


# Pydantic models for MCP tool inputs/outputs
class RoomCreationInput(BaseModel):
    """Input model for room creation"""

    room_name: str = Field(..., description="Name of the new room")
    room_desc: str = Field("", description="Description of the room")
    exit_to_there: str = Field("", description="Exit name from current location to new room")
    exit_to_here: str = Field("", description="Return exit name from new room to current location")
    teleport: bool = Field(False, description="Whether to teleport to the new room after creation")


class ExitCreationInput(BaseModel):
    """Input model for exit creation"""

    exit_name: str = Field(..., description="Name of the exit to create")
    destination: str = Field(..., description="Destination room (name or #dbref)")
    return_exit: str = Field("", description="Optional return exit name")


class DescriptionInput(BaseModel):
    """Input model for setting descriptions"""

    obj_id: int = Field(..., description="Object ID to set description on")
    description: str = Field(..., description="New description text")


class ExamineInput(BaseModel):
    """Input model for examining objects"""

    obj_id: int = Field(..., description="Object ID to examine")


class FindInput(BaseModel):
    """Input model for finding objects"""

    search_term: str = Field(..., description="Search term to find objects")
    obj_type: str = Field("room", description="Type of object to find (room, exit, object)")


class ObjectCreationInput(BaseModel):
    """Input model for object creation"""

    obj_name: str = Field(..., description="Name of the new object")
    description: str = Field("", description="Description of the object")
    aliases: List[str] = Field(default_factory=list, description="List of aliases for the object")
    typeclass: str = Field("", description="Optional typeclass path (e.g., 'typeclasses.objects.Weapon')")
    location: str = Field("", description="Location to place object (room name or #dbref, empty for inventory)")
    drop: bool = Field(False, description="Whether to drop object in current location instead of inventory")


class TeleportInput(BaseModel):
    """Input model for teleportation"""

    destination: str = Field(..., description="Destination to teleport to (room name or #dbref)")


class DestroyObjectInput(BaseModel):
    """Input model for destroying objects"""

    obj_id: int = Field(..., description="Object ID to destroy")
    confirm: bool = Field(False, description="Confirmation flag - must be True to actually destroy the object")


class PythonExecInput(BaseModel):
    """Input model for executing Python code blocks"""

    code: str = Field(..., description="Multi-line Python code to execute")


class CommandExecutionInput(BaseModel):
    """Input model for general command execution"""

    command: str = Field(..., description="The Evennia command to execute (e.g., 'look', '@stats', 'say Hello')")
    raw: bool = Field(False, description="Whether to execute as raw command without processing")


class HelpInput(BaseModel):
    """Input model for help queries"""

    topic: str = Field("", description="Command name to get basic info for (empty for command list)")


class CharacterCreationInput(BaseModel):
    """Input model for character creation"""

    char_name: str = Field(..., description="Name of the new character")
    description: str = Field("This is a character.", description="Character description")
    typeclass: str = Field("", description="Optional typeclass path for the character (e.g., 'typeclasses.characters.AgentNPC')")


class CharacterDeletionInput(BaseModel):
    """Input model for character deletion"""

    char_name: str = Field(..., description="Name of character to delete")
    confirm: bool = Field(False, description="Confirmation flag - must be True to proceed with deletion")


class BatchCommandInput(BaseModel):
    """Input model for batch command execution"""

    file_path: str = Field(..., description="Python path to the batch command file (e.g., 'examples.build_village')")
    interactive: bool = Field(False, description="Whether to run in interactive mode for step-by-step control")


class ObjectInfo(BaseModel):
    """Object information output"""

    id: int
    key: str
    typeclass: str
    location: Optional[int] = None
    aliases: List[str] = Field(default_factory=list)


class RoomInfo(BaseModel):
    """Room information output"""

    id: int
    key: str
    description: str
    location: Optional[int] = None
    exits: List[Dict[str, Any]] = Field(default_factory=list)


class ExitInfo(BaseModel):
    """Exit information output"""

    id: int
    key: str
    destination: Optional[int] = None
    source: Optional[int] = None
    aliases: List[str] = Field(default_factory=list)


class BuildingResult(BaseModel):
    """Standard building operation result"""

    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class EvenniaCommandExecutor:
    """
    Executes Evennia building commands and returns structured results
    """

    def __init__(self, character=None, account=None):
        """Initialize with provided character and account (no ORM calls)"""
        self.character = character
        self.account = account

    @classmethod
    @sync_to_async
    def create_with_superuser(cls):
        """Create executor with superuser character (async factory method)"""
        # Find the first superuser account instead of hardcoding #1
        account = AccountDB.objects.filter(is_superuser=True).first()
        if not account:
            raise RuntimeError("No superuser account found. Please create one first.")
        
        # Get the first character or create one if needed
        characters = list(account.characters)
        if characters:
            character = characters[0]
            
            # Ensure character has a proper location
            if not character.location:
                # Move to home if no location
                if character.home:
                    character.move_to(character.home, quiet=True)
                else:
                    # Fallback to default home
                    default_home = cls._get_default_home_sync()
                    character.move_to(default_home, quiet=True)
                    character.home = default_home
        else:
            # Create a builder character if none exists
            default_home = cls._get_default_home_sync()
            character = create.create_object(
                key="Builder",
                location=default_home,
                home=default_home,
                account=account,
            )
        
        if not character:
            raise RuntimeError("Failed to create or find character for superuser")
            
        return cls(character=character, account=account)

    @staticmethod
    def _get_default_home_sync():
        """Get the default home location using settings.DEFAULT_HOME (sync version)"""
        try:
            # Parse the ID from DEFAULT_HOME (e.g., "#2" -> 2)
            home_id = int(settings.DEFAULT_HOME.lstrip('#'))
            return ObjectDB.objects.get(id=home_id)
        except (ValueError, ObjectDB.DoesNotExist):
            # Fallback to searching for "Limbo" if DEFAULT_HOME doesn't exist or is malformed
            from evennia.utils import search as ev_search
            limbo_matches = ev_search.search_object("Limbo")
            if limbo_matches:
                return limbo_matches[0]
            else:
                raise RuntimeError(
                    f"Could not resolve DEFAULT_HOME ('{settings.DEFAULT_HOME}') "
                    "and no 'Limbo' room found. Please check your game setup."
                )

    @sync_to_async
    def _execute_cmd_with_capture(self, cmd_string: str) -> BuildingResult:
        """Execute command via execute_cmd and capture output"""
        try:
            # Capture output by temporarily replacing character.msg
            output_buffer = []
            original_msg = self.character.msg
            
            def capture_msg(*args, **kwargs):
                # Handle both positional args and keyword args
                text = ""
                if args:
                    # Traditional positional args (used by @find, @create, etc.)
                    text = " ".join(str(a) for a in args)
                elif 'text' in kwargs:
                    # Keyword text arg (used by look, help, inventory, etc.)
                    text_data = kwargs['text']
                    if isinstance(text_data, tuple):
                        # Handle tuple format like (desc, {"type": "look"})
                        text = str(text_data[0])
                    else:
                        # Handle simple text
                        text = str(text_data)
                
                if text:
                    output_buffer.append(text)
            
            self.character.msg = capture_msg
            
            try:
                # Use Evennia's standard command execution
                self.character.execute_cmd(cmd_string)
                success = True
                error = None
            except Exception as e:
                success = False 
                error = str(e)
                logger.exception("Command execution failed")
            finally:
                self.character.msg = original_msg
                
            return BuildingResult(success=success, message="\n".join(output_buffer), error=error)
            
        except Exception as e:
            logger.exception("Command execution setup failed")
            return BuildingResult(success=False, message="", error=f"Command execution setup failed: {e}")

    def _quote(self, s: str) -> str:
        """Quote strings only when absolutely necessary for Evennia commands"""
        # Only quote if string contains characters that would break command parsing
        # Spaces are fine for object names, only quote for syntax-breaking characters
        if any(ch in s for ch in ['=', ';', ':', '"', '\n', '\r']):
            # Escape quotes but preserve newlines for descriptions
            escaped = s.replace('"', '\\"')
            return f'"{escaped}"'
        return s
    
    def _q_dbref_or_name(self, s: str) -> str:
        """Quote names but leave dbrefs unquoted"""
        s = s.strip()
        return s if s.startswith("#") else self._quote(s)

    async def dig_room_async(self, params: RoomCreationInput) -> BuildingResult:
        """Create room using @dig command (async version)"""
        # Build the @dig command string with proper quoting
        room_name = self._quote(params.room_name.strip())
        parts = [f"@dig {room_name}"]
        
        # Handle exits and description using proper @dig syntax:
        # @dig roomname = exit_to_there, exit_to_here
        # OR @dig roomname:typeclass = exit_to_there, exit_to_here
        if params.exit_to_there or params.room_desc:
            parts.append(" = ")
            
            # Add exit to the new room if specified
            if params.exit_to_there:
                parts.append(self._quote(params.exit_to_there.strip()))
                
                # Add return exit if specified
                if params.exit_to_here:
                    parts.append(f", {self._quote(params.exit_to_here.strip())}")
            
            # If we have a room description but no exits, we need to set it after creation
            # because @dig syntax requires exits in the = section
        
        cmd_string = "".join(parts)
        
        # Execute the dig command
        result = await self._execute_cmd_with_capture(cmd_string)
        
        # Set room description if specified and command was successful
        if result.success and params.room_desc:
            # Extract the room dbref from the dig result
            m = _DBREF_RE.search(result.message or "")
            if m:
                room_id = m.group(1)
                desc_quoted = self._quote(params.room_desc.strip())
                desc_cmd = f"@desc #{room_id} = {desc_quoted}"
                desc_result = await self._execute_cmd_with_capture(desc_cmd)
                if not desc_result.success:
                    result.message += f"\n(description setting failed: {desc_result.error or desc_result.message or 'unknown error'})"
            else:
                result.message += "\n(description skipped: could not determine new room #dbref)"
        
        # Handle teleport if requested and dig was successful
        if result.success and params.teleport:
            m = _DBREF_RE.search(result.message or "")
            if m:
                tel_result = await self._execute_cmd_with_capture(f"@tel #{m.group(1)}")
                if not tel_result.success:
                    result.message += f"\n(teleport failed: {tel_result.error or 'unknown error'})"
            else:
                result.message += "\n(teleport skipped: could not determine new room #dbref)"
                
        return result

    async def create_exit_async(self, params: ExitCreationInput) -> BuildingResult:
        """Create exit using @open command (async version)"""
        # Build the @open command string with proper quoting
        exit_name = self._quote(params.exit_name.strip())
        parts = [f"@open {exit_name}"]
        
        if params.return_exit:
            return_exit = self._quote(params.return_exit.strip())
            parts.append(f";{return_exit}")
            
        destination = self._q_dbref_or_name(params.destination.strip())
        parts.append(f" = {destination}")
        
        cmd_string = "".join(parts)
        return await self._execute_cmd_with_capture(cmd_string)


    async def set_description_async(self, params: DescriptionInput) -> BuildingResult:
        """Set description on an object using @desc command (async version)"""
        description_quoted = self._quote(params.description)
        cmd_string = f"@desc #{params.obj_id} = {description_quoted}"
        return await self._execute_cmd_with_capture(cmd_string)


    async def examine_object_async(self, params: ExamineInput) -> BuildingResult:
        """Examine an object using @examine command (async version)"""
        cmd_string = f"@examine #{params.obj_id}"
        return await self._execute_cmd_with_capture(cmd_string)


    async def find_objects_async(self, params: FindInput) -> BuildingResult:
        """Find objects using @find command (async version)"""
        # Build @find command with proper quoting
        # The obj_type parameter could be used to filter results post-command if needed
        search_term_quoted = self._quote(params.search_term)
        cmd_string = f"@find {search_term_quoted}"
        return await self._execute_cmd_with_capture(cmd_string)

    async def create_object_async(self, params: ObjectCreationInput) -> BuildingResult:
        """Create object using @create command (async version)"""
        # Build the @create command string with proper quoting
        obj_name_quoted = self._quote(params.obj_name.strip())
        
        # Start with the base command
        base_cmd = "@create/drop" if params.drop else "@create"
        
        # Build the name;alias1;alias2 part (to be quoted)
        name_parts = [params.obj_name.strip()]
        
        # Add aliases to the name part
        if params.aliases:
            name_parts.extend(alias.strip() for alias in params.aliases if alias.strip())
        
        # Join with semicolons and quote just the name/alias part
        name_part = ";".join(name_parts)
        name_part_quoted = self._quote(name_part)
        
        # Add typeclass if specified (outside the quotes)
        if params.typeclass:
            full_name_with_typeclass = f"{name_part_quoted}:{params.typeclass.strip()}"
        else:
            full_name_with_typeclass = name_part_quoted
            
        # Build command parts
        parts = [base_cmd, f" {full_name_with_typeclass}"]
        
        # Add location if specified
        if params.location:
            location_quoted = self._quote(params.location.strip())
            parts.append(f" = {location_quoted}")
        
        cmd_string = "".join(parts)
        
        # Execute the create command
        result = await self._execute_cmd_with_capture(cmd_string)
        
        # If description was provided, set it after creation
        if result.success and params.description:
            m = _DBREF_RE.search(result.message or "")
            target = f"#{m.group(1)}" if m else self._quote(params.obj_name.strip())
            # Use proper quoting and escape any problematic characters in description
            desc_quoted = self._quote(params.description)
            desc_cmd = f"@desc {target} = {desc_quoted}"
            
            # DEBUG: Log the exact command being executed
            result.message += f"\n(DEBUG: executing desc command: {repr(desc_cmd)})"
            
            desc_result = await self._execute_cmd_with_capture(desc_cmd)
            
            # DEBUG: Log the desc command result
            result.message += f"\n(DEBUG: desc result - success: {desc_result.success}, message: {repr(desc_result.message)}, error: {repr(desc_result.error)})"
            
            if not desc_result.success:
                result.message += f"\n(description setting failed: {desc_result.error or desc_result.message or 'unknown error'})"
        
        return result

    async def execute_command_async(self, params: CommandExecutionInput) -> BuildingResult:
        """Execute arbitrary Evennia command (async version)"""
        command = params.command.strip()
        
        # Basic safety check - prevent obviously dangerous commands
        dangerous_commands = ['@shutdown', '@reload', '@reset']
        command_lower = command.lower()
        
        for dangerous in dangerous_commands:
            if command_lower.startswith(dangerous):
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"Command '{dangerous.strip()}' is not allowed for security reasons"
                )
        
        # Execute the command directly
        return await self._execute_cmd_with_capture(command)

    async def teleport_async(self, params: TeleportInput) -> BuildingResult:
        """Teleport to a destination using @tel command (async version)"""
        # Use dbref-aware quoting for the destination
        destination = self._q_dbref_or_name(params.destination.strip())
        cmd_string = f"@tel {destination}"
        return await self._execute_cmd_with_capture(cmd_string)

    async def destroy_object_async(self, params: DestroyObjectInput) -> BuildingResult:
        """Destroy an object using @destroy command (async version)"""
        # Safety check - require explicit confirmation
        if not params.confirm:
            return BuildingResult(
                success=False,
                message="",
                error="Destruction requires explicit confirmation. Set confirm=True to proceed."
            )
        
        # Use @destroy command with object ID
        cmd_string = f"@destroy #{params.obj_id}"
        return await self._execute_cmd_with_capture(cmd_string)

    @sync_to_async
    def python_exec_async(self, params: PythonExecInput) -> BuildingResult:
        """Execute multi-line Python code using interactive console (async version)"""
        try:
            # Import the console and support functions from system commands
            from evennia.commands.default.system import EvenniaPythonConsole, evennia_local_vars
            
            # Use our proven message capture approach
            output_buffer = []
            original_msg = self.character.msg
            
            def capture_msg(*args, **kwargs):
                # Handle both positional args and keyword args
                text = ""
                if args:
                    # Traditional positional args
                    text = " ".join(str(a) for a in args)
                elif 'text' in kwargs:
                    # Keyword text arg
                    text_data = kwargs['text']
                    if isinstance(text_data, tuple):
                        # Handle tuple format like (desc, {"type": "look"})
                        text = str(text_data[0])
                    else:
                        # Handle simple text
                        text = str(text_data)
                
                if text:
                    output_buffer.append(text)
            
            # Replace character.msg with our capture function
            self.character.msg = capture_msg
            
            try:
                # Create console with local variables
                console = EvenniaPythonConsole(self.character)
                
                # Split code into lines and feed to console
                lines = params.code.strip().split('\n')
                for line in lines:
                    line = line.rstrip()
                    if line:  # Skip empty lines
                        # Push line to console - returns True if more input needed
                        console.push(line)
                
                # Try to execute any remaining incomplete statement
                if hasattr(console, 'buffer') and console.buffer:
                    console.push('')  # Send empty line to try to complete
                    
            finally:
                # Restore original msg function
                self.character.msg = original_msg
            
            # Combine all captured output
            result_message = '\n'.join(output_buffer) if output_buffer else "Code executed successfully (no output)"
            
            return BuildingResult(
                success=True,
                message=result_message,
                error=None
            )
            
        except Exception as e:
            return BuildingResult(
                success=False,
                message="",
                error=f"Python execution failed: {str(e)}"
            )

    @sync_to_async
    def get_help_async(self, params: HelpInput) -> BuildingResult:
        """Get available commands and basic help information (async version)"""
        try:
            # Get the current cmdset for the character
            cmdset = self.character.cmdset.current
            
            topic = params.topic.strip() if params.topic else ""
            
            if not topic:
                # Return list of available commands organized by category
                from collections import defaultdict
                
                commands_by_category = defaultdict(list)
                
                # Get all commands from the cmdset
                for cmd in cmdset:
                    if cmd.access(self.character, "cmd"):  # Check if character can use command
                        category = getattr(cmd, 'help_category', 'General')
                        
                        # Get the main key and aliases
                        key = cmd.key
                        aliases = cmd.aliases if cmd.aliases else []
                        
                        # Format: "command (alias1, alias2)" or just "command" 
                        if aliases:
                            cmd_display = f"{key} ({', '.join(aliases)})"
                        else:
                            cmd_display = key
                            
                        commands_by_category[category].append(cmd_display)
                
                # Format the output
                output_lines = ["Available Commands:"]
                output_lines.append("=" * 50)
                
                for category in sorted(commands_by_category.keys()):
                    output_lines.append(f"\n{category}:")
                    output_lines.append("-" * len(category + ":"))
                    
                    # Sort commands within category
                    for cmd in sorted(commands_by_category[category]):
                        output_lines.append(f"  {cmd}")
                
                output_lines.append(f"\nTotal commands available: {sum(len(cmds) for cmds in commands_by_category.values())}")
                output_lines.append("\nUse 'help <command>' with execute_command tool for detailed help on specific commands.")
                
                return BuildingResult(success=True, message="\n".join(output_lines), error=None)
            
            else:
                # For specific topics, try to find the command and get basic info
                cmd = cmdset.get(topic)
                if cmd and cmd.access(self.character, "cmd"):
                    info_lines = [f"Command: {cmd.key}"]
                    
                    if cmd.aliases:
                        info_lines.append(f"Aliases: {', '.join(cmd.aliases)}")
                    
                    if hasattr(cmd, 'help_category'):
                        info_lines.append(f"Category: {cmd.help_category}")
                    
                    # Try to get the docstring
                    if cmd.__doc__:
                        info_lines.append(f"\nDescription:")
                        info_lines.append(cmd.__doc__.strip())
                    
                    info_lines.append(f"\nFor full help, use: execute_command with 'help {topic}'")
                    
                    return BuildingResult(success=True, message="\n".join(info_lines), error=None)
                else:
                    return BuildingResult(
                        success=False,
                        message="",
                        error=f"Command '{topic}' not found or not accessible"
                    )
                
        except Exception as e:
            logger.exception("Command listing failed")
            return BuildingResult(
                success=False,
                message="",
                error=f"Command listing error: {str(e)}"
            )

    @sync_to_async
    def create_character_async(self, params: CharacterCreationInput) -> BuildingResult:
        """Create a new character using account.create_character (async version)"""
        try:
            # Validate character name
            char_name = params.char_name.strip()
            if not char_name:
                return BuildingResult(
                    success=False,
                    message="",
                    error="Character name cannot be empty"
                )
            
            # Prepare creation parameters
            create_params = {
                'key': char_name,
                'description': params.description
            }
            
            # Add typeclass if specified
            if params.typeclass.strip():
                create_params['typeclass'] = params.typeclass.strip()
            
            # Use account's create_character method
            character, errors = self.account.create_character(**create_params)
            
            if errors:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"Character creation failed: {', '.join(errors)}"
                )
            
            if not character:
                return BuildingResult(
                    success=False,
                    message="",
                    error="Character creation failed for unknown reasons"
                )
            
            # Log the creation for security
            ev_logger.log_sec(
                f"Character Created: {character.key} (#{character.id}) "
                f"by Account: {self.account.key} (IP: {getattr(self.account, 'db_last_login_ip', 'unknown')})"
            )
            
            return BuildingResult(
                success=True,
                message=f"Created character '{character.key}' (#{character.id})",
                data={
                    'character_id': character.id,
                    'character_name': character.key
                },
                error=None
            )
            
        except Exception as e:
            logger.exception("Character creation failed")
            return BuildingResult(
                success=False,
                message="",
                error=f"Character creation error: {str(e)}"
            )

    @sync_to_async
    def delete_character_async(self, params: CharacterDeletionInput) -> BuildingResult:
        """Delete a character permanently (async version)"""
        try:
            # Safety check - require explicit confirmation
            if not params.confirm:
                return BuildingResult(
                    success=False,
                    message="",
                    error="Character deletion requires confirm=True to proceed"
                )
            
            char_name = params.char_name.strip()
            if not char_name:
                return BuildingResult(
                    success=False,
                    message="",
                    error="Character name cannot be empty"
                )
            
            # Find the character among account's characters
            from evennia.utils import utils
            match = [
                char
                for char in utils.make_iter(self.account.characters)
                if char.key.lower() == char_name.lower()
            ]
            
            if not match:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"You have no character named '{char_name}' to delete"
                )
            
            if len(match) > 1:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"Multiple characters found with name '{char_name}'. Contact an admin."
                )
            
            # Get the character to delete
            character = match[0]
            char_id = character.id
            char_key = character.key
            
            # Remove from account's character list
            self.account.characters.remove(character)
            
            # Delete the character
            character.delete()
            
            # Log the deletion for security
            ev_logger.log_sec(
                f"Character Deleted: {char_key} (#{char_id}) "
                f"by Account: {self.account.key} (IP: {getattr(self.account, 'db_last_login_ip', 'unknown')})"
            )
            
            return BuildingResult(
                success=True,
                message=f"Character '{char_key}' (#{char_id}) was permanently deleted",
                data={'deleted_character_id': char_id},
                error=None
            )
            
        except Exception as e:
            logger.exception("Character deletion failed")
            return BuildingResult(
                success=False,
                message="",
                error=f"Character deletion error: {str(e)}"
            )

    async def batchcommand_async(self, params: BatchCommandInput) -> BuildingResult:
        """Execute batch command file using Evennia's batch processor (async version)"""
        try:
            from evennia.utils.batchprocessors import BATCHCMD
            
            # Parse the batch file first to validate it exists and is readable
            try:
                commands = BATCHCMD.parse_file(params.file_path)
            except UnicodeDecodeError as err:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"File encoding error in '{params.file_path}': {err}. Please save file as UTF-8."
                )
            except IOError as err:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"Could not load '{params.file_path}': {err}"
                )
            
            if not commands:
                return BuildingResult(
                    success=False,
                    message="",
                    error=f"File {params.file_path} seems empty of valid commands."
                )
            
            if params.interactive:
                # Interactive mode is not well-suited for MCP as it requires user input
                # Instead, we'll just return the parsed commands for review
                command_list = [f"{i+1:02d}: {cmd}" for i, cmd in enumerate(commands)]
                return BuildingResult(
                    success=True,
                    message=f"Interactive mode not supported via MCP. Found {len(commands)} commands:\n" + 
                           "\n".join(command_list[:10]) + 
                           (f"\n... and {len(commands)-10} more" if len(commands) > 10 else ""),
                    data={"command_count": len(commands), "commands": commands[:10]},
                    error=None
                )
            
            # Execute commands in batch mode
            output_buffer = []
            original_msg = self.character.msg
            
            def capture_msg(*args, **kwargs):
                # Capture output from batch execution
                text = ""
                if args:
                    text = " ".join(str(a) for a in args)
                elif 'text' in kwargs:
                    text_data = kwargs['text']
                    if isinstance(text_data, tuple):
                        text = str(text_data[0])
                    else:
                        text = str(text_data)
                
                if text:
                    output_buffer.append(text)
            
            # Set batch mode flag and capture output
            self.character.msg = capture_msg
            self.character.ndb.batch_batchmode = "batch_commands"
            
            try:
                # Execute each command in sequence using sync_to_async
                executed_count = 0
                for command in commands:
                    try:
                        # Execute the command synchronously within async context
                        await sync_to_async(self.character.execute_cmd)(command)
                        executed_count += 1
                    except Exception as e:
                        output_buffer.append(f"ERROR in command '{command}': {e}")
                        logger.exception("Batch command execution failed")
                        
            finally:
                # Restore original message handler and clean up
                self.character.msg = original_msg
                if hasattr(self.character.ndb, 'batch_batchmode'):
                    del self.character.ndb.batch_batchmode
            
            result_message = "\n".join(output_buffer) if output_buffer else "Batch commands executed successfully"
            
            return BuildingResult(
                success=True,
                message=f"Executed {executed_count}/{len(commands)} commands from {params.file_path}:\n{result_message}",
                data={
                    "executed_count": executed_count,
                    "total_commands": len(commands),
                    "file_path": params.file_path
                },
                error=None
            )
            
        except Exception as e:
            logger.exception("Batch command execution failed")
            return BuildingResult(
                success=False,
                message="",
                error=f"Batch command execution error: {str(e)}"
            )



# FastMCP Server Implementation
class EvenniaBuilderServer:
    """FastMCP server for Evennia building operations"""

    def __init__(self, name: str = "evennia-builder"):
        self.app = FastMCP(name)
        
        # Set up JWT authentication - require explicit secret key
        secret_key = getattr(settings, 'MCP_JWT_SECRET_KEY', None)
        if not secret_key:
            raise RuntimeError("MCP_JWT_SECRET_KEY must be set in settings")
            
        # For HMAC algorithms like HS256, the secret key is passed as 'public_key'
        self.jwt_verifier = JWTVerifier(public_key=secret_key, algorithm='HS256')
        self.app.auth = self.jwt_verifier
        
        # We'll create the executor per-request now, not globally
        self.executor = None
        self._setup_tools()
    
    def _get_character_id_from_jwt(self, ctx: Context = None):
        """Extract character_id from JWT token in the FastMCP context"""
        # If FastMCP exposes claims directly, prefer that
        claims = getattr(ctx, "auth_claims", None) or {}
        if claims:
            return claims.get("character_id")
            
        # Fallback to manual decode if needed
        if not (ctx and ctx.request_context and ctx.request_context.request):
            return None
            
        auth_header = ctx.request_context.request.headers.get('authorization')
        if not (auth_header and auth_header.startswith('Bearer ')):
            return None
            
        jwt_token = auth_header[7:]  # Remove 'Bearer ' prefix
        try:
            secret_key = getattr(settings, 'MCP_JWT_SECRET_KEY')
            claims = jwt_lib.decode(jwt_token, secret_key, algorithms=['HS256'])
            return claims.get('character_id')
        except Exception as e:
            logger.warning(f"JWT decode failed: {e}")
            return None
    
    @sync_to_async
    def _get_character_by_id(self, character_id):
        """Look up character by ID (async wrapper)"""
        try:
            return ObjectDB.objects.get(id=character_id)
        except ObjectDB.DoesNotExist:
            logger.warning(f"Character {character_id} not found")
            return None
            
    async def _executor_from_ctx(self, ctx: Context) -> EvenniaCommandExecutor:
        """Create command executor from context, with superuser fallback"""
        char_id = self._get_character_id_from_jwt(ctx)
        if char_id:
            character = await self._get_character_by_id(char_id)
            if character and getattr(character, "account", None):
                return EvenniaCommandExecutor(character=character, account=character.account)
        return await EvenniaCommandExecutor.create_with_superuser()

    def _setup_tools(self):
        """Set up MCP tools for building operations"""

        @self.app.tool()
        async def dig_room(
            room_name: str,
            room_desc: str = "",
            exit_to_there: str = "",
            exit_to_here: str = "",
            teleport: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Create a new room using Evennia's @dig command.

            This tool creates a new room and optionally connects it to the current
            location with exits. Perfect for building MUD areas like villages.
            """
            executor = await self._executor_from_ctx(ctx)
            params = RoomCreationInput(
                room_name=room_name,
                room_desc=room_desc,
                exit_to_there=exit_to_there,
                exit_to_here=exit_to_here,
                teleport=teleport,
            )
            return await executor.dig_room_async(params)

        @self.app.tool()
        async def create_exit(
            exit_name: str, 
            destination: str, 
            return_exit: str = "",
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Create an exit between rooms using Evennia's @open command.

            This tool creates directional exits between existing rooms,
            optionally creating bidirectional connections.
            """
            executor = await self._executor_from_ctx(ctx)
            params = ExitCreationInput(
                exit_name=exit_name, destination=destination, return_exit=return_exit
            )
            return await executor.create_exit_async(params)

        @self.app.tool()
        async def set_description(
            obj_id: int, 
            description: str,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Set the description of a room or object using Evennia's @desc command.

            This tool updates the descriptive text that players see when looking
            at rooms or objects.
            """
            executor = await self._executor_from_ctx(ctx)
            params = DescriptionInput(obj_id=obj_id, description=description)
            return await executor.set_description_async(params)

        @self.app.tool()
        async def examine_object(
            obj_id: int,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Examine a room or object in detail using Evennia's @examine command.

            This tool provides detailed technical information about objects,
            including their properties, exits, and configuration.
            """
            executor = await self._executor_from_ctx(ctx)
            params = ExamineInput(obj_id=obj_id)
            return await executor.examine_object_async(params)

        @self.app.tool()
        async def find_objects(
            search_term: str, 
            obj_type: str = "room",
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Find objects by name using Evennia's @find command.

            This tool searches for rooms, exits, or other objects by name,
            useful for navigating and managing large MUD areas.
            """
            executor = await self._executor_from_ctx(ctx)
            params = FindInput(search_term=search_term, obj_type=obj_type)
            return await executor.find_objects_async(params)

        @self.app.tool()
        async def create_object(
            obj_name: str,
            description: str = "",
            aliases: List[str] = None,
            typeclass: str = "",
            location: str = "",
            drop: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Create a new object using Evennia's @create command.

            This tool creates objects with optional descriptions, aliases, and
            typeclasses. Objects can be placed in inventory or dropped in the
            current location.
            """
            executor = await self._executor_from_ctx(ctx)
            params = ObjectCreationInput(
                obj_name=obj_name,
                description=description,
                aliases=aliases or [],
                typeclass=typeclass,
                location=location,
                drop=drop,
            )
            return await executor.create_object_async(params)

        @self.app.tool()
        async def execute_command(
            command: str,
            raw: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Execute arbitrary Evennia commands with the authenticated character.

            This tool allows execution of any Evennia command that the character
            has permissions for. Useful for commands not covered by specific tools.
            Dangerous commands like @shutdown, @reload are blocked for security.
            """
            executor = await self._executor_from_ctx(ctx)
            params = CommandExecutionInput(command=command, raw=raw)
            return await executor.execute_command_async(params)

        @self.app.tool()
        async def teleport(
            destination: str,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Teleport to a destination using Evennia's @tel command.

            This tool moves the character to the specified destination. Useful for
            quickly moving around to inspect building work or navigate large areas.
            """
            executor = await self._executor_from_ctx(ctx)
            params = TeleportInput(destination=destination)
            return await executor.teleport_async(params)

        @self.app.tool()
        async def destroy_object(
            obj_id: int,
            confirm: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Destroy an object using Evennia's @destroy command.

            This tool permanently removes objects from the game world. Use with caution!
            Requires explicit confirmation (confirm=True) to prevent accidental deletion.
            Useful for cleaning up mistakes or removing unwanted objects during building.
            """
            executor = await self._executor_from_ctx(ctx)
            params = DestroyObjectInput(obj_id=obj_id, confirm=confirm)
            return await executor.destroy_object_async(params)

        @self.app.tool()
        async def python_exec(
            code: str,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Execute multi-line Python code using Evennia's interactive Python console.

            This tool allows execution of complex Python code blocks with persistent 
            state between lines. Perfect for multi-line functions, classes, loops, 
            and complex debugging scenarios. Has access to 'self', 'me', 'here', 
            and the full Evennia API.
            """
            executor = await self._executor_from_ctx(ctx)
            params = PythonExecInput(code=code)
            return await executor.python_exec_async(params)

        @self.app.tool()
        async def help(
            topic: str = "",
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Get help information for commands and topics.

            This tool provides access to Evennia's command system, showing available
            commands organized by category. Use without parameters to list all commands,
            or with a topic to get basic info about a specific command.
            """
            executor = await self._executor_from_ctx(ctx)
            params = HelpInput(topic=topic)
            return await executor.get_help_async(params)

        @self.app.tool()
        async def create_character(
            char_name: str,
            description: str = "This is a character.",
            typeclass: str = "",
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Create a new character using Evennia's account.create_character method.

            This tool creates a new character linked to the authenticated account.
            Returns the character_id (dbref) which can be used for agent authentication.
            Supports custom typeclass specification for creating specialized characters like AgentNPCs.
            """
            executor = await self._executor_from_ctx(ctx)
            params = CharacterCreationInput(
                char_name=char_name,
                description=description,
                typeclass=typeclass
            )
            return await executor.create_character_async(params)

        @self.app.tool()
        async def delete_character(
            char_name: str,
            confirm: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Delete a character permanently - this cannot be undone!

            This tool permanently deletes one of your characters. Requires explicit 
            confirmation (confirm=True) to prevent accidental deletion. Validates 
            character ownership before deletion and includes security logging.
            """
            executor = await self._executor_from_ctx(ctx)
            params = CharacterDeletionInput(char_name=char_name, confirm=confirm)
            return await executor.delete_character_async(params)

        @self.app.tool()
        async def batchcommand(
            file_path: str,
            interactive: bool = False,
            ctx: Context = None,
        ) -> BuildingResult:
            """
            Execute a batch command file using Evennia's batch processor.

            This tool runs a sequence of Evennia commands from a .ev batch file,
            allowing for automated world building and complex area creation.
            Interactive mode shows commands without executing (MCP doesn't support
            full interactive mode).
            """
            executor = await self._executor_from_ctx(ctx)
            params = BatchCommandInput(file_path=file_path, interactive=interactive)
            return await executor.batchcommand_async(params)

    def run(self, **kwargs):
        """Run the MCP server"""
        self.app.run(**kwargs)

if __name__ == "__main__":
    # Start the MCP server
    server = EvenniaBuilderServer()
    print("Starting Evennia Builder MCP Server...")
    print("Available tools: dig_room, create_exit, create_object, set_description, examine_object, find_objects, help, execute_command")
    server.run()
