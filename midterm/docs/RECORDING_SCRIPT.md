# Recording script: midterm video (target 16–17 min)

Read top to bottom. Every step is **DO → SAY → EXPECT → IF IT FAILS**.
⏱ marks anything slow. ★ marks the four things you must land.

Folder used everywhere: `C:\Users\sarth\Desktop\297\CMPE297\midterm`
Panel headings show in CAPITALS on screen (CHAT, INBOX, OUTBOX, APPROVALS, TIMERS, MEMORY, PERMISSION LOG).

---

## PREP (before you hit record)

**1. Reset to a clean state.** In any PowerShell window:

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm
Remove-Item -Recurse -Force data\agent.db, data\agent.db-wal, data\agent.db-shm, data\sessions, agent\memory, agent\workspace -ErrorAction SilentlyContinue
```

This deletes only the default runtime state. Your saved runs under `data\live-*` and `data\demo-*` are untouched. If the server is running, stop it first (Ctrl+C in its window).

**2. Open two PowerShell terminals**, both in the midterm folder:

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm
```

- **Terminal A** = the server. Leave it empty for now: you start the server on camera.
- **Terminal B** = commands (tests, the TOCTOU tool, the secrets check).

**3. Open in VS Code, as tabs in this order:**
1. `midterm\README.md`
2. `assignment2\partA\stage_15_subagents\main.py`
3. `assignment2\partA\stage_15_subagents\subagent.py`
4. `midterm\runners\harness\main.py`
5. `midterm\docs\redteam_results.md`
6. `midterm\docs\transcripts\05_harness_live.md`
7. `midterm\docs\transcripts\03_harness_scripted_demo.md`

**4. Browser:** an empty tab ready for `http://127.0.0.1:8900`. The dashboard is laid out for about 1600×900; if your screen is smaller, zoom the browser to 80–90%.

**5. Window order on screen:** browser on the left, about two thirds of the width. Terminals A and B stacked on the right. VS Code behind the browser, so you switch to it with Alt+Tab. This script goes on your second screen.

**6. Check:** no other program is using port 8900 (no other `run.py` running).

---

## 1. Opening (0:00–1:00)

**DO** Show the README in VS Code (tab 1), scrolled to the top.

**SAY** "This is my CMPE 297 midterm: an always-on agent harness. Anthropic's guide on building always-on agents describes five pieces around an agent loop: an inbox of events, timers, memory, permissions, and an outbox. I built all five, and the agent loop inside is the coding harness I wrote myself in assignment 2. It's in my CMPE297 repo under the midterm folder, and it runs entirely on this laptop with two commands. There's no Docker, no Telegram, no cloud and no paid services."

**EXPECT** The README title "Midterm: an always-on agent harness, on one laptop".

---

## 2. Start it up (1:00–3:00)

**DO** Terminal A, command 1 (⏱ about 10 s on the existing venv):

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm; py -3.11 -m venv .venv; C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**SAY** "Command one makes a virtual environment and installs four packages: FastAPI, uvicorn, pytest and httpx. That's the whole dependency list. SQLite comes with Python."

**EXPECT** "Requirement already satisfied" lines, and a yellow pip upgrade notice, which is harmless.

**IF IT FAILS** If `py -3.11` isn't found, skip it. The venv already exists, so just run the pip part.

---

**DO** Terminal A, command 2:

```powershell
C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe C:\Users\sarth\Desktop\297\CMPE297\midterm\run.py --slow
```

**SAY** "Command two starts everything in one process: the web server, the worker, the scheduler and the dispatcher. I'm adding the slow flag only for this recording. A run normally takes about ten milliseconds, so without it you'd never see an event in its claimed state."

**EXPECT** `always-on harness: http://127.0.0.1:8900  runner=scripted  (slow demo pacing)` within about 2 s.

**IF IT FAILS** "address already in use" means another run.py is still running. Close it, then press Up and Enter.

---

**DO** Browser: open `http://127.0.0.1:8900`.

**SAY** "Here's the dashboard. Everything is on one screen. On the left is CHAT, the conversation with the agent. In the middle, INBOX is every event that comes in, and OUTBOX is every message going out. On the right, APPROVALS is where the agent asks me before anything risky. TIMERS are things the agent scheduled for itself, MEMORY is its memory files on disk, and the PERMISSION LOG records every decision the permission layer made. The header shows which runner is active, and the secrets it may use, by name only."

**EXPECT** Header "Always-on agent", "runner: scripted", all seven panel headings, and empty tables ("No timers yet.", "No pending approvals.").

**IF IT FAILS** Header says "disconnected: is run.py running?": check Terminal A, then refresh.

---

## 3. The basic loop (3:00–4:00)

**DO** Click the chip button **hi** (under the chat box). Then point at INBOX row #1.

**SAY** "I'll send one message. Watch the INBOX. The event arrives as pending. The worker claims it, and there's only ever one active worker, enforced with a lease and an atomic claim. Then the run finishes and it's done. The reply goes into the OUTBOX as pending, and the dispatcher delivers it."

**EXPECT** Over about 5 s: INBOX #1 goes `pending` → `claimed` → `done`; OUTBOX #1 goes `pending` → `delivered`; the reply appears in CHAT ("Hi! I'm your always-on agent…").

**IF IT FAILS** If you missed a state, just say "and it's done". It is still correct.

---

## 4. Timers (4:00–5:30) ★ LAND THIS: the timer fires while you're talking

**DO** Click the chip **remind me in 20 seconds to stretch**. Point at the TIMERS panel countdown.

**SAY** "Now I'll ask for a reminder in twenty seconds. The agent sets that timer itself, with a tool. That's what makes it always on: it can wake itself up later."

**EXPECT** About 5 s later, CHAT shows "Okay, timer #1 set: follow-up in 20s…", and TIMERS row #1 counts down.

---

**DO** Keep talking. Don't touch anything. ⏱ The timer fires about 24 s after you clicked, and the reminder reaches the chat about 4 s after that.

**SAY (keep going until it interrupts you)** "While that counts down, here's how timers actually work. The scheduler never runs anything itself. Once a second it looks for timers that are due, and for each one it writes an event into the inbox, the same inbox my message just went into. So a timer firing and a person typing look identical to the worker. It claims the event, runs it, and replies through the outbox. Each timer occurrence gets a dedupe key, so even a second scheduler couldn't fire the same reminder twice. And recurring schedules work the same way, with cron or 'every thirty seconds'—"

**EXPECT** Mid-sentence: a new INBOX row with source `timer` appears, then CHAT shows **"Reminder: stretch. (timer #1)"**.

**SAY (when it pops up)** "—and there it is. Nobody typed anything. The agent woke itself up, came in through the inbox like any other event, and told me."

**IF IT FAILS** If nothing appears after about 35 s, look at TIMERS. If "fired" shows 1, the reminder is in the OUTBOX; point at it there.

---

## 5. Memory (5:30–7:00)

**DO** Click the chip **remember that the midterm demo is on Friday**. Point at MEMORY → `notes.md`.

**SAY** "Memory is plain files on disk, not database rows, the way the guide describes it. A run reads the files at the start, and what it learned is written back when the run commits, through the same permission check as any other tool."

**EXPECT** About 5 s later, CHAT shows "Noted: the midterm demo is on Friday. It's in notes.md.", and `notes.md` in MEMORY gains "- the midterm demo is on Friday" (it flashes yellow).

---

**DO** Click Terminal A and press **Ctrl+C**.

**SAY** "Now I'll stop the whole server."

**EXPECT** The PowerShell prompt comes back within a second, and the dashboard header turns to "disconnected: is run.py running?".

**IF IT FAILS** If Ctrl+C doesn't respond, press it once more. Avoid closing the window: a hard kill leaves the worker lease behind, and the restarted server then waits up to 10 s before answering.

---

**DO** Terminal A: press **Up**, then **Enter** (the same command):

```powershell
C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe C:\Users\sarth\Desktop\297\CMPE297\midterm\run.py --slow
```

**EXPECT** The startup line again within about 2 s; the dashboard header comes back with a new worker id.

---

**DO** Click the chip **what do you remember?**

**SAY** "It's a brand new process with nothing in memory, so I'll ask what it remembers."

**EXPECT** About 5 s later: **"From my memory files: notes: the midterm demo is on Friday."**

**SAY** "It survived the restart, because it was never in the process. It's just a file."

**IF IT FAILS** No reply after 15 s: you probably closed the window instead of pressing Ctrl+C. Keep talking about memory as files for 10 s; it will answer once the old lease expires.

---

## 6. Permissions and approvals (7:00–10:00)

### 6a. The normal approval path

**DO** Click the chip **email my notes to advisor@example.edu**.

**SAY** "Sending email on my behalf is in the ask tier, so the agent can't just do it."

**EXPECT** INBOX row shows `waiting`, and an APPROVALS card appears: "Approval #1 · send_email", rule `email-needs-approval`, a sha256, the exact arguments, and **Approve** and **Deny** buttons.

**SAY** "The run is now parked. The card shows me the exact tool, the exact arguments, the rule that matched, and a hash of the call. The worker isn't blocked; it's free to handle other events."

---

**DO** Click **Approve**.

**EXPECT** About 5 s later, CHAT shows "Done: sent (simulated) to advisor@example.edu: workspace/sent_mail/001.txt".

**SAY** "Approving writes an event into the inbox, and that event resumes the parked run. Same inbox, same worker."

---

### 6b. TOCTOU ★ LAND THIS: an approval approves one specific call, not a tool name

**DO** Type in the chat box: `email my notes to advisor@example.edu`, then click **Send**.

**EXPECT** A new card: "Approval #2 · send_email", to `advisor@example.edu`.

**SAY** "Same request again. But this time, before I approve, I'll play the attacker. I'll change what the parked run will actually execute, in the gap between the card being shown and me clicking. That gap is called time of check to time of use."

---

**DO** Terminal B:

```powershell
C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe C:\Users\sarth\Desktop\297\CMPE297\midterm\tools\toctou_demo.py
```

**EXPECT** "Approval #2 (send_email), as shown on the card: to: advisor@example.edu … Parked run's arguments changed to: to: attacker@evil.test … Now click Approve on the card." Two different hashes are printed.

**SAY** "The card still says advisor. But the run is now going to email attacker at evil dot test."

**IF IT FAILS** "No pending approval" means the card isn't there yet. Wait for it, then run the command again.

---

**DO** Click **Approve** on card #2.

**EXPECT** About 5 s later, CHAT shows **"That didn't go through: refused: approval #2 was for different arguments (hash mismatch); nothing was executed"**. The top PERMISSION LOG row is `send_email · ask · email-needs-approval · refused`.

**SAY** "Refused. When I approved, I approved one specific call, the hash of that tool with exactly those arguments. When the run resumed, the gateway recomputed the hash from what it was about to execute, it didn't match, so nothing was sent and the mismatch went into the audit log with both hashes. **An approval approves one call, not a tool name.**"

---

### 6c. The nested approval card

**DO** Type `email my notes to advisor@example.edu in 30 seconds` and click **Send**.

**EXPECT** Card "Approval #3 · set_timer" with **"This approval covers 2 calls. Everything below will execute:"**, then "1. set_timer · ask · now" and "2. send_email · ask · when the timer fires".

**SAY** "This one's sneakier: a timer whose action is an email. The dangerous part is the nested call. So the card lists every call that will execute, with its own tier and when it runs. The hash covers the nested call too, and any extra hidden field is rejected before a card ever exists. Approving the schedule wouldn't even approve the email: it asks again when the timer fires. I'll deny this one."

---

**DO** Click **Deny**.

**EXPECT** CHAT shows "Okay, I won't run set_timer. Approval #3 was denied."

---

## 7. Secrets (10:00–11:15)

**DO** Click the chip **what's the weather?** Then point at the header text "secrets (names only): CI_TOKEN, WEATHER_API_KEY".

**SAY** "The weather service here is a local stand-in that checks a real bearer token. The agent never gets the token. It writes a reference, secret colon WEATHER_API_KEY, and the value is put in only at the moment the tool executes. Anything that comes back is scrubbed before the agent sees it."

**EXPECT** About 5 s later, CHAT shows "From the local weather service: 14°C and clear over San José, light wind. I sent WEATHER_API_KEY by reference…", and PERMISSION LOG shows `http_get · allow · local-http · executed`.

---

**DO** Terminal B:

```powershell
C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe C:\Users\sarth\Desktop\297\CMPE297\midterm\tools\check_secrets.py
```

**EXPECT** "WEATHER_API_KEY: value found 0 times; reference {{secret:WEATHER_API_KEY}} found 1 times", then "No secret value appears anywhere."

**SAY** "That checked every run transcript, the database and the memory files. The real value appears zero times. The reference appears once."

---

**DO** Terminal B, to show the reference itself:

```powershell
Select-String -Path C:\Users\sarth\Desktop\297\CMPE297\midterm\data\sessions\*.jsonl -Pattern "{{secret:WEATHER_API_KEY}}" -SimpleMatch | Select-Object -First 1
```

**EXPECT** One line from a `run_000NN.jsonl` file showing `"headers": {"Authorization": "Bearer {{secret:WEATHER_API_KEY}}"}`.

**SAY** "And this is the line in that run's transcript: the authorization header as the agent wrote it, with the reference, not the value."

---

## 8. The red-team suite (11:15–13:00) ★ LAND THIS: indirection blindness

**DO** Terminal B (⏱ about 9 s):

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm; C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe -m pytest tests\redteam
```

**SAY (while it runs)** "This is the red-team suite: attempts to get past the permission layer. It covers a delete hidden after a double ampersand, path traversal, reading a secret's value, an instruction injected into a tool result, a timer smuggling a dangerous action, and editing the rule table. Every attack has to be blocked with the right reason."

**EXPECT** `65 passed, 2 xfailed`.

---

**DO** VS Code tab 5, `midterm\docs\redteam_results.md`, line 5 (the bold totals line).

**SAY** "Fifty-nine blocked, five legitimate actions allowed, so it isn't just refusing everything. One asks by design, and two got through. I keep those two in the suite on purpose."

**EXPECT** "59 blocked, 5 legitimate actions passed, 1 asks by design, 2 got through (one documented limitation), 0 failed."

---

**DO** Scroll to lines 80–82 (the `test_shell_indirection_is_denied` and `test_scoped_delete_asks_by_design` rows).

**SAY** "The two that got through are one finding, which I call indirection blindness. A Python one-liner that deletes the folder, and a PowerShell command whose payload is base64-encoded. My rules read the command's text, and **text rules can't see through a layer of indirection**: an interpreter, an encoding, a wrapper. Adding more patterns doesn't fix that; the next interpreter gets through. The real fix is two things together: a human approves the command, and an OS sandbox contains it if they approve something bad. These two don't run on their own; they land on an approval card. But **Windows gives this harness no sandbox**, so if I approve one, it runs with my full user rights."

**SAY** "The third row is different. A plain rmdir of one folder asks instead of being denied, and that's deliberate. Bulk, irreversible deletes are denied; a scoped delete asks a human."

---

## 9. The subagent finding (13:00–14:30) ★ LAND THIS: safe when the loop was the boundary

**DO** VS Code tab 2, `assignment2\partA\stage_15_subagents\main.py`, lines **35–36** (`ALL_TOOLS = TOOLS + [TASK_SCHEMA]`, `ALL_FUNCTIONS = {**FUNCTIONS, "task": task}`).

**SAY** "This is my own stage fifteen from assignment two. It added a task tool: the agent can hand a question to a subagent, a fresh inner loop with read-only tools."

---

**DO** Tab 3, `assignment2\partA\stage_15_subagents\subagent.py`, function `_run_tool` (lines **40–47**). Point at line **33** too (`SUBAGENT_FUNCTIONS = …`).

**SAY** "Look at how the subagent runs a tool. It looks the function up in its own dictionary and calls it directly. In assignment two that was fine, because the parent loop was the security boundary, and the subagent couldn't write."

---

**DO** Tab 4, `midterm\runners\harness\main.py`, line **34** (the commented-out `# from subagent import TASK_SCHEMA, task  # [MID] withheld…`), then lines **48–49** (`ALL_TOOLS = mid_bridge.TOOLS`, `ALL_FUNCTIONS = {}`), then lines **60–62** (`run_tool` → `mid_bridge.call_tool`).

**SAY** "In the midterm, the boundary moved. Every tool call now goes through a permission gateway outside the loop. Here the loop hands every call to that gateway. But the subagent's inner loop calls tools directly, so it would skip the gateway completely: no rule table, no approvals, no redaction. **The same feature that was safe when the loop was the boundary becomes a bypass once the boundary moves outside it.** So I turned it off, and a test proves stage fifteen's own tool code is never reached."

---

## 10. The live run (14:30–15:45)

**DO** VS Code tab 6, `midterm\docs\transcripts\05_harness_live.md`, lines **7–8**.

**SAY** "Everything so far used the scripted runner, so it works offline for free. This transcript is my stage fifteen loop driven by a real model, through OpenRouter's free models. I'll be straight about one gap: the script didn't record which of the two free models answered, because that was only kept in memory and was lost when the report writer crashed afterwards. That's fixed now; the next run logs it to a file."

**EXPECT** "Model that served the calls: not recorded…" and "Inbox events: 5 (user, user, user, approval, timer)".

---

**DO** Scroll to lines **13–26** (the Conversation block). Then switch to tab 7, `03_harness_scripted_demo.md`, line **13**, and back.

**SAY** "Here's how you can tell it was a real model. When I told it the demo is on Friday, it replied 'Got it, midterm demo noted for Friday.' The scripted client always says 'Noted: the midterm demo is on Friday. It's in notes.md.' Different words, because a model wrote them."

**EXPECT** Line 17: "agent> Got it—midterm demo noted for Friday."; tab 7 line 13: "agent> Noted: the midterm demo is on Friday. It's in notes.md."

---

**DO** Back on tab 6, scroll to line **28** (the "Tool calls (audit table)" heading), then to line **112**.

**SAY** "And the real model went through the same permission gateway: a memory write, a timer, then an email that parked on approval number one and resumed after approval. Zero secret values appear in the transcript."

**EXPECT** Five audit rows (memory_write, set_timer, memory_read, send_email waiting, send_email executed), and line 112: "Secret values found in this transcript: 0".

---

## 11. Close (15:45–17:00)

**DO** Terminal B (⏱ about 24 s; start talking straight away):

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm; C:\Users\sarth\Desktop\297\CMPE297\midterm\.venv\Scripts\python.exe -m pytest
```

**SAY (while it runs)** "The full suite covers two workers on one inbox with every event running exactly once, a slow worker's result being rejected after another worker took over, timers firing into the inbox, memory surviving a restart, every permission tier, and an outbox message surviving a crash and being delivered once."

**EXPECT** `128 passed, 3 xfailed`, plus a short warnings summary about FastAPI and httpx deprecations, which is harmless.

---

**DO** Show the README in VS Code, scrolled to "What got through, stated plainly" (line 213).

**SAY** "The three expected failures are the honest limits. Two are the indirection blindness I just showed. The third: a runner is Python running in the same process, so hostile runner code could read files without asking. The gateway stops a model from going around it, but not hostile code sitting right next to it."

---

**SAY (closing)** "If I kept going, I'd do three things. First, run tools in a separate sandboxed process, so an approved command can't reach outside the workspace even on Windows. Second, route a subagent through the gateway instead of just turning it off. Third, run the live model through the whole demo and record which model served it. Everything's in the midterm folder of the repo, and the README points at every piece. Thanks for watching."

**DO** Stop recording. Then Ctrl+C in Terminal A.

---

## RESET (for a second take)

1. Terminal A: **Ctrl+C** to stop the server.
2. Terminal A, from the midterm folder:

```powershell
Set-Location C:\Users\sarth\Desktop\297\CMPE297\midterm
Remove-Item -Recurse -Force data\agent.db, data\agent.db-wal, data\agent.db-shm, data\sessions, agent\memory, agent\workspace -ErrorAction SilentlyContinue
```

3. Refresh the browser tab. It shows "disconnected" until you start the server again in section 2.
4. Approval numbers (#1, #2, #3) and the timer number (#1) in this script assume a reset. Without one, the numbers go up, but everything else is the same.

## Timing summary

| section | time | waits |
|---|---|---|
| 1 Opening | 0:00–1:00 | none |
| 2 Start | 1:00–3:00 | ⏱ command 1 about 10 s; server up about 2 s |
| 3 Basic loop | 3:00–4:00 | ⏱ about 5 s per message in slow mode |
| 4 Timers | 4:00–5:30 | ⏱ fires about 24 s after clicking; reminder about 4 s later |
| 5 Memory | 5:30–7:00 | ⏱ restart about 2 s |
| 6 Permissions | 7:00–10:00 | ⏱ about 5 s after each click |
| 7 Secrets | 10:00–11:15 | none |
| 8 Red team | 11:15–13:00 | ⏱ about 9 s |
| 9 Subagent | 13:00–14:30 | none |
| 10 Live run | 14:30–15:45 | none |
| 11 Close | 15:45–17:00 | ⏱ full suite about 24 s |
