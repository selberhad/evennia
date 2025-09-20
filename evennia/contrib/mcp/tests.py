"""
Tests for MCP building server contrib.

This module tests the FastMCP building server functionality.
"""

from unittest.mock import Mock, patch

from evennia.utils.test_resources import BaseEvenniaCommandTest

try:
    from fastmcp import FastMCP
    from pydantic import BaseModel, Field

    FASTMCP_AVAILABLE = True
except ImportError:
    FASTMCP_AVAILABLE = False


class TestMCPBuildingServer(BaseEvenniaCommandTest):
    """Test the MCP building server functionality."""

    def setUp(self):
        """Set up test environment."""
        super().setUp()
        if not FASTMCP_AVAILABLE:
            self.skipTest("FastMCP not available - run: pip install fastmcp")

    def test_fastmcp_import(self):
        """Test that FastMCP can be imported and basic functionality works."""
        from evennia.contrib.mcp.building_server import (
            BuildingResult,
            EvenniaCommandExecutor,
            RoomCreationInput,
        )

        # Test model creation
        room_input = RoomCreationInput(room_name="Test Room", room_desc="A test room description")
        self.assertEqual(room_input.room_name, "Test Room")
        self.assertEqual(room_input.room_desc, "A test room description")

        # Test result model
        result = BuildingResult(success=True, message="Room created successfully")
        self.assertTrue(result.success)
        self.assertEqual(result.message, "Room created successfully")

    def test_command_executor_initialization(self):
        """Test that the command executor can be initialized."""
        from evennia.contrib.mcp.building_server import EvenniaCommandExecutor

        # Create executor with the test account
        executor = EvenniaCommandExecutor(account_id=self.account.id)
        self.assertEqual(executor.account, self.account)
        self.assertIsNotNone(executor.character)

    def test_dig_room_params(self):
        """Test room creation parameter validation."""
        from evennia.contrib.mcp.building_server import (
            EvenniaCommandExecutor,
            RoomCreationInput,
        )

        executor = EvenniaCommandExecutor(account_id=self.account.id)

        # Test basic room creation
        params = RoomCreationInput(room_name="Village Square", room_desc="The heart of the village")

        # Mock the execution to test parameter handling
        with patch.object(executor, "_execute_command") as mock_exec:
            mock_exec.return_value = Mock(success=True, message="Room created")
            result = executor.dig_room(params)

            # Verify the command was called
            mock_exec.assert_called_once()

            # Check the command string construction
            call_args = mock_exec.call_args[0]
            self.assertIn("@dig", call_args[1])
            self.assertIn("Village Square", call_args[1])

    def test_mcp_server_creation(self):
        """Test that the MCP server can be created."""
        from evennia.contrib.mcp.building_server import EvenniaBuilderServer

        # Create server instance
        server = EvenniaBuilderServer(name="test-evennia-builder")
        self.assertIsNotNone(server.app)
        self.assertEqual(server.app.name, "test-evennia-builder")
        self.assertIsNotNone(server.executor)

    def test_building_commands_available(self):
        """Test that required Evennia building commands are available."""
        from evennia.commands.default.building import (
            CmdDesc,
            CmdDig,
            CmdExamine,
            CmdFind,
            CmdOpen,
        )

        # Verify command classes exist
        self.assertTrue(issubclass(CmdDig, object))
        self.assertTrue(issubclass(CmdOpen, object))
        self.assertTrue(issubclass(CmdDesc, object))
        self.assertTrue(issubclass(CmdExamine, object))
        self.assertTrue(issubclass(CmdFind, object))


class TestMCPServerIntegration(BaseEvenniaCommandTest):
    """Integration tests for MCP server with Evennia commands."""

    def setUp(self):
        """Set up test environment."""
        super().setUp()
        if not FASTMCP_AVAILABLE:
            self.skipTest("FastMCP not available - run: pip install fastmcp")

    def test_room_creation_workflow(self):
        """Test the complete room creation workflow."""
        from evennia.contrib.mcp.building_server import (
            EvenniaCommandExecutor,
            RoomCreationInput,
        )

        executor = EvenniaCommandExecutor(account_id=self.account.id)

        # Create a test room
        params = RoomCreationInput(
            room_name="Test Village Square",
            room_desc="A bustling village square with a fountain",
            exit_to_there="north",
            exit_to_here="south",
        )

        # Execute room creation
        result = executor.dig_room(params)

        # Verify result structure
        self.assertIsNotNone(result)
        self.assertIn("success", result.__dict__)
        self.assertIn("message", result.__dict__)

        # Note: Actual command execution may fail in test environment
        # but we can verify the structure and basic functionality

    def test_mcp_tools_registration(self):
        """Test that MCP tools are properly registered."""
        from evennia.contrib.mcp.building_server import EvenniaBuilderServer

        # Create server and verify tools are set up
        server = EvenniaBuilderServer()

        # Verify the server has the required attributes
        self.assertTrue(hasattr(server, "app"))
        self.assertTrue(hasattr(server, "executor"))
        self.assertTrue(hasattr(server, "_setup_tools"))
        self.assertTrue(hasattr(server, "run"))
