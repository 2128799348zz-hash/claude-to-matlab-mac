#!/usr/bin/env python3
"""
Claude-MATLAB MCP Server
========================
Bridges Claude Code with MATLAB via the MATLAB Engine API for Python.

Provides tools for:
- Executing MATLAB code and returning output
- Running .m script files
- Reading/writing MATLAB workspace variables
- Listing workspace variables
"""

import sys
import os
import io
import logging
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP, Context

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    stream=sys.stderr,  # stderr so stdout stays clean for MCP transport
)
log = logging.getLogger("matlab-mcp")

# ---------------------------------------------------------------------------
# Project paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = os.environ.get(
    "MATLAB_MCP_PROJECT_ROOT",
    os.path.dirname(os.path.abspath(__file__)),
)
SCRIPTS_DIR = os.path.join(PROJECT_ROOT, "scripts")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "output")
os.makedirs(SCRIPTS_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# MATLAB engine (module-level singleton, initialized in lifespan)
# ---------------------------------------------------------------------------
_engine = None


def get_engine():
    """Return the shared MATLAB engine instance."""
    if _engine is None:
        raise RuntimeError("MATLAB engine not started. Server must be initialised first.")
    return _engine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MAX_OUTPUT_CHARS = 50_000  # ~15k tokens, safe for Claude


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return (
        text[:half]
        + f"\n\n... [truncated: {len(text) - limit} chars omitted] ...\n\n"
        + text[-half:]
    )


def _make_matlab_matrix_str(eng, varname: str) -> str:
    """Build a compact string representation of a MATLAB matrix."""
    try:
        # Use size(varname, dim) to get individual dimensions reliably
        rows = int(eng.eval(f"size({varname}, 1)", nargout=1))
        cols = int(eng.eval(f"size({varname}, 2)", nargout=1))
    except Exception:
        return f"{varname}: <unknown size>"

    # For scalars / small matrices, return the actual value
    if rows * cols <= 100:
        try:
            val = eng.eval(f"evalc('disp({varname})')")
            return f"{varname} ({rows}x{cols}):\n{val.rstrip()}"
        except Exception:
            pass

    # For larger matrices, return a summary
    try:
        # Get a few sample elements
        eng.eval(f"_tmp_preview = {varname}(1:min(3,{rows}), 1:min(3,{cols}));")
        preview = eng.eval("evalc('disp(_tmp_preview)')")
        eng.eval("clear _tmp_preview")
        return (
            f"{varname} ({rows}x{cols}) — showing top-left 3×3 corner:\n"
            f"{preview.rstrip()}"
        )
    except Exception:
        return f"{varname} ({rows}x{cols}) — <cannot display>"


# ---------------------------------------------------------------------------
# MCP Server with lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def matlab_lifespan(server: FastMCP):
    """Start MATLAB engine on server boot, shut it down on exit."""
    global _engine
    log.info("Starting MATLAB engine (this may take ~30 seconds)...")
    try:
        import matlab.engine

        _engine = matlab.engine.start_matlab()
        log.info(f"MATLAB engine started: {_engine.eval('version')}")
        # Set the output directory as MATLAB's working directory for plots
        _engine.eval(f"cd('{SCRIPTS_DIR}');")
    except Exception as exc:
        log.error(f"Failed to start MATLAB engine: {exc}")
        raise

    try:
        yield
    finally:
        if _engine is not None:
            log.info("Shutting down MATLAB engine...")
            try:
                _engine.quit()
            except Exception:
                pass
            _engine = None
            log.info("MATLAB engine stopped.")


# Create the MCP server instance
mcp = FastMCP(
    name="MATLAB",
    instructions="MATLAB R2025b engine. Use these tools to execute MATLAB code, "
    "run .m scripts, and inspect workspace variables.",
    lifespan=matlab_lifespan,
)


# ===================================================================
# Tools
# ===================================================================


@mcp.tool()
def matlab_eval(code: str, ctx: Context) -> str:
    """Execute MATLAB code and return the captured output.

    The MATLAB engine keeps state between calls — variables you create
    persist in the workspace until cleared.

    For plots: save the figure inside your code block, e.g.:
       plot(x, y);
       saveas(gcf, 'output/myplot.png');
       disp('Plot saved to output/myplot.png');

    Args:
        code: MATLAB code string to execute. Can be multiple statements
              separated by semicolons or newlines.

    Returns:
        Captured MATLAB console output, or a success message if there is none.
    """
    eng = get_engine()
    ctx.info(f"Evaluating MATLAB code ({len(code)} chars)")

    try:
        # nargout=0 means we treat it as a script (no return value expected)
        # Use evalc to capture any disp/fprintf output
        output = eng.eval(f"evalc('{_escape_matlab_string(code)}')", nargout=1)
        output = str(output).strip()
    except Exception as exc:
        return f"❌ MATLAB Error:\n{str(exc)}"

    if not output:
        return "✓ MATLAB code executed successfully (no output captured)."

    return _truncate(output)


@mcp.tool()
def matlab_run(script_path: str, ctx: Context) -> str:
    """Run a MATLAB .m script file.

    The script path can be:
    - An absolute path
    - A path relative to the project root
    - A filename inside the scripts/ directory

    Args:
        script_path: Path to a .m MATLAB script file.

    Returns:
        Captured output from the script execution.
    """
    eng = get_engine()

    # Resolve the path
    if not os.path.isabs(script_path):
        # Try relative to scripts dir first, then project root
        candidate = os.path.join(SCRIPTS_DIR, script_path)
        if not os.path.exists(candidate):
            candidate = os.path.join(PROJECT_ROOT, script_path)
        script_path = candidate

    if not os.path.exists(script_path):
        return f"❌ Script not found: {script_path}"

    ctx.info(f"Running script: {script_path}")

    # Change to script's directory so relative paths inside work
    script_dir = os.path.dirname(script_path)
    script_name = os.path.basename(script_path)

    try:
        # Switch to script directory, run, capture output
        eng.eval(f"cd('{script_dir}');")
        output = eng.eval(f"evalc('run(''{script_name}'')')", nargout=1)
        output = str(output).strip()
        # Restore original working directory
        eng.eval(f"cd('{SCRIPTS_DIR}');")
    except Exception as exc:
        # Try to restore cwd even on error
        try:
            eng.eval(f"cd('{SCRIPTS_DIR}');")
        except Exception:
            pass
        return f"❌ MATLAB Error running script:\n{str(exc)}"

    if not output:
        return f"✓ Script '{script_name}' completed successfully (no output captured)."

    return _truncate(output)


@mcp.tool()
def matlab_workspace_list(ctx: Context) -> str:
    """List all variables currently in the MATLAB workspace.

    Returns variable names along with their types and sizes.
    """
    eng = get_engine()

    try:
        # Use 'whos' to get structured variable info
        output = eng.eval("evalc('whos')", nargout=1)
        output = str(output).strip()
        if not output:
            return "Workspace is empty."
        return output
    except Exception as exc:
        return f"❌ Error listing workspace: {str(exc)}"


@mcp.tool()
def matlab_workspace_get(varname: str, ctx: Context) -> str:
    """Get the value of a variable from the MATLAB workspace.

    For small matrices (≤100 elements), returns the full value.
    For larger matrices, returns a summary with a preview of the
    top-left corner.

    Args:
        varname: Name of the variable in the MATLAB workspace.

    Returns:
        String representation of the variable's value.
    """
    eng = get_engine()

    try:
        # Check if variable exists
        exists = eng.eval(f"exist('{varname}', 'var')", nargout=1)
        if exists == 0:
            return f"❌ Variable '{varname}' does not exist in workspace."

        return _make_matlab_matrix_str(eng, varname)
    except Exception as exc:
        return f"❌ Error getting variable '{varname}': {str(exc)}"


@mcp.tool()
def matlab_workspace_set(varname: str, value: str, ctx: Context) -> str:
    """Set a variable in the MATLAB workspace.

    The value is evaluated as a MATLAB expression, so you can set
    scalars, vectors, matrices, strings, etc.:

        matlab_workspace_set("x", "[1 2 3; 4 5 6]")
        matlab_workspace_set("name", "'hello'")

    Args:
        varname: Variable name to create/overwrite.
        value: MATLAB expression whose result is assigned to the variable.

    Returns:
        Confirmation message.
    """
    eng = get_engine()

    try:
        # Must use evalc because eng.eval() does not support assignment statements
        eng.eval(f"evalc('{_escape_matlab_string(varname)} = {_escape_matlab_string(value)}')", nargout=1)
        # Get size for confirmation
        rows = int(eng.eval(f"size({varname}, 1)", nargout=1))
        cols = int(eng.eval(f"size({varname}, 2)", nargout=1))
        sz_str = f"{rows} × {cols}"
        cls = eng.eval(f"class({varname})", nargout=1)
        return f"✓ {varname} = {cls} [{sz_str}]"
    except Exception as exc:
        return f"❌ Error setting variable '{varname}': {str(exc)}"


# ---------------------------------------------------------------------------
# Helper: escape MATLAB string for use inside evalc('...')
# ---------------------------------------------------------------------------


def _escape_matlab_string(s: str) -> str:
    """Escape a Python string for safe embedding inside a MATLAB single-quoted string."""
    # Replace ' with '' (MATLAB escape for single quote)
    return s.replace("'", "''")


# ===================================================================
# Entry point
# ===================================================================

if __name__ == "__main__":
    log.info("Starting MATLAB MCP Server...")
    mcp.run(transport="stdio")
