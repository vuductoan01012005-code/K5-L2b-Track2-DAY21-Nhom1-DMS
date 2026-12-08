# Before/after comparison

Scope: manifest 48a6e87d28e9, guideline dms-lab-v1.1, same rules.

Flags before **4** → after **2** (resolved 2, new 0, remaining 2).
Confirmed errors before 1 → after 0; unadjudicated after: 0.

| change | rule | sev | clip | frames | field | decision |
|---|---|---|---|---|---|---|
| resolved | EVENT_DURATION | error | demo-vid01 | 150..164 | eyes_closed | confirmed |
| resolved | EVENT_STATE_CONFLICT | error | demo-vid01 | 165..240 | eyes_closed_event | confirmed |
| remaining | EVENT_DURATION | review | demo-vid01 | 466..479 | eyes_closed | accepted_pending |
| remaining | VISIBILITY_MIN | review | demo-vid01 | 455..455 | matphai | false_positive |

Fewer flags does not prove accuracy. Only adjudicated flags count as errors; same manifest/rules/sample required.
