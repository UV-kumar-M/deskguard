import { expect, test } from '@playwright/test'
import { signIn, testPassword } from './helpers'

test.beforeEach(() => {
  test.skip(!testPassword, 'Set DESKGUARD_TEST_PASSWORD to the seeded local account password.')
})

test('employee can sign in with valid credentials', async ({ page }) => {
  await signIn(page, 'alice@company.com')
  await expect(page).toHaveURL(/\/employee$/)
  await expect(page.getByText('Employee workspace')).toBeVisible()
})

test('invalid credentials show a sign-in error', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('alice@company.com')
  await page.getByLabel('Password').fill('NotTheLocalPassword123!')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText(/invalid email or password/i)
})

test('sign out clears token and chat storage', async ({ page }) => {
  await signIn(page, 'alice@company.com')
  await page.locator('#chat-input-employee').fill('How do I troubleshoot VPN disconnects?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText('Based on DeskGuard policy:', { exact: false })).toBeVisible()
  await expect
    .poll(() =>
      page.evaluate(
        () => Object.keys(sessionStorage).filter((key) => key.startsWith('deskguard_chat_')).length,
      ),
    )
    .toBeGreaterThan(0)

  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  expect(
    await page.evaluate(() => localStorage.getItem('deskguard_access_token')),
  ).toBeNull()
  expect(
    await page.evaluate(
      () => Object.keys(sessionStorage).filter((key) => key.startsWith('deskguard_chat_')),
    ),
  ).toEqual([])
})
