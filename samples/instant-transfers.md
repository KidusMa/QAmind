# Instant transfers

## Background

Customers can only send money by standard transfer today, which arrives the next business day. Instant transfers let a customer send money to another bank account in the same country within seconds.

## User stories

As a customer, I want to send an instant transfer to a saved payee so that they receive the money immediately.

Acceptance criteria:
- Given a saved payee and enough balance, when I confirm the transfer, then the payee's bank receives it within 10 seconds
- The confirmation screen shows the amount, the fee and the payee name

As a customer, I want to add a new payee while making a transfer so that I don't have to leave the flow.

As a support agent, I want to look up a customer's recent transfers so that I can answer their questions.

## Rules

A customer must not send more than 5,000 EUR in instant transfers per day.
Transfers to a new payee should be limited for security reasons.
The system must charge a fee of 0.50 EUR for each instant transfer, unless the customer has a premium account.
Customers must confirm each transfer with their password.
The transfer list must load quickly, even for customers with many transactions.
If the receiving bank does not support instant transfers, the app should offer an appropriate alternative.
Suspicious transfers must be blocked and reviewed by an administrator.

## Open points

Fee refunds when a transfer is returned: TBD
