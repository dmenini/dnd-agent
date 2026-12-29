"""Run the game server: `uv run python -m dnd.server.serve --npc basic`."""

import argparse
from pathlib import Path

import uvicorn

from dnd.agents.dm.agent import DmSettings, StrandsDm
from dnd.agents.dm.brain import DmBrain
from dnd.agents.llm import NpcLlmSettings, StrandsPlanner, StrandsTextResolver, TextResolverSettings
from dnd.agents.resolver import FallbackResolver, KeywordTextResolver, TextResolver
from dnd.content import default_content
from dnd.server.app import create_app
from dnd.server.campaigns import CampaignRegistry
from dnd.server.games import GameRegistry, NpcFactory, basic_npcs, llm_npcs

STATIC_DIR = Path("web/dist")


def build_allowed_origins(port: int, extra_origins: list[str]) -> set[str]:
    return {f"http://127.0.0.1:{port}", f"http://localhost:{port}", *extra_origins}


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
    parser.add_argument(
        "--allow-origin", action="append", default=[], help="extra browser origin allowed to open /ws (repeatable)"
    )
    args = parser.parse_args()
    npcs: NpcFactory = basic_npcs if args.npc == "basic" else llm_npcs(StrandsPlanner(NpcLlmSettings()))
    resolver: TextResolver = KeywordTextResolver()
    if args.npc == "llm":
        resolver = FallbackResolver(StrandsTextResolver(TextResolverSettings()), resolver)
    allow_dm_view = args.allow_dm_view or args.debug_view  # a game that starts in the DM view may return to it
    content = default_content()
    registry = GameRegistry(content, npcs, resolver=resolver, debug_view=args.debug_view, allow_dm_view=allow_dm_view)
    brain: DmBrain | None = StrandsDm(DmSettings()) if args.npc == "llm" else None
    allowed_origins = build_allowed_origins(args.port, args.allow_origin)
    app = create_app(registry, STATIC_DIR, allowed_origins, campaigns=CampaignRegistry(content), brain=brain)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
