"""Frozen prompts package."""

from .registry import FROZEN_PROMPTS, FrozenPromptSpec, get_frozen_prompt, render_prompt_payload

__all__ = ["FROZEN_PROMPTS", "FrozenPromptSpec", "get_frozen_prompt", "render_prompt_payload"]
