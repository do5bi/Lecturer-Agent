# Demo script

This script runs a two-part demo for NET302 with fictional accounts only. Each part uses its own local database under `.local/demo/`:

| Part | Database | What it shows |
| --- | --- | --- |
| 1. Class story | `.local/demo/story/story.sqlite3` | Labelled **SYNTHETIC** evidence replayed at Week 3, 7 and 12. The lecturer approves an intervention and sees its impact. |
| 2. Live student demo | `.local/demo/live/live.sqlite3` | A clean course with no evidence. A student chats with the personal agent, answers a check question, and the lecturer sees the graded answer. |

`prepare-demo.ps1` builds both databases. Both also contain an original fictional lesson, **Subnet masks: a short lesson**, and a published **Subnet masks mission** for NET302 (`python -m app.demo_content`). The lesson is shared with students and approved for the Personal Agent, so the agent can cite it. The mission is due 14 days after the build. The script never touches `.local/data` or `.env`.

## Accounts

| Role | Email | Password |
| --- | --- | --- |
| Lecturer | `lecturer@example.test` | The lecturer password you chose when building |
| Student | `maya.chen@example.test` | The student password you chose when building |
| Student | `idris.rahman@example.test` | Same student password |
| Student | `sofia.reyes@example.test` | Same student password |

All accounts and records are fictional. Keep the passwords out of Git.

## Before the demo (once)

1. Complete the README setup, so `backend/.venv` and `frontend/node_modules` exist.
2. Start the Ollama app. Check that `qwen3:4b` is installed by running `ollama list`.
3. Stop any app that is already running on ports 8000 and 5173.
4. From the repository root in PowerShell, build both databases. The script asks for the two passwords, or reads `LECTURER_AGENT_DEV_PASSWORD` and `LECTURER_AGENT_STUDENT_DEMO_PASSWORD`. It stops when the databases already exist. Add `-Force` to delete and rebuild them.

```powershell
.\prepare-demo.ps1
```

For each database the output includes `Lesson "Subnet masks: a short lesson": added. Mission "Subnet masks mission": published.` It ends with `Loaded 65 SYNTHETIC evidence rows for 3 fictional students.` for the story database and `Concept graph ready. No evidence loaded.` for the live database.

## Part 1: the class story (synthetic)

```powershell
.\prepare-demo.ps1 -Start story
```

1. Open `http://127.0.0.1:5173` and sign in as the lecturer.
2. Open **Learning Analytics** in the sidebar. The page shows the **Synthetic demo data** badge.
3. Select **Week 3**:
   - Subnet masks is weak (49%).
   - Two students need support.
   - The common error is "Prefix to mask conversion".
4. Select **Week 7**:
   - Subnetting is also weak (42%).
   - The first suggestion is "Subnetting difficulty likely traces back to Subnet masks".
5. Approve that suggestion.
6. Select **Week 12**:
   - Three students are on track and none need support.
   - The impact of the intervention goes from 24% to 76% (normalized gain 0.68), with the small-sample caveat.

To stop the app, end the `python.exe` and `node.exe` processes whose IDs `start-dev.ps1` printed, or close their windows.

## Part 2: the live student demo (real local model)

```powershell
.\prepare-demo.ps1 -Start live
```

This starts the app with `LECTURER_AGENT_AI_PROVIDER=ollama`, 8 threads and a 30-minute keep-alive, for this run only. It warns you if Ollama is not answering.

**Warm-up:** the first reply also loads the model. In one test it took 41 seconds. Send one message before the audience arrives, then delete that conversation.

### Each student (Maya, then Idris)

1. Sign in as the student. Open **My courses**, then NET302, then **Personal Agent**.
2. Select **Activate personal agent**.
3. Open **Memory and privacy**, turn on **Use approved summaries for course analytics**, and save.
4. Go back to **Personal Agent**. Choose **Week 4 · Subnet Masks**, then **New conversation**.
5. Send the first sentence as Maya and the second as Idris. They make the same mistake in different words. After the warm-up, a reply took 12 to 36 seconds on this laptop.

```text
I think a /27 mask is 255.255.255.27. Is that right?
```

```text
For a /28 network I would write the mask as 255.255.255.28, correct?
```

6. The reply corrects the mask: 255.255.255.224 for Maya and 255.255.255.240 for Idris. Below it, **Let's check this with a quick question** asks about a *different* mask, because the reply already gave the answer.
7. Choose a wrong answer, `/22` for Maya and `255.255.255.27` for Idris, and select **Check my answer**. The card shows the correct answer, `/21` or `255.255.255.224`, and "Your answer was saved to your learning record."
8. Optional, for Maya: in the same conversation, send the follow-up below. The next check question avoids both /27 and /26, and asks for the /28 mask.

```text
So a /26 mask would be 255.255.255.26, right?
```

### Missions and the lesson (Maya)

1. Open **Learn**. Under **Shared materials**, the lesson **Subnet masks: a short lesson** is listed.
2. Open **Missions**, then **Subnet masks mission**. Select **Start mission**, write a short answer, and select **Submit response**. The mission shows **Completed**.
3. In **Personal Agent**, in a new Week 4 conversation, send:

```text
According to the lesson, how do I find the block size for a subnet mask?
```

The reply uses the lesson: "subtract the last non-zero mask octet from 256 … 256 - 224 = 32". It links the source **Subnet masks: a short lesson · Paragraph 4**. Open the link to show the cited paragraph.

### The lecturer

1. Sign in as the lecturer and open **Learning Analytics**.
2. There is no synthetic badge. Under **Common errors** the page shows "Prefix to mask conversion in Subnet masks: 2 students".
3. Open **Learning Missions**, then **Subnet masks mission**. **Student progress** shows each student's status, for example "1 of 3 completed". It shows the status only, never the student's written response.
4. Optional: open **Learning Materials**, then edit the lesson. Point out the two separate checkboxes. **Share with active students in this course** controls student access. **Let the student Personal Agent read and cite this material** is a separate approval, and it is off by default.
5. Point out the privacy boundary:
   - The lecturer sees counts only. There is no chat text, no names and no student IDs.
   - Groups smaller than 2 are hidden, which is why two students take part.
   - Concepts stay "Not assessed" until a student has 2 attempts. For mastery bars, let the students also take a quiz under **Practice**.

To run the live demo again from a clean state, stop the app and rebuild: `.\prepare-demo.ps1 -Force`.

## Tested sentences

Each sentence was sent in a new conversation on 2026-12-22. Ollama results came from the browser, with `qwen3:4b` on CPU and 8 threads. Mock results came from the API with the labelled demo provider.

| Sentence | Tested with | Reply | Check question |
| --- | --- | --- | --- |
| According to the lesson, how do I find the block size for a subnet mask? | Ollama, 25 to 28 s | "To find the block size for a subnet mask, subtract the last non-zero mask octet from 256. For example, for 255.255.255.224, the block size is 256 - 224 = 32. …" Cites the lesson, Paragraph 4. | None |
| I think a /27 mask is 255.255.255.27. Is that right? | Ollama, 12 to 41 s | "No, that's incorrect. The /27 subnet mask is 255.255.255.224 (not 255.255.255.27). The mask 255.255.255.27 is invalid because its one bits are not contiguous." | Which prefix length matches the mask 255.255.248.0? |
| For a /28 network I would write the mask as 255.255.255.28, correct? | Ollama, 36 s | "No, the mask for /28 is 255.255.255.240, not 255.255.255.28. …" Cites the lesson. | What is the dotted-decimal subnet mask for a /27 prefix? |
| So a /26 mask would be 255.255.255.26, right? (follow-up in the same conversation) | Ollama, 18 s | "No, that's incorrect. The /26 subnet mask is 255.255.255.192 (not 255.255.255.26). …" | What is the dotted-decimal subnet mask for a /28 prefix? |
| A /27 subnet has 32 usable hosts. | Mock | Computed facts | What is the longest prefix that still gives 50 usable host addresses? |
| A /24 network has 24 hosts. | Mock | Computed facts | How many usable host addresses are in a traditional IPv4 /27 subnet? |
| The network address of 192.168.1.130/25 is 192.168.1.130. | Mock | Computed facts | Which address identifies the network containing 192.0.2.39/27? |
| The broadcast address of 10.0.0.0/24 is 10.0.0.0. | Mock | Computed facts | What is the broadcast address for 192.0.2.32/27? |
| 10110010 in decimal is 77. | Mock | Demo reply | Which binary octet equals 200? |
| Is 172.32.4.9 a private address? | Mock | Demo reply | Which address is in an RFC 1918 private range? |
| A /27 mask is 255.255.255.224. | Mock | Computed facts | None, because the statement is correct |
| Can you explain subnetting? | Mock | Demo reply | None, because it is a neutral question |

A check question appears only when the classifier is confident. It skips any question the student has already answered, and any question whose answer, prefix or address already appeared in the conversation. When no such question is left, no check appears. Neither the chat text nor the suspicion is stored as evidence. Only the graded answer is stored. See [Student agent](student-agent.md).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Development port(s) already in use: 5173, 8000` | Another app is running. Stop it first. |
| The reply says "The tutor model is unavailable right now" | Ollama is not running. Start the Ollama app. The student still gets the computed answer and the check question. |
| `... already exists. Rerun with -Force` | The demo databases exist. Use `-Force` to rebuild both. |
| The lecturer sees no common error | Fewer than 2 students shared analytics and answered a check question. |
