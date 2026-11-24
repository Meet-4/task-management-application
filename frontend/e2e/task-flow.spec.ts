import { randomUUID } from 'node:crypto';

import { expect, type Page, test } from '@playwright/test';

const apiOrigin = process.env.E2E_API_ORIGIN ?? 'http://127.0.0.1:8000';
const webOrigin = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5173';

interface TestIdentity {
  displayName: string;
  email: string;
  password: string;
}

function identity(label: string): TestIdentity {
  const runId = `${Date.now()}-${randomUUID()}`;
  return {
    displayName: `E2E ${label}`,
    email: `e2e-${label.toLowerCase()}-${runId}@example.com`,
    password: `E2E! ${runId} reliable passphrase`,
  };
}

async function register(page: Page, account: TestIdentity) {
  await page.goto('/register');
  await page.getByLabel('Display name').fill(account.displayName);
  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole('heading', { level: 1, name: 'My tasks' })).toBeVisible();
}

async function createTask(page: Page, title: string, description: string) {
  await page.getByRole('button', { name: 'New task' }).click();
  const dialog = page.getByRole('dialog', { name: 'Create a task' });
  await dialog.getByLabel('Title').fill(title);
  await dialog.getByLabel('Description').fill(description);
  await dialog.getByLabel('Priority').selectOption('high');
  await dialog.getByRole('button', { name: 'Create task' }).click();
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
}

test.beforeEach(async ({ request }) => {
  const response = await request.get(`${apiOrigin}/health/ready`);
  expect(response.ok(), `API readiness failed: ${response.status()}`).toBeTruthy();
});

test('completes password security and revokes every active device', async ({ browser, page }) => {
  const account = identity('Auth');
  const newPassword = `${account.password} updated`;
  await register(page, account);

  await page.getByRole('link', { name: 'Security' }).click();
  await expect(page).toHaveURL(/\/settings\/security$/);
  await page.getByLabel('Current password').fill(account.password);
  await page.getByLabel('New password', { exact: true }).fill(newPassword);
  await page.getByLabel('Confirm new password').fill(newPassword);
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('status')).toContainText('Password changed');
  await expect(
    page.getByRole('heading', { level: 1, name: 'Sign in to your workspace' }),
  ).toBeVisible();

  await page.getByLabel('Email address').fill(account.email);
  await page.getByLabel('Password', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Invalid email or password');

  await page.getByLabel('Password', { exact: true }).fill(newPassword);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole('heading', { level: 1, name: 'My tasks' })).toBeVisible();

  await page.reload();
  await expect(page.getByRole('heading', { level: 1, name: 'My tasks' })).toBeVisible();

  const otherContext = await browser.newContext({ baseURL: webOrigin });
  try {
    const otherPage = await otherContext.newPage();
    await otherPage.goto('/login');
    await otherPage.getByLabel('Email address').fill(account.email);
    await otherPage.getByLabel('Password', { exact: true }).fill(newPassword);
    await otherPage.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(otherPage).toHaveURL(/\/app$/);

    await page.getByRole('link', { name: 'Security' }).click();
    await page.getByRole('button', { name: 'Log out all devices' }).click();
    await expect(page).toHaveURL(/\/login$/);

    await otherPage.reload();
    await expect(otherPage).toHaveURL(/\/login$/);
  } finally {
    await otherContext.close();
  }
});

test('creates, edits, completes, filters, searches, and deletes tasks', async ({ page }) => {
  const account = identity('Tasks');
  const suffix = randomUUID().slice(0, 8);
  const firstTitle = `Release checklist ${suffix}`;
  const updatedTitle = `Release checklist ready ${suffix}`;
  const secondTitle = `Roadmap review ${suffix}`;

  await register(page, account);
  await createTask(page, firstTitle, 'Validate the production release path.');
  await createTask(page, secondTitle, 'Confirm the next-quarter priorities.');

  await page.getByRole('button', { name: `Edit ${firstTitle}` }).click();
  const editDialog = page.getByRole('dialog', { name: 'Edit task' });
  await editDialog.getByLabel('Title').fill(updatedTitle);
  await editDialog.getByLabel('Description').fill('Validated and ready to ship.');
  await editDialog.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByRole('heading', { name: updatedTitle, exact: true })).toBeVisible();

  await page.getByRole('button', { name: `Mark ${updatedTitle} complete` }).click();
  await expect(
    page.getByRole('button', { name: `Mark ${updatedTitle} not complete` }),
  ).toBeVisible();

  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await expect(page.getByRole('heading', { name: updatedTitle, exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: secondTitle, exact: true })).toHaveCount(0);

  await page.getByRole('button', { name: 'Clear filters' }).click();
  const search = page.getByRole('searchbox', { name: 'Search tasks' });
  await search.fill(secondTitle);
  await expect(page.getByRole('heading', { name: secondTitle, exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: updatedTitle, exact: true })).toHaveCount(0);
  await search.clear();
  await expect(page.getByRole('heading', { name: updatedTitle, exact: true })).toBeVisible();

  await page.getByRole('button', { name: `Delete ${updatedTitle}` }).click();
  const deleteDialog = page.getByRole('dialog', { name: 'Delete this task?' });
  await expect(deleteDialog.getByText(updatedTitle, { exact: true })).toBeVisible();
  await deleteDialog.getByRole('button', { name: 'Delete task' }).click();
  await expect(page.getByRole('heading', { name: updatedTitle, exact: true })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: secondTitle, exact: true })).toBeVisible();
});
