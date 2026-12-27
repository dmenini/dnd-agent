"""Run the game server: `uv run python -m dnd.server.serve --npc basic`."""

import argparse
from pathlib import Path

import uvicorn

from dnd.agents.llm import NpcLlmSettings, StrandsPlanner
from dnd.content import default_content
from dnd.server.app import create_app
from dnd.server.games import GameRegistry, NpcFactory, basic_npcs, llm_npcs

STATIC_DIR = Path("web/dist")


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve D&D games over a WebSocket.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--npc", choices=["llm", "basic"], default="llm")
    parser.add_argument(
        "--debug-view", action="store_true", help="start games in the DM view (a client can switch with set_view)"
    )
    parser.add_argument(
        "--allow-dm-view", action="store_true", help="let clients switch to the DM view with set_view (for development)"
    )
    args = parser.parse_args()
    npcs: NpcFactory = basic_npcs if args.npc == "basic" else llm_npcs(StrandsPlanner(NpcLlmSettings()))
    allow_dm_view = args.allow_dm_view or args.debug_view  # a game that starts in the DM view may return to it
    registry = GameRegistry(default_content(), npcs, debug_view=args.debug_view, allow_dm_view=allow_dm_view)
    allowed_origins = {f"http://127.0.0.1:{args.port}", f"http://localhost:{args.port}"}
    uvicorn.run(create_app(registry, STATIC_DIR, allowed_origins), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
