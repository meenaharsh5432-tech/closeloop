# Sample applications

Three small fictional services that Closeloop is allowed to investigate. Each holds one deliberately planted bug
and a captured log. All records, customers and policies are invented.

| Service | Function | Planted bug | What a business user reports |
| --- | --- | --- | --- |
| `collections` | `daily_total` | Totals by creation date instead of settlement date. Refunds are also ignored. | "The collection dashboard is showing incorrect numbers." |
| `whatsapp` | `normalize_phone` | Sends local numbers without a country code. | "Customers are not receiving WhatsApp messages." |
| `dialer` | `load_queue` | One extra database query for every customer. | "The dialer is very slow." |

Closeloop never edits these files. It tests a changed copy in a temporary directory and commits an accepted
candidate to a separate local Git repository for human review.
