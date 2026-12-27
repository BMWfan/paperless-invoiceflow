import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadScript } from './helpers/load-script.mjs';

for (const zone of ['Europe/Berlin', 'America/Los_Angeles']) {
  test('Amazon includes both local date boundaries in ' + zone, async () => {
    const prior = process.env.TZ;
    try {
      process.env.TZ = zone;
      const cards = ['28. Februar', '1. März', '31. März', '1. April'].map(day => ({
        getAttribute: () => day,
        querySelector(selector) {
          if (selector.includes('first-child')) return { textContent: day + ' 2025' };
          if (selector.includes('invoice/getinvoice')) return { getAttribute: () => '/invoice/getinvoice' };
          return null;
        },
      }));
      const { window } = loadScript('src/plugins/amazon.js', {
        location: { hostname: 'fixture.de.invalid' },
        document: { querySelectorAll: () => cards, querySelector: () => null },
        globals: { setTimeout: fn => fn() },
      });
      const { documents } = await window.DocFlowPlugin.getDocumentsFromCurrentPage('2025-03-01', '2025-03-31');
      assert.deepEqual(Array.from(documents, doc => doc.orderId), ['1. März', '31. März']);
    } finally {
      if (prior === undefined) delete process.env.TZ;
      else process.env.TZ = prior;
    }
  });
}
