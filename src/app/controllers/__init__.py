"""Controller layer: Flask Blueprints, one module per controller of Design Figure 3.

Implemented: AuthController (auth_controller), ProfileController (profile_controller),
PromptController (prompt_controller), SearchController (search_controller),
WorkbenchController (workbench_controller), PageController (page_controller, FAQ)
and the error pages (errors).
"""

MAX_PROMPT_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
# Every route with a prompt or review ID uses these rules, so a huge ID is a 404 and never a DB error.
PROMPT_URL = f"/prompts/<int(min=1, max={MAX_PROMPT_ID}):prompt_id>"
REVIEW_URL = f"/reviews/<int(min=1, max={MAX_PROMPT_ID}):review_id>"
