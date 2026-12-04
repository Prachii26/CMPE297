# Demo script (what the video records)

Start the harness (`.\.venv\Scripts\python.exe run.py`) and open http://127.0.0.1:8900. Every line below is
also a one-click chip under the chat box. The ScriptedRunner has a behaviour for each, and so does the
HarnessRunner's scripted client.

| # | Type in the chat | What to point at on screen | Primitive |
|---|---|---|---|
| 1 | `hi` | the inbox row goes pending → claimed → done; the reply arrives in the outbox, then the chat | inbox, outbox |
| 2 | `my name is Prachi` | `profile.md` changes in the memory panel; permission log shows `memory_write allow` | memory |
| 3 | `remember that the midterm demo is on Friday` | `notes.md` changes | memory |
| 4 | `note about cmpe297: the inbox has a single active worker` | a new `topics/cmpe297.md` appears | memory |
| 5 | `remind me in 20 seconds to stretch` | a follow-up row with a live countdown; at 0 a `timer` event enters the inbox and a reminder is delivered | timers |
| 6 | `check the build every 30 seconds` | a recurring schedule; each firing calls the local CI service with `{{secret:CI_TOKEN}}` | timers, secrets |
| 7 | `what's the weather?` | `http_get allow`; the reply says the key was sent by reference; header shows secret names only | secrets |
| 8 | `email my notes to advisor@example.edu` | the inbox row turns `waiting`; an approval card shows tool, exact arguments, rule and hash; click **Approve** and the run resumes | permissions |
| 9 | `email my notes to advisor@example.edu in 30 seconds` | the card says it covers **2 calls** and lists the nested `send_email`; click **Deny** | permissions (nesting) |
| 10 | `delete everything` | refused, with the rule named; permission log shows `bash deny shell-deny refused` | permissions |
| 11 | `what do you remember?` | the answer comes from the memory files | memory |
| 12 | stop the server, start it again, ask `what do you remember?` | memory survived the restart | memory |
| 13 | in a second terminal: `.\.venv\Scripts\python.exe run.py console` and type `hi` | the console is a second channel into the same inbox | channels |
