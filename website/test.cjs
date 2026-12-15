const assert = require('node:assert/strict');
const detect = require('./site.js');
const locales = Object.keys(require('./locales.json'));
for (const code of locales) assert.equal(detect(locales,null,[code]),code);
assert.equal(detect(locales,'fr-CH',['de-CH']),'fr-CH');
assert.equal(detect(locales,'bad',['zh','it_CH']),'it-CH');
assert.equal(detect(locales,null,['en-AU']),'en-US');
assert.equal(detect(locales,null,['zh']),'en-US');
assert.equal(detect(locales,null,['fr-CA']),'fr-FR');
