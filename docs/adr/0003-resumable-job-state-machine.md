# 3. The cascade as a resumable job state machine, with questions to the user

- **Status:** accepted
- **Context:** Localization takes seconds to minutes. It sometimes needs a human hint (a region, a
  few point pairs), and it must survive page reloads.
- **Decision:**
  - A `Job` entity with explicit transitions (`queued → running → awaiting_input | done | failed |
    cancelled`).
  - A `stage` field records where it is, or where to resume.
  - Questions are typed requests (`ChooseRegionRequest`, `PairPointsRequest`) with matching answers.
  - Jobs run on a worker behind a `JobRunner` port, persist after each step, and stream snapshots
    over SSE.
  - Cancellation is cooperative, via a token.
- **Consequences:**
  - The UI is a projection of the job, so a refresh or a shared `?job=` link restores the state.
  - Every branch is unit-tested with fakes.
  - Scaling to a queue with GPU workers means swapping the runner adapter.
