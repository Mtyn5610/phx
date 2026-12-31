# Wallet-bound token payment claims

The original token contract, treasury address, chain and example amounts are unchanged.
This draft performs no blockchain transfers, and the tests use mocked RPC receipts and
ephemeral test wallets only.

## API change (authenticated endpoints)

1. After sending a direct ERC-20 transfer from an externally owned account (EOA),
   call `POST /payments/claim-message` with `tx_hash` and `plan_type`
   (`monthly` or `yearly`). Use the account that should receive subscription credit.
2. Present the returned exact `message` to the user's wallet for EIP-191
   personal signing (e.g. `personal_sign`). Do not alter the text, whitespace,
   or fields. The user must review the account, plan, chain, treasury and transaction.
   Never send private keys, seed phrases, or account passwords to the API.
3. Call `POST /payments/verify-token` with the same fields and a 65-byte
   `0x`-prefixed hex `signature`. Missing or invalid signatures fail closed.
   The recovered signer must equal the transaction/transfer sender.
4. A transaction hash can be credited only once. The payment row and subscription
   expiry are written in one transaction. Competing distinct payments for the same
   user serialize before reading expiry. SQLite uses BEGIN IMMEDIATE; PostgreSQL
   uses a user row lock. Do not treat other database dialects as supported.

Set `PAYMENT_CLAIM_DOMAIN` to a stable, unique deployment namespace before enabling
payments. It is included in the signed message to prevent reuse across deployments with
different namespaces. Never share a production namespace with test or staging.
The existing fixed token price example is not a live quote. Configure plan amounts
independently, and review them before accepting real payments.

## Limitations

- Existing clients must implement the new claim-message/signature flow before enabling payments.
- Only EOA wallet signatures and direct calls to the configured token contract are supported;
  exchange withdrawals, relayers and smart contract wallet signatures are not supported.
- The RPC provider is trusted. Canonical-block checks and confirmation depth reduce, but do
  not eliminate, reorganization risk. A payment must also have an exact matching token amount.
- Separate installations sharing the same treasury/token must coordinate replay protection
  and use distinct domains; a unique transaction constraint is local to one database.
- No migration or deployment is included with this change.
