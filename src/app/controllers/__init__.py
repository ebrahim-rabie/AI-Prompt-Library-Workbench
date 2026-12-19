"""Controller layer: Flask Blueprints grouped into domain sub-packages.

    auth/       AuthController, ProfileController
    prompts/    PromptController, VersionController, ForkController,
                WorkbenchController, WorkbenchPresetController
    discovery/  SearchController, DiscoveryController, PageController (FAQ)
    community/  CollectionController, FeedbackController, ReportController, FollowController
    admin/      TagController, ModerationController
    errors.py   error pages for the whole application

Each domain package lists its Blueprints in BLUEPRINTS, and its views live in the
matching folder under templates/. create_app() calls register_blueprints() once.
"""
from importlib import import_module

MAX_PROMPT_ID = 2_147_483_647  # PostgreSQL INTEGER maximum; used for every id in a URL
# Every route with a prompt or review ID uses these rules, so a huge ID is a 404 and never a DB error.
PROMPT_URL = f"/prompts/<int(min=1, max={MAX_PROMPT_ID}):prompt_id>"
REVIEW_URL = f"/reviews/<int(min=1, max={MAX_PROMPT_ID}):review_id>"
AUTHOR_URL = f"/authors/<int(min=1, max={MAX_PROMPT_ID}):author_id>"

DOMAIN_PACKAGES = ("discovery", "auth", "prompts", "community", "admin")


def register_blueprints(app):
    """Register every domain's Blueprints on the app.

    The packages are imported here, not at module level, because their controllers
    import PROMPT_URL and REVIEW_URL from this module.
    """
    for name in DOMAIN_PACKAGES:
        package = import_module(f"{__name__}.{name}")
        for blueprint in package.BLUEPRINTS:
            app.register_blueprint(blueprint)
