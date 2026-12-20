# Ledger Posting and Correction — CI decisions

Date: 2026-12-20  
Status: USER_APPROVED  
Scope: SQLite CI reference only. This record does not approve MySQL DDL, production APIs, MCP exposure, or a production catalog migration.

## Approved decisions

| ID | Topic | Approved decision |
|---|---|---|
| LP-01 | BalanceType catalog | Extensible platform-provided catalog. Initial MVP categories are distinct (labor, intellectual, money, material); catalog codes are stable and may be retired, not repurposed. |
| LP-02 | Posting rule resolution | A dedicated server-owned Ledger Posting rule is linked to the applicable AgreementContributionRule. The client cannot submit LedgerEntry fields or choose a BalanceType/EntryType. |
| LP-03 | Contributions without Ledger effect | Recognition is valid without Ledger posting when the applicable rule says no balance accounting is required. Posting is never inferred merely from the existence of a Contribution or Valuation. |
| LP-04 | Posting magnitude | Use the applicable ContributionValuation when the rule requires valuation; otherwise use compatible ContributionSource allocations. Unit/currency and value-role compatibility are mandatory. |
| LP-05 | Multiple sources | Aggregate compatible sources into one posting; split incompatible dimensions into separate postings. Reject ambiguous or incompatible combinations that cannot be represented without loss. |
| LP-06 | Atomicity | Contribution, ContributionSources, all derived LedgerEntries, and audit event are committed in the same Command Layer transaction as Recognition. |
| LP-07 | Idempotency | Use a server-created PostingBatch identity and enforce uniqueness for the effective posting identity per Contribution and posting rule/EntryType. Replays must return or detect the existing batch without duplicating entries; changing the configuration version must not permit a duplicate posting for the same Contribution/rule. |
| LP-08 | Contribution revision | Revision behavior is controlled by the applicable posting rule. Where a prior posting must be changed, preserve history and use explicit reversal/replacement semantics; never update LedgerEntry in place. |
| LP-09 | Contribution withdrawal | Withdrawal and reversal of every current effective posting are atomic. Reversal is represented through LedgerCorrection; the operation must not double-correct a posting already reversed. |
| LP-10 | Sign semantics | EntryType determines the sign/direction semantics. Client-supplied signs are not trusted; amounts/quantities are validated as non-negative magnitudes and the server applies the catalog-defined direction. |
| LP-11 | EntryType catalog | Use a versioned server-side configuration catalog in the CI reference. EntryType codes and sign semantics are not client-controlled. This does not settle the future physical catalog mapping. |
| LP-12 | BalanceType governance | BalanceTypes are platform-provided. Projects may select among enabled types through approved Agreement rules but cannot create or redefine catalog entries. |

## Implementation constraints

1. The existing explicit `balance_type_id` field remains authoritative; BalanceType is never derived from `entry_type`.
2. Every LedgerEntry has exactly one value form: quantity + unit XOR amount + currency.
3. LedgerEntry and LedgerCorrection history is append-only. Corrections use full reversal in the same Project, Participant, BalanceType, and value form; replacement is optional.
4. A subsequent correction may target only the current replacement leg of the preceding correction chain.
5. Posting rules are resolved from trusted server configuration linked to AgreementContributionRule. No generic client-facing LedgerEntry create command is introduced.
6. ContributionValuation is not automatically treated as source quantity/amount. The rule must explicitly select the valuation path and its unit/currency compatibility.
7. Recognition and posting share the existing CommandDispatcher, authorization, lock planning, UnitOfWork, and audit boundary.
8. Correction uses the fixed `ledger.adjust` permission. Founder does not receive it implicitly; Observer has no write permission.
9. BalanceType catalog governance remains platform-owned. No catalog-management command is introduced in this CI stage.
10. This stage may extend SQLite CI schema and tests only. It must not create or modify MySQL DDL, migrations, seeds, production API, or MCP allow-lists.
11. For LP-08, the CI server-owned posting rule uses `REVERSE_AND_REPOST` or `CARRY_FORWARD`. The former reverses current effective predecessor postings and posts the successor; the latter retains the predecessor effect and suppresses duplicate successor posting. Clients cannot select this behavior.

## CI numeric and catalog compatibility contracts

13. Every non-`NONE` Ledger Posting rule declares its own `value_scale` (0–18). This is a server-owned rule attribute, not a client field and not inferred from a generic global currency setting.
14. Decimal input is exact. Values with meaningful fractional digits beyond the rule scale are rejected; no rounding is performed. Redundant trailing zeroes are accepted. Persisted Ledger magnitudes are normalized to the configured scale.
15. The same scale is applied to source allocations, valuations and correction replacement values. Corrections inherit the scale of the source LedgerEntry. A correction cannot silently increase precision.
16. Every CI EntryType declares the BalanceType codes and value kinds it supports. A posting rule is valid only when its EntryType explicitly supports both dimensions. Reciprocal reversal EntryTypes must support the same dimensions.
17. The CI catalog remains a deliberately small injected fixture. This compatibility contract does not define the final production EntryType/BalanceType inventory or business sign matrix.

## Deferred technical details

- Exact production BalanceType and EntryType code inventory and business sign matrix.
- Exact posting-rule schema/config representation and version migration strategy.
- Whether a given AgreementContributionRule requires valuation, source aggregation, or no posting.
- Physical MySQL mapping and production catalog governance.

These details must be implemented as explicit CI contracts or kept as documented gates; they must not be silently inferred from unrelated fields.
