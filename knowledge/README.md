# Shamba AI knowledge base

Each `.md` file here is one knowledge entry that the server loads into the advisor at startup.
AIDPA selects ventures partly on **access to validated local agricultural knowledge**. This folder
is where that knowledge lives, so a partner agronomist can review it and approve it entry by entry.

## Entry format

```
---
title: Fall armyworm (viwavijeshi vamizi) in maize
crops: maize
regions: all
status: draft            # draft | validated
source: [publication, institution or agronomist]
reviewed_by: [name, institution]
reviewed_on: [YYYY-MM-DD]
---
Body text: practical, short, Tanzanian context.
```

- The advisor gives **validated** entries priority and treats **draft** entries as unconfirmed.
- To approve an entry, an agronomist checks it, fills in `source`, `reviewed_by` and `reviewed_on`,
  and sets `status: validated`. Restart the server to reload.
- The review dashboard at `/review` shows how many entries are validated.

The seed entries below are **drafts written by AI from general agronomy knowledge**. They must be
checked by a qualified agronomist (e.g. TARI or SUA) before the pilot.
