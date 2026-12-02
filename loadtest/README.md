# HoldLedger Contention Test

`contention.js` uses k6 to make 100 real HTTP clients contend for 12 tickets. The script:

1. logs in with the local demo administrator;
2. creates a unique venue, published event, active sales window and 12-capacity ticket type;
3. starts 100 VUs with one concurrent order attempt each;
4. records accepted orders, inventory conflicts and unexpected responses;
5. reads the catalog again and fails if reserved quantity, sold quantity or availability violates
   the inventory invariants.

Run against the Compose network:

```bash
mkdir -p loadtest/results
docker run --rm \
  --network holdledger_default \
  -v "$PWD/loadtest:/scripts" \
  -e BASE_URL=http://api:8000 \
  grafana/k6:0.57.0 run /scripts/contention.js
```

Or use:

```bash
make loadtest
```

Expected result:

```text
orders_created=12
inventory_conflicts=88
reserved_qty=12
sold_qty=0
available_qty=0
```

The order records remain in the local database as real execution evidence. Their pending
reservations will later be released by the normal 15-minute expiry worker. Re-running creates a
new uniquely named event, so results do not reuse prior inventory or fabricated counters.
