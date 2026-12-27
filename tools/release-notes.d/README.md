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

## Mandatory review

For changes to phone system inputs (including the mobile UI, OTA, build scripts
and supported device list), the PR check requires a newly added, complete
fragment with the same number of bullets in all eight languages. Keep notes
within the change/squash commit; the actual Preview generator rechecks each
first-parent change since the exact preceding published Preview tag. An
unrelated earlier fragment cannot cover a later forgotten change. Do not edit
or remove an earlier fragment.

For genuinely technical-only changes to those paths, add one new JSON file
with exactly `{"technical_only":"Specific reason no user-visible behavior
changes", "paths":["exact/changed/path"]}`. List every affected system path;
this is a review declaration, not an exemption for visible changes. Reviewers
must reject inaccurate classifications. The gate validates the exact path set,
rejects empty/vague classifications and mixed classifications/fragments, and
never prints the technical-only reason as a user-facing feature. The
controlled upstream adoption which changes *only* the 40-hex recipe pin is
recognized as a technical maintenance change.

The dedicated notes workflow exercises the real pinned Installer parser across
all eight languages with both LF and CRLF. Before uploading a release the
publication job also checks the actual generated Markdown through that parser.
A missing translation, missing entry, broken heading or parser mismatch stops
publication; a truly note-less maintenance build has neutral, factual text.

For future Preview releases, Deutsch and English must appear first, followed by
Français, Italiano, Español, Nederlands, Português (Brasil) and 日本語. The
language navigation uses the same order. Installer alpha.25 and later
understand all eight headings; leave the order of older published Preview
notes unchanged to keep the older bilingual parser working.
