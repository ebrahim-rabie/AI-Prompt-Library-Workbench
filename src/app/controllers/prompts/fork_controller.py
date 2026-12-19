"""ForkController - fork another user's published prompt (FR-14, UC-13)."""

from flask import Blueprint, abort, flash, g, redirect, render_template, url_for

from ...middleware.auth import AuthMiddleware
from ...services.errors import PromptNotAvailable
from ...services.fork_service import ForkNotAllowed, ForkService
from .. import PROMPT_URL

fork_bp = Blueprint("forks", __name__)


@fork_bp.post(f"{PROMPT_URL}/fork")
@AuthMiddleware.require_login
def fork_prompt(prompt_id):
    """Create a Draft fork owned by the signed-in user and open the draft editor."""
    source = ForkService.get_source_prompt(prompt_id)
    if source is None:
        return render_template("discovery/prompt_detail.html", unavailable=True), 404
    if not AuthMiddleware.not_owner(source.owner_id):
        abort(403)

    try:
        forked = ForkService.fork_prompt(prompt_id, g.user)
    except ForkNotAllowed:
        abort(403)
    except PromptNotAvailable:
        flash("This prompt is no longer available to fork.", "error")
        return render_template("discovery/prompt_detail.html", unavailable=True), 404

    flash("Prompt forked to your drafts.", "success")
    return redirect(url_for("prompts.save_draft", prompt_id=forked.id))
