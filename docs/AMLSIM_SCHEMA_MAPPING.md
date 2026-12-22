# IBM AMLSim extract — schema mapping and constraints

Dataset identifier used by the local importer: `IBM_AMLSIM_100V_17144T`.

## Imported source inventory

| File | Records | Fields retained |
|---|---:|---|
| `accounts.csv` | 100 | `ACCOUNT_ID`, `CUSTOMER_ID`, `INIT_BALANCE`, `COUNTRY`, `ACCOUNT_TYPE`, `IS_FRAUD`, `TX_BEHAVIOR_ID` |
| `transactions.csv` | 17,144 | `TX_ID`, `SENDER_ACCOUNT_ID`, `RECEIVER_ACCOUNT_ID`, `TX_TYPE`, `TX_AMOUNT`, `TIMESTAMP`, `IS_FRAUD`, `ALERT_ID` |
| `alerts.csv` | 18 | `ALERT_ID`, `ALERT_TYPE`, `IS_FRAUD`, `TX_ID` and the alert-level transaction context fields |

## Mapping

| Internal field | Source field |
|---|---|
| `financial_accounts.external_account_id` | `accounts.ACCOUNT_ID` |
| `financial_accounts.customer_reference` | `accounts.CUSTOMER_ID` |
| `financial_accounts.initial_balance` | `accounts.INIT_BALANCE` |
| `financial_accounts.country` | `accounts.COUNTRY` |
| `financial_accounts.account_type` | `accounts.ACCOUNT_TYPE` |
| `financial_accounts.dataset_is_fraud` | `accounts.IS_FRAUD` |
| `financial_accounts.transaction_behavior_id` | `accounts.TX_BEHAVIOR_ID` |
| `financial_transactions.external_transaction_id` | `transactions.TX_ID` |
| `financial_transactions.sender_account_id` | `transactions.SENDER_ACCOUNT_ID` → canonical account |
| `financial_transactions.receiver_account_id` | `transactions.RECEIVER_ACCOUNT_ID` → canonical account |
| `financial_transactions.transaction_type` | `transactions.TX_TYPE` |
| `financial_transactions.amount` | `transactions.TX_AMOUNT` |
| `financial_transactions.simulation_step` | `transactions.TIMESTAMP` |
| `financial_transactions.dataset_is_fraud` | `transactions.IS_FRAUD` |
| `financial_transactions.dataset_alert_id` | `transactions.ALERT_ID` except the unassigned sentinel |
| `dataset_alerts.external_alert_id` | `alerts.ALERT_ID` |
| `dataset_alerts.alert_type` | `alerts.ALERT_TYPE` |
| `dataset_alert_transactions` | `alerts.TX_ID` → `transactions.TX_ID` |

## Case generation

One investigator case is created for each distinct imported alert group. Alert-linked transactions are referenced through `dataset_alert_transactions`; the case generator does not fabricate victim identities or clone transaction records.

## Interpretation constraints

- The supplied extract contains four alert groups: two `fan_in` and two `cycle` patterns.
- `TIMESTAMP` is a simulator step, not a wall-clock datetime. Ordering and rapid-onward indicators use simulator steps. The application does not claim a real 48-hour time range.
- `IS_FRAUD` and alert types are simulator-provided labels. They are retained as dataset metadata, not treated as investigator conclusions or real-world fraud determinations.
- Dataset amounts are shown as `AMLSim units`, not INR or UPI amounts.
