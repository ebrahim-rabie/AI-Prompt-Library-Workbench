"""Prompts domain: authoring, versions, forks and the Workbench (FR-04 to FR-08, FR-12 to FR-14, FR-22).

Views: templates/prompts/.
"""
from .fork_controller import fork_bp
from .prompt_controller import prompt_bp
from .version_controller import version_bp
from .workbench_controller import workbench_bp
from .workbench_preset_controller import workbench_preset_bp

BLUEPRINTS = (workbench_bp, workbench_preset_bp, prompt_bp, version_bp, fork_bp)
