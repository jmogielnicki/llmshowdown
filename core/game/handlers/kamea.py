"""Kamea phases for a two-seat, alternating benchmark."""

import re
from dataclasses import asdict

from core.game.handlers.base import PhaseHandler
from core.game.handlers.kamea_rules import RULES, KameaState, _render, legal_moves, play
from core.game.handlers.registry import HandlerRegistry
from core.llm.parser import ResponseParserRegistry
from core.llm.production_llm_client import ProductionLLMClient


@ResponseParserRegistry.register("kamea_move")
class KameaParser:
    def parse(self, response, phase_config):
        # Only the final submission counts, even if earlier text contains a legal move.
        match = re.search(r"\[\[([a-g][1-7]-[a-g][1-7])\]\]\s*$", response, re.I)
        return match.group(1).lower() if match else None


@HandlerRegistry.register("kamea_move")
class KameaMove(PhaseHandler):
    def process_player(self, game_state, player):
        shared = game_state.shared_state
        position = KameaState(**shared.get("position", {}))
        seat = position.current_player
        if player["id"] != game_state.players[seat]["id"]:
            raise ValueError("Kamea phase does not match the side to move")

        options = legal_moves(position)
        moves = shared.get("moves", [])
        client = ProductionLLMClient(chat_logger=game_state.chat_logger)
        # Provider exceptions must propagate. Only an actual response can forfeit.
        move = client.get_action(
            game_state,
            player,
            phase_id=game_state.current_phase,
            extra_context={
                "rules": RULES,
                "board": _render(position.board),
                "side": ("White (W)", "Black (B)")[seat],
                "target": (7, 1)[seat],
                "moves": " ".join(moves) or "none",
                "options": " ".join(options),
            },
        )

        if move in options:
            position = play(position, move)
            shared["moves"] = moves + [move]
            winner, reason = position.winner, position.reason
        else:
            winner, reason = 1 - seat, "illegal move"
        shared["position"] = asdict(position)
        shared["reason"] = reason
        if winner is not None:
            game_state.players[winner]["state"]["score"] = 1
        return move


@HandlerRegistry.register("kamea_continue")
class KameaContinue(PhaseHandler):
    def process(self, game_state):
        shared = game_state.shared_state
        if shared["reason"] is not None:
            return False
        shared["current_round"] += 1
        return True
