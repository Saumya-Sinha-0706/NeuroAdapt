import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../../private/browser/package.json', import.meta.url));
const { chromium } = require('playwright-core');
const links = JSON.parse(await readFile(new URL('../../private/step8-browser-links.json', import.meta.url), 'utf8'));
const origin = new URL(process.argv[2] ?? 'http://127.0.0.1:18776');
assert.equal(origin.hostname, '127.0.0.1');
const browser = await chromium.launch({ executablePath: process.env.STEP8_CHROME || undefined });

try {
  for (const [subject, fixture] of Object.entries(links)) {
    const context = await browser.newContext({ viewport: { width: 375, height: 800 } });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(new URL(fixture.path, origin).href);
    const guide = page.locator('#study-content');
    const practice = page.getByRole('region', { name: 'Practice', exact: true });
    await guide.getByRole('heading', { name: 'Big idea', exact: true }).first().waitFor();
    assert.ok(await guide.evaluate(element =>
      Boolean(element.compareDocumentPosition(document.querySelector('.practice')) & Node.DOCUMENT_POSITION_FOLLOWING)
    ));

    await page.locator('.settings summary').click();
    await page.getByLabel('Text size').selectOption('large');
    await page.getByLabel('Amount of text').selectOption('section');
    await page.reload();
    await page.locator('.reader[data-size="large"]').waitFor();
    assert.equal(await guide.locator('.study-section').count(), 1);

    const jump = page.getByRole('link', { name: 'Practice and chapter test' });
    await jump.focus();
    await jump.press('Enter');
    assert.equal(await page.evaluate(() => document.activeElement.id), 'practice-heading');
    await practice.getByRole('button', { name: 'Start chapter test' }).click();
    const test = page.getByRole('region', { name: 'Chapter test' });
    await test.getByRole('radio').first().check();
    await test.getByRole('button', { name: 'Check answer' }).click();
    const source = test.getByRole('link', { name: /Open source passage/ });
    const [popup] = await Promise.all([page.waitForEvent('popup'), source.click()]);
    await popup.locator('img').waitFor();
    await popup.close();
    await test.getByRole('button', { name: 'Next question' }).click();
    await test.getByLabel('Your response').fill('Synthetic resume check');
    await page.reload();
    assert.equal(await test.getByLabel('Your response').inputValue(), 'Synthetic resume check');

    for (const [index] of fixture.question_ids.entries()) {
      if (index === 0) continue;
      const options = test.getByRole('radio');
      if (await options.count()) {
        await options.first().check();
        await test.getByRole('button', { name: 'Check answer' }).click();
      } else {
        await test.getByLabel('Your response').fill('Synthetic test response');
        await test.getByRole('button', { name: 'Compare with model answer' }).click();
      }
      await test.getByRole('button', { name: index === fixture.question_ids.length - 1 ? 'Finish' : 'Next question' }).click();
    }
    await test.getByText('Chapter test complete.').waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 375);
    assert.deepEqual(errors, []);
    await context.close();
    console.log(`${subject}: study-first order, keyboard practice jump, settings, feedback, resume, and completion passed`);
  }
} finally {
  await browser.close();
}
