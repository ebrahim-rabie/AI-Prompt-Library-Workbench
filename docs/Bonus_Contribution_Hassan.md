# FR-21 Compare Prompt Versions

## SRS v2 requirement

The system shall allow the signed-in owner of a published prompt to select two
distinct saved versions and compare their templates and variable settings.
The comparison shall show removed and added text, identify added or removed
variables, and highlight changes to labels, types, defaults and required flags.
Comparing versions shall leave the prompt and its history unchanged.

For example, an author can compare versions 1 and 3 to check whether a new
`{{audience}}` placeholder was added and whether `{{topic}}` became required
before deciding to roll back.

## UC-21 Compare Prompt Versions

| Field | Description |
| --- | --- |
| Primary actor | Registered user who owns the prompt |
| Requirement | FR-21 |
| Related use case | Extends UC-10 in the Authoring & Workbench diagram |
| Preconditions | The owner is signed in. The published prompt has at least two saved versions. |
| Trigger | The owner opens Version History and chooses to compare versions. |
| Postconditions | Both snapshots remain unchanged. No version is created or restored. |

### Main flow

1. The owner opens **Version History**. The previous and latest versions are selected by default.
2. The owner selects a **From** version and a **To** version, then selects **Compare versions**.
3. The system displays both templates side by side, or stacked on narrow screens. It marks text removed from the first version and text added in the second.
4. The system lists variable changes by name and highlights the settings that differ.
5. The owner can choose another pair or follow either version link back to its history entry.

### Alternatives

- With only one saved version, history explains when comparison will be available.
- Missing, invalid or repeated selections prompt the owner to choose two different versions (HTTP 400).
- If both snapshots contain the same template and settings, the page reports that they are identical.
- Guests receive HTTP 401. Other users receive HTTP 403. An unavailable prompt or unknown version returns HTTP 404.

## Implementation and verification

`GET /prompts/<prompt_id>/versions/compare?from=1&to=3` checks ownership and
publication status. `VersionService.compare_versions` retrieves both snapshots
through `PromptVersionRepository`. The comparison adapter converts Python's
`difflib` output into text spans that Jinja escapes before rendering.
Title, description, model and tags belong to the prompt itself and have no
historical values to compare.

Automated checks cover text and variable changes, reversed selections, identical
snapshots after rollback, invalid selections, access control, escaping and
preservation of saved versions.
