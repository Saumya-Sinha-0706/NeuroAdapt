# Step 8 adult pilot protocol

The initial pilot is for adults who opt in. Recruit an adult teacher for a review run and adult volunteers for the student tasks. Explain the activities, the time involved, the notes you will keep, and that participants can stop or skip a task. Ask for agreement before starting. A school pilot requires separate approval before recruiting or gathering data.

Use a private workspace and a fresh browser profile for each session. Keep the participant key, consent, notes, recordings if separately agreed, test responses, and student link tokens outside Git. For local testing, `private/step8-participants/` is ignored. Keep identifying details separate from session codes. Check `git check-ignore private/step8-participants/session.csv` and `git status --short` before staging anything. Report aggregate results and paraphrase observations that could identify someone. Clear the test profile or revoke its links after use.

## Teacher review

Use fresh, unapproved drafts with practice for each of the three chapters. Record the guide revision, chapter order, and whether the reviewer has previously used NeuroAdapt. Start timing when the draft opens. Stop when publishing succeeds or the reviewer says they cannot publish. Record generation waits and pauses separately. Let the reviewer use the normal editor and source view, approve each item, and publish only if satisfied. Include unflagged items in the review.

Keep one row per chapter and reviewer with elapsed review time, outcome, items reviewed and approved, flags acted on, and counts by correction type. Count distinct content changes by affected item and type. Use source transcription, completeness or accuracy, citation, visual description or graphic, and practice prompt, key, distractors or explanation. Record regeneration and reapprovals separately. An approval click alone does not count as a correction. Summarize minutes and edit counts by chapter, report any abandoned chapters, and record a short example of expensive rework.

## Usability and retest

Use a teacher-approved guide and give the adult a link with no walkthrough first. Rotate which chapter is presented first. Ask the participant to find the guide's big idea, make the text easier to read, find a source passage, and start a chapter test. Ask them to answer one question, check its source, enter a short answer, reload and resume, then find how to report a problem. Invite them to think aloud. Include a narrow-screen or keyboard-only session if that is the participant's normal setup.

For each task record completed independently, completed with help, or blocked. Log time, the first point of confusion, and the prompt or help given. Intervene when the participant asks or after 60 seconds with no progress. Rank problems by blocked tasks and recovery effort, fix the highest-impact reproducible issues, then repeat the same task with a different chapter. Use fresh volunteers for the retest when available. Report repeated testers separately because they already know the interface.

## Learning comparison

Start with a feasibility target of 12 adults, four per chapter and one per sequence within each chapter. Continue in complete four-person blocks within a chapter if recruiting more. Assign the next randomized sequence from a prepared block before the session. Keep assignments and outcomes in the private workspace.

| Sequence | First reading | Second reading |
| --- | --- | --- |
| 1 | Passage A in NeuroAdapt | Passage B in the source PDF |
| 2 | Passage B in the source PDF | Passage A in NeuroAdapt |
| 3 | Passage A in the source PDF | Passage B in NeuroAdapt |
| 4 | Passage B in NeuroAdapt | Passage A in the source PDF |

Each participant sees one chapter and two different passages. Each passage can appear in either format and either position. Use the same device, quiet setting, reading time of up to four minutes per passage, and response time of up to two minutes per question set. Give an unrelated navigation practice task first. Show only the assigned reading material, close it before opening the question sheet, and withhold practice, answer feedback and scores until both periods have ended. Take a one-minute break between periods. Record prior familiarity by passage and any unequal exposure or help. Run the comparison separately from usability tasks on study content.

Use the matching guide section and PDF excerpt identified below. Compare the exact materials before starting and have the adult teacher confirm that both versions contain the information needed for the rubric. Keep the PDF page numbering from the private exports. Prepare the excerpts and any teacher corrections before the first session, then use the same versions for all sequences.

| Chapter | Passage A | Passage B |
| --- | --- | --- |
| Biology | Endomembrane system, the PDF p. 25 summary of rough and smooth ER duties and the equivalent guide material in **The Endomembrane System and Proteins** | Cytoskeleton, the PDF p. 32 summary of filament types and the equivalent guide material in **The Cytoskeleton** |
| History | PDF p. 1 **Ancient Mesopotamia**, first five chronology rows, and the first **Ancient Mesopotamia** guide timeline | PDF p. 1 **Ancient Israel**, first five chronology rows, and the **Ancient Israel** guide timeline |
| Maths | PDF p. 46 zero-product property and the **Zero-Product Property And Quadratic Equations** guide section | PDF p. 50 square root property and the **The Square Root Property** guide section |

**Question sheets and rubric.** Each passage has one recall point and one application point. Accept equivalent wording. Grade responses with the passage ID visible and the reading format hidden.

| Passage | Recall question and key | Application question and key |
| --- | --- | --- |
| Biology A | Which type of ER stores calcium ions? Smooth ER. | A cell is modifying proteins and making phospholipids for its membranes. Which type of ER described in the passage does both? Rough ER. |
| Biology B | Which filament type is widest? Microtubules. | A diagram shows the narrowest and widest filament types. Which type is missing if it should show all three? Intermediate filaments. |
| History A | According to the passage, around what year did Sumerian city-states appear? About 3500 BCE. | Which began earlier in the chronology, the production of bronze or the Akkadian Empire? Bronze production. |
| History B | According to the passage, around what year did Israel divide into two kingdoms? 931 BCE. | Which began earlier in the chronology, the reign of King David or the reign of King Solomon? David's reign. |
| Maths A | If a product equals zero, what must be true of its factors? At least one is zero. | What are both solutions of `(x − 4)(x + 4) = 0`? `−4` and `4`. |
| Maths B | If `x² = k` and `k > 0`, what are the two forms of the solutions? `√k` and `−√k`. | What are both solutions of `x² = 25`? `−5` and `5`. |

Report recruited, completed paired observations, and withdrawals by chapter and sequence. Summarize the paired NeuroAdapt minus PDF score out of two points, its range, and the count of higher, tied, and lower scores. Report time or help deviations and whether passage or order appeared to matter. With a small convenience sample, uncalibrated questions, and immediate recall, treat the results as exploratory. They cannot establish durable learning or generalize to school students.
