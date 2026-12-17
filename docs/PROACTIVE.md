# Proactive intelligence (Phase 8)

## Autonomy levels

| Level | Behavior |
|-------|----------|
| **0** | Monitor only — observe events, no recommendations required |
| **1** (default) | Recommend — suggestions/plans, no automatic execution |
| **2** | Approved execution — run only after explicit human approval |
| **3** | Restricted autonomy — pre-authorized low-risk reversible actions only |
| **4** | **Not implemented** |

Never silently upgraded. Configure in Proactive Center or `PUT /api/v1/proactive/settings`.

LEVEL 3 allow-list defaults: `notify.create`, `recommendation.create`, `memory.candidate`, `schedule.health_check`.  
Never auto: merge, force-push, deploy, shell, purchases, external messages, computer control, execution approve.

## Scheduler

Persisted in PostgreSQL (`proactive_schedules`). Supports once / interval / daily cron (`daily:HH:MM` or `m h * * *`), time zones, pause/resume/cancel, missed-run catch-up, multi-worker locks, run history, retries/dead-letter.

Workers process `proactive_tick` and `proactive_schedule_run` jobs via the existing queue.

## Monitoring

Internal: failed executions, stale tasks, agent errors (checkpointed).  
Optional: GitHub Actions failures when integration credentials exist (untrusted payload).

## Notifications

In-app only. Email/push/voice preferences may be stored but are **not** delivering channels yet.

## Safety

External/GitHub/webhook content is untrusted data. No arbitrary commands from events. Same sandbox and approval boundaries as typed/voice requests.
