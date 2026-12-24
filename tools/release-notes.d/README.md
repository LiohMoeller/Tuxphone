# Public release notes

For a user-visible change, add a new uniquely named JSON file in this directory.
Use keys `de`, `en`, `fr`, `it`, `es`, `nl`, `pt` (Brazilian Portuguese)
and `ja`; each value is a list of plain-language paragraphs. Explain what the
change means to someone using the phone. Avoid technical commit summaries,
unsupported device claims and promises of release availability. Put shared
upgrade and flashing information in `tools/release-notes-text.json`.

Only files newly added since the preceding published Preview are included.
Do not update a previously released entry to describe new work. For builds
without new user-facing entries, the generator provides a short neutral
summary and links to the full technical history. All old release descriptions
and the older installer's German/English section format remain intact.

Run `python3 tools/test-release-notes.py` before publishing.
