"""
QuickScale Generator Package

Template-based Django project generator for QuickScale.
MVP: Simple Jinja2 template rendering for production-ready Django starters.
"""

from quickscale_core.generator.emission_mapping import get_generator_emission_mapping
from quickscale_core.generator.generator import ProjectGenerator

__all__ = [
    "ProjectGenerator",
    "get_generator_emission_mapping",
]
