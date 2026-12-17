import { expect, test } from '@playwright/test'
import { signIn, signOut, testPassword } from './helpers'

test.beforeEach(() => {
  test.skip(!testPassword, 'Set DESKGUARD_TEST_PASSWORD to the seeded local account password.')
})

test('ticket decisions persist across reload and admin chat survives tab changes', async ({ page }) => {
  const title = `E2E persistence ticket ${Date.now()}`
  const note = 'Persisted resolution from the local E2E test.'
  await signIn(page, 'alice@company.com')
  await page.getByRole('button', { name: '+ New ticket' }).click()
  await page.getByLabel('Title').fill(title)
  await page.getByLabel('Description').fill('A test ticket for reload persistence.')
  await page.getByLabel('Category').selectOption('vpn')
  await page.getByRole('button', { name: 'Create ticket' }).click()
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
  await page.reload()
  await expect(page.locator('.admin-detail-panel')).toContainText(ticketCode)
  await expect(page.locator('.admin-detail-panel')).toContainText('Approved')
  await expect(page.locator('.admin-detail-panel')).toContainText(note)

  await page.getByRole('tab', { name: 'AI Assistant' }).click()
  await page.locator('#chat-input-it_agent').fill('How do I troubleshoot VPN disconnects?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText('Based on DeskGuard policy:', { exact: false })).toBeVisible()
  await page.getByRole('tab', { name: 'Queue' }).click()
  await page.getByRole('tab', { name: 'AI Assistant' }).click()
  await expect(page.locator('.chat-messages')).toContainText('How do I troubleshoot VPN disconnects?')
  await page.getByRole('button', { name: 'Clear chat' }).click()
  await expect(page.locator('.chat-messages')).not.toContainText('How do I troubleshoot VPN disconnects?')

  await signOut(page)
  await signIn(page, 'alice@company.com')
  await page.reload()
  await expect(page.locator('.ticket-detail')).toContainText(ticketCode)
  await expect(page.locator('.ticket-detail')).toContainText('Approved')
  await expect(page.locator('.ticket-detail')).toContainText(note)
})
