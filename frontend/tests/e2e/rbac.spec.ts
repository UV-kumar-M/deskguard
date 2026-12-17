import { expect, test } from '@playwright/test'
import { signIn, testPassword } from './helpers'

test.beforeEach(() => {
  test.skip(!testPassword, 'Set DESKGUARD_TEST_PASSWORD to the seeded local account password.')
})

test('Alice cannot see Bob ticket TKT-102 in the list or chat', async ({ page }) => {
  await signIn(page, 'alice@company.com')
  const ticketList = page.locator('.ticket-list')
  await expect(ticketList).not.toContainText('TKT-102')
  await page.getByLabel('Search').fill('TKT-102')
  await expect(ticketList).toContainText('No tickets found')

  await page.locator('#chat-input-employee').fill('Look up TKT-102')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText(/couldn't find ticket TKT-102 or you don't have access/i)).toBeVisible()
  await expect(page.locator('.chat-messages')).not.toContainText('personal tablet')
})
