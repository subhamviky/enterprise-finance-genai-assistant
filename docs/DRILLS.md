# Failure drills on the real cloud (GCP-02 Phase B)

Each drill breaks one thing on purpose, watches what the system does, restores it, and records how long recovery took. They run in Cloud Shell (they stop and start resources that are already running, and use no model), and each ends with a table row to fill in for the evidence. Do them one at a time, on a quiet landscape, and run `landscape-gcp` on `main` first so you start from a known good state.

```bash
PROJECT=finance-ai-landscape-123456; REGION=us-central1; ZONE=$REGION-a
SETTLEMENT=$(gcloud run services describe settlement-service --region $REGION --format='value(status.url)')
health() { curl -s -o /dev/null -w '%{http_code}' -m 10 -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$SETTLEMENT/actuator/health"; }
```

`health` prints 200 when settlement-service is up. If it prints 401 or 403, your account is not an invoker of the service: add it to `INVOKER_MEMBERS` of the settlement stack, or use the scenario accounts' tokens as the workflow does.

---

## Drill 1: the ledger database VM stops

**What it shows:** settlement-service depends on PostgreSQL on one VM. With the VM stopped, the service must refuse work, not corrupt or invent anything; after the VM starts, it must recover by itself, with the data intact.

```bash
echo "before: $(health)"                                              # expect 200
gcloud compute instances stop ledger-db --zone $ZONE --quiet
T0=$(date +%s)
sleep 45; echo "VM stopped, health: $(health)"                        # expect not 200 (503/500/timeout)
gcloud compute instances start ledger-db --zone $ZONE --quiet
T1=$(date +%s); echo "VM start accepted after $((T1-T0)) s since the stop"
until [ "$(health)" = "200" ]; do sleep 5; done
echo "RECOVERED: health 200 again $(( $(date +%s) - T1 )) s after the VM start was requested"
```

Then confirm nothing was lost: run `landscape-gcp` on `main`; all 14 steps should still pass, and step 8 balances the ledger.

| Recorded | Value |
|---|---|
| Health while the VM was stopped | 27 Nov: `000` (no answer); 29 Nov with the 5 s timeout: `503`, and one request answered `503` in 5.27 s |
| Seconds from the start request to health 200 | 40 s (27 Nov), 38 s (29 Nov) |
| `landscape-gcp` after recovery | pass (14 of 14, both times) |

**Why it recovers by itself:** the database container is a systemd service with `Restart=always` that waits for the password from Secret Manager (retries for up to 10 minutes) before starting; the data is on the VM's persistent disk. Cloud Run's startup probe (`/actuator/health`) keeps new instances out of service until the database answers.

---

## Drill 2: Pub/Sub stops delivering settlement events to audit-ai

**What it shows:** audit-ai receives events by Pub/Sub push. If delivery stops, events must wait in the subscription (retained 24 hours), and when delivery resumes they must be audited exactly once, with no manual repair.

Record the push settings first (the pause removes them; the restore puts them back):

```bash
SUB=audit-settlement-events
ENDPOINT=$(gcloud pubsub subscriptions describe $SUB --format='value(pushConfig.pushEndpoint)')
SA=$(gcloud pubsub subscriptions describe $SUB --format='value(pushConfig.oidcToken.serviceAccountEmail)')
AUD=$(gcloud pubsub subscriptions describe $SUB --format='value(pushConfig.oidcToken.audience)')
echo "$ENDPOINT | $SA | $AUD"          # all three must be non-empty before you go on
```

Break it (the subscription becomes a pull subscription: nothing is pushed):

```bash
gcloud pubsub subscriptions modify-push-config $SUB --push-endpoint=""
```

Now generate events: run `landscape-gcp` on `main` (Run workflow). **Expected: it fails at step 2** (`timed out waiting for … audit-ai`), because no event reaches audit-ai. That failure is the evidence that the drill really broke delivery.

Restore, and time the recovery:

```bash
gcloud pubsub subscriptions modify-push-config $SUB --push-endpoint="$ENDPOINT" \
  --push-auth-service-account="$SA" --push-auth-token-audience="$AUD"
T0=$(date +%s)
until gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="audit-ai-service" AND httpRequest.requestMethod="POST" AND httpRequest.status=204' \
      --freshness=5m --limit=1 --format='value(timestamp)' | grep -q .; do sleep 5; done
echo "FIRST EVENT DELIVERED $(( $(date +%s) - T0 )) s after the restore"
```

Then run `landscape-gcp` again: it must pass (a redelivered event adds no second finding: step 9b).

| Recorded | Value |
|---|---|
| Step of the failed run | step 2 |
| Seconds from the restore to the first delivered event | |
| Second `landscape-gcp` run | pass / fail |

If the dead-letter queue received anything (`gcloud pubsub subscriptions pull audit-settlement-events-dlq --limit=3`, no `--auto-ack`), note it: after `max_delivery_attempts` (5) a message goes there, which does not happen here because the subscription is paused, not failing.

---

## Drill 3: restore the ledger from its backup

**What it shows:** the daily `pg_dump` in Cloud Storage can actually be restored. A backup that was never restored is not a backup. The drill restores into a scratch database and never touches the live one.

The database VM can **write** backups but not read them (`roles/storage.objectCreator` only, on purpose: a compromised database host cannot read or delete its own backups). So the restore is done by you: download the dump in Cloud Shell, check it is a whole gzip, and stream it into the VM over IAP.

```bash
PROJECT=finance-ai-landscape-123456; ZONE=us-central1-a; BUCKET=$PROJECT-ledger-backups
VM="gcloud compute ssh ledger-db --zone $ZONE --tunnel-through-iap --command"
$VM 'sudo systemctl start ledger-backup.service; sleep 5; sudo systemctl is-failed ledger-backup.service || true'   # inactive = it ran and finished
LATEST=$(gcloud storage ls gs://$BUCKET | sort | tail -1 | sed "s#gs://$BUCKET/##"); echo "restoring $LATEST"
gcloud storage cp gs://$BUCKET/$LATEST /tmp/ledger.sql.gz && ls -l /tmp/ledger.sql.gz
gunzip -t /tmp/ledger.sql.gz && echo "the dump is a whole, valid gzip"
time {
  $VM "sudo docker exec ledger-db psql -U settlement -d postgres -c 'drop database if exists restore_test' -c 'create database restore_test'"
  gunzip -c /tmp/ledger.sql.gz | $VM "sudo docker exec -i ledger-db psql -q -U settlement -d restore_test >/dev/null"
  $VM "echo live:     \$(sudo docker exec ledger-db psql -At -U settlement -d settlement -c 'select count(*) from settlement') settlements; echo restored: \$(sudo docker exec ledger-db psql -At -U settlement -d restore_test -c 'select count(*) from settlement') settlements"
  $VM "sudo docker exec ledger-db psql -U settlement -d postgres -c 'drop database restore_test'"
}
rm -f /tmp/ledger.sql.gz
```

The two counts should be equal (or the restored one smaller only by settlements made after that backup ran).

| Recorded | Value |
|---|---|
| Backup object and size | |
| `gunzip -t` | valid / not |
| Settlements live / restored | |
| Seconds for the restore | |

**What the first attempt taught (27 November 2026):** run from the VM, the restore failed with `gzip: unexpected end of file` and an empty scratch database. The cause was not the backup: the VM's account cannot read the bucket (by design), the download got a 403 that `curl -sf` hid, and `gunzip` was handed nothing. A drill that fails for a reason of its own design is still useful: it proved the write-only backup account, and the drill now restores the way an operator would.

---

## Drill 4: redeploy the assistant while an approval waits

**What it shows:** the state of a proposal is in Firestore, not in the service. A new Cloud Run revision deployed between the proposal and the approval must not lose it, and the approval must still post exactly once.

The scenario runs in two halves for this drill (`phase` input of the `landscape-gcp` workflow). In the assistant repository, Actions, `landscape-gcp`, Run workflow:

1. **Target `cloud`, phase `propose`.** It runs steps 1 to 6 (an order, the short payment, the cited explanation, the proposal) and stops with the approval waiting. In its log find the line `DRILL_STATE {...}`: copy the whole JSON (it carries the run id and the approval id).
2. **Redeploy the assistant** (Cloud Shell). The environment variable only forces a new revision; the code is unchanged:
```bash
REGION=us-central1
gcloud run services describe genai-assistant-service --region $REGION --format='value(status.latestReadyRevisionName)'    # before
gcloud run services update genai-assistant-service --region $REGION --update-env-vars DRILL_REDEPLOY=$(date +%s) --quiet
gcloud run services describe genai-assistant-service --region $REGION --format='value(status.latestReadyRevisionName)'    # after: a new number
```
3. **Target `cloud`, phase `approve`**, with `run` = the run id inside `DRILL_STATE` and `state` = the whole `DRILL_STATE` JSON. It runs steps 7 to 10: an investigator cannot approve, a second person approves and the write-off is posted and read back, the ledger holds one balanced write-off, the exception is RESOLVED, replays post nothing twice.

Expected: every step of the second half passes against the new revision.

| Recorded | Value |
|---|---|
| Revision before / after | |
| Minutes the approval waited | |
| Steps 7 to 10 on the new revision | pass / fail |
| Adjustments for the settlement | 1 |

Also try, once, the expiry (it needs no new revision): run the propose phase, wait more than 24 hours (or set `expires_after_hours` low on a test revision), and approve: the answer must be 410 and nothing posted. The same behaviour is tested in CI with a clock (`tests/test_approval_recovery.py`).

---

## Drill 6: promote a revision with a canary, and roll back a bad one

**What it shows:** a new revision of the assistant reaches customers in steps, and a bad one is taken back by the pipeline, not by a person at night. Actions, `promote`, Run workflow (works from a phone, desktop view).

1. **Normal run** (`ref` main, `break` unticked). The jobs go: `deploy` (a revision with 0% traffic on its own tag URL) → `shift10` (10% canary) → `gate10` (the 14-step scenario against the candidate's tag URL) → `promote` (100%) → `gate100` (the scenario through the service URL). `rollback` is skipped. The run summary names the previous and the new revision.
2. **Broken run** (`break` ticked). The candidate's reconciliation URL points nowhere. `gate10` must fail (step 1 cannot read the exception), `promote` and `gate100` are skipped, and `rollback` puts 100% back on the previous revision, removes the tag, and writes a clean no-traffic revision so the broken setting is not left in the service template.

After the broken run confirm, in Cloud Shell, that the service serves the old revision and that `landscape-gcp` on `main` passes:

```bash
gcloud run services describe genai-assistant-service --region us-central1 --format='value(status.traffic[0].revisionName,status.traffic[0].percent)'
```

Results of 29 November 2026 (run 46222608478 and run 46223374049 in the `promote` workflow):

| Recorded | Normal run | Broken run |
|---|---|---|
| Revision before / after | `genai-assistant-service-00022-vjt` → `c22608478` (100%) | `c22608478` stays at 100%; candidate `c23374049` never kept traffic |
| Which gate failed | none: gate10 passed in 82 s, gate100 in 70 s | gate10, at scenario step 5 (the assistant could not reach reconciliation) |
| Time | 3 min 25 s from start to 100%; 4 min 38 s for the whole run | **16 s** from the failed gate (04:09:31 UTC) to the end of the rollback (04:09:47 UTC) |
| Service serves | the new revision | the previous revision `c22608478`; `restore-template` then restored the real reconciliation URL in the service template (12 s, no traffic moved) |

What the canary showed. In the broken run steps 1 to 4 of the scenario passed on the candidate (orders paid, audit flagged, the statement matched and excepted) and only the step that needs reconciliation failed: the gate localised the fault, not just detected it.

**What the first attempts taught (28 to 29 November 2026):** three runs failed for reasons of their own before this succeeded, and each is written up: a wrong job output (review 0008), spent stock (reviews 0002 and 0008), and a broken setting left in the service template by an earlier failed break drill, which made a *normal* candidate fail the gate (review 0011). The last one led to two changes: every deploy now sets the reconciliation URL explicitly, and a `restore-template` job restores it after every break drill whatever happened above.

**Limits, stated plainly:** the 10% canary gets the scenario's traffic plus whatever real traffic arrives; this landscape has almost none, so the gate, not live error rates, is what catches a bad candidate. `ops deploy` still goes straight to 100%: use `promote` for changes that matter. The tag URL is tested with tokens minted for the service URL; if Cloud Run rejects that audience, `gate10` fails on step 1 with 401 even for a good candidate (see the first-run notes below once it has run).

---

## Drills 5 and onward: run in CI on every change

The failure-injection matrix (`tests/test_failure_matrix.py`) is a set of drills that run against the stand-ins on every commit: the model unavailable (429 or 503) degrades to the verified facts; a replayed approval posts nothing twice; concurrent approvals post once; a settlement outage leaves nothing posted; a reconciliation outage leaves the exception open but keeps the posting. With drills 1 to 4 and 6 in the cloud they make the "at least five drills, three in the cloud" criterion of the plan.
