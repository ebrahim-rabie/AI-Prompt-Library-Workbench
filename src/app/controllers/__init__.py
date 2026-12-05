"""Controller layer: Flask Blueprints, one module per controller of Design Figure 3.

Implemented: AuthController (auth_controller), ProfileController (profile_controller),
PromptController (prompt_controller), SearchController (search_controller),
WorkbenchController (workbench_controller), PageController (page_controller, FAQ)
and the error pages (errors).
"""

MAX_PROMPT_ID = 2_147_483_647  # PostgreSQL INTEGER maximum
# Every route with a prompt ID uses this rule, so a huge ID is a 404 and never a database error.
PROMPT_URL = f"/prompts/<int(min=1, max={MAX_PROMPT_ID}):prompt_id>"
