// Test the actual Installer renderer, not a second implementation as the system under test.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { releaseNotes } = require(path.resolve(process.argv[2]));
const templates = require("./release-notes-text.json");
const body = fs.readFileSync(process.argv[3] || 0, "utf8").replace(/\r\n/g, "\n");
// A qualified public Preview must start with its translated navigation, not
// an unrelated warning prefixed by a workflow toggle. Localized flash/Preview
// cautions remain in every language section below.
const expectedNavigation = Object.values(templates).map(([title]) =>
  `[${title}](#${title.toLowerCase().replaceAll(" ", "-").replaceAll("(", "").replaceAll(")", "")})`
).join(" · ");
assert.equal(body.split("\n")[0], expectedNavigation, "release notes must start with localized navigation");
const entries = body.split(/^## ([^\n]+)$/m);
const actual = Object.fromEntries(entries.slice(1).reduce((pairs, item, i, list) => {
  if (i % 2 === 0) pairs.push([item.trim(), list[i+1]]);
  return pairs;
}, []));
const locales = {fr:"fr-FR",it:"it-IT",es:"es-ES",nl:"nl-NL",pt:"pt-BR",ja:"ja-JP",de:"de-CH",en:"en-US"};
assert.deepEqual(Object.keys(actual), Object.values(templates).map(row => row[0]));
for (const [lang, [title, heading, update]] of Object.entries(templates)) {
  const section = actual[title];
  const begin = "\n### " + heading + "\n\n";
  const next = "\n\n### " + update + "\n\n";
  assert.ok(section.includes(begin) && section.includes(next), title);
  const after = section.substring(section.indexOf(begin) + begin.length).trim();
  const expected = after.replace(/^#{1,6} /gm, "").replace(/^- /gm, "• ");
  assert.ok(expected.length > 20 && expected.includes(update), title);
  for (const notes of [body, body.replaceAll("\n", "\r\n")]) {
    const rendered = releaseNotes(locales[lang], notes);
    assert.equal(rendered, expected, title + " actual Installer parser");
    assert.ok(!rendered.includes("Technical changes · Git history"), title);
  }
}
console.log("Actual Installer release notes parser passed all eight languages");
