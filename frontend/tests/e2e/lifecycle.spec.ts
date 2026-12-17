import { expect, test } from '@playwright/test'
import { signIn, signOut, testPassword } from './helpers'

test.beforeEach(() => {
  test.skip(!testPassword, 'Set DESKGUARD_TEST_PASSWORD to the seeded local account password.')
})

test('employee-confirmed request can be approved by IT and seen with its note', async ({ page }) => {
  const title = 'E2E VPN request verification flow'
  const note = 'Approved in the local Playwright lifecycle test.'
  await signIn(page, 'alice@company.com')
  await page.locator('#chat-input-employee').fill(
    `Please create a ticket for VPN access for my work laptop. ${title}`,
  )
  await page.getByRole('button', { name: 'Send' }).click()

  const confirmCard = page.locator('.confirm-card')
  await expect(confirmCard).toBeVisible()
  await expect(confirmCard).toContainText('Review proposed ticket')
  await confirmCard.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByText(/was created and is pending IT review/i)).toBeVisible()
  await expect(page.locator('.ticket-detail')).toContainText(title)
  const ticketCode = (await page.locator('.ticket-detail .ticket-code').innerText()).trim()

  await signOut(page)
  await signIn(page, 'admin@company.com')
  const queueTicket = page.getByRole('button', { name: new RegExp(ticketCode) })
  await expect(queueTicket).toBeVisible()
  await queueTicket.click()
  await page.getByLabel('Resolution note').fill(note)
  await page.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(page.locator('.admin-detail-panel')).toContainText('Approved')
  await expect(page.locator('.admin-detail-panel')).toContainText(note)

  await signOut(page)
  await signIn(page, 'alice@company.com')
  await expect(page.locator('.ticket-detail')).toContainText(ticketCode)
  await expect(page.locator('.ticket-detail')).toContainText('Approved')
  await expect(page.locator('.ticket-detail')).toContainText(note)
})
