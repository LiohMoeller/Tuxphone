const assert = require('node:assert/strict');
const detect = require('./site.js');
const locales = Object.keys(require('./locales.json'));
for (const code of locales) {
  assert.match(code,/^[a-z]{2}$/);
  assert.equal(detect(locales,null,[code]),code);
}
for (const region of ['de-AT','de-CH','de-DE','en-US','en-GB','fr-FR','fr-CH','it-IT','it-CH','es-ES','nl-NL','pt-BR','ja-JP']) {
  assert.equal(detect(locales,null,[region]),region.slice(0,2));
  assert.equal(detect(locales,region,['es']),region.slice(0,2));
}
assert.equal(detect(locales,'bad',['zh','it_CH']),'it');
assert.equal(detect(locales,null,['zh']),'en');
assert.equal(detect(locales,null,['fr-CA']),'fr');
