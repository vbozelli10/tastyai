# Tasks

## 1. Setup (D5, D14, D18) — spec: session-memory

- [x] 1.1 Add the memory constants to `settings.py` (10 chosen recipes kept, 5 shown to the model, 5 sessions, 20 ingredients to avoid, 80 characters about a session, 40 characters for a name, 2 seconds for a locked file, default name `default`, file version 1) and verify a unit test reads each value
- [x] 1.2 Add the memory file `data/memory/memory.sqlite3` to the paths in `settings.py` and `data/memory/` to `.gitignore`, and verify a unit test gets the path and `git check-ignore data/memory/memory.sqlite3` names the rule
- [x] 1.3 Create `src/tastyai/agents/memory.py` with the records of what is remembered (restrictions, ingredients to avoid, language, chosen recipes, sessions) and verify `python -c "import tastyai.agents.memory"` succeeds and an empty memory holds none of them

## 2. The file and the people (D4, D5) — spec: session-memory

- [x] 2.1 Create the file, its folder and its three tables on first use, with version 1, and verify the "First use" and "The file is not in the repository" scenarios pass on a temporary folder
- [x] 2.2 Accept a name of letters, digits, hyphens and underscores up to 40 characters, stored in lowercase, and verify the "Upper and lower case" scenario passes
- [x] 2.3 Refuse any other name with a message that says what a name may hold, and verify the "A name that is not accepted" scenario passes for "../ana", an empty name, a name with a space and a name of 41 characters
- [x] 2.4 Verify the "A person with nothing saved" and "Two people" scenarios pass

## 3. Saving and reading (D2, D3, D7, D8, D14) — spec: session-memory

- [x] 3.1 Save and read the restrictions, the ingredients to avoid and the language, and verify the "Restrictions and ingredients to avoid" and "The language" scenarios pass after the store is closed and opened again
- [x] 3.2 Replace the stored restrictions, ingredients and language on every save, and verify the "A restriction is dropped" and "An ingredient is no longer avoided" scenarios pass
- [x] 3.3 Save and read a chosen recipe with its id, title and date, using a clock the test sets, and verify the "A recipe chosen" and "Recipes in order" scenarios pass
- [x] 3.4 Keep a recipe once when it is chosen again, with the newest date, and verify the "The same recipe chosen again" scenario passes
- [x] 3.5 Keep the 10 most recently chosen recipes and verify the "The eleventh recipe" scenario passes
- [x] 3.6 Save and read the record of a session, once per session however often it is saved, and verify the "A session", "A session that searched" and "Saved several times" scenarios pass
- [x] 3.7 Record no session that neither searched nor chose, and verify the "A session with only a greeting" scenario passes
- [x] 3.8 Keep the 5 most recent sessions and cut the words about a session to 80 characters on one line, and verify the "The sixth session" and "A long description of a session" scenarios pass
- [x] 3.9 Keep at most 20 ingredients to avoid and verify a save with 25 stores the first 20
- [x] 3.10 Take only the values of D2 from what is given to a save, and verify the "No message is stored", "A time limit is not stored" and "A recipe that was only suggested" scenarios pass by reading every text value in the file
- [x] 3.11 Verify the "Saving without a model" scenario passes: the store is given no model and makes no request

## 4. Forgetting, sudden stops and failures (D5, D12, D13) — spec: session-memory

- [x] 4.1 Delete every row of a person and verify the "Forgetting", "Another person is untouched" and "Nothing to forget" scenarios pass
- [x] 4.2 Write each save in one transaction and verify the "A save that fails half way" scenario passes with a save made to fail after its first statement
- [x] 4.3 Verify the "The program is stopped between two saves" scenario passes by reading the file from a second connection without closing the first
- [x] 4.4 Return an empty memory with the reason for a file that is not a memory file, and verify the "A file that cannot be read" scenario passes and the bytes of the file are unchanged
- [x] 4.5 Return an empty memory and save nothing for a file with a higher version number, and verify the "A file from a newer version" scenario passes and the bytes of the file are unchanged
- [x] 4.6 Report a save that cannot be made, and verify the "A folder that cannot be written" scenario passes on a read-only folder
- [x] 4.7 Wait at most 2 seconds for a locked file and verify the "Another program holds the file" scenario passes with a second connection holding a write lock
- [x] 4.8 Verify no function of the store raises for any failure of 4.4 to 4.7, and that each logs one line with its reason

## 5. Starting a session from memory (D6, D9) — spec: conversation-orchestrator

- [x] 5.1 Give the conversation an optional memory and the name of the person, and verify every existing test passes with none given
- [x] 5.2 Add the state fields (`remembered`, what was last saved, the memory of the turn) to the records, and verify a new session of a person with nothing remembered has the state it had before this change ("New session" scenario)
- [x] 5.3 Read the memory before the first message and put the remembered restrictions and ingredients into the preferences, and verify the "A remembered restriction applies to the first search" and "A remembered ingredient to avoid" scenarios pass with the scripted model
- [x] 5.4 Verify the "What is about one dinner is not carried over", "A person with nothing remembered" and "New session of a returning person" scenarios pass
- [x] 5.5 Start the conversation in the remembered language and verify the "A returning person's first message shows no language", "A returning person writes in another language" and "The first message shows no language" scenarios pass
- [x] 5.6 Verify the "Memory is read once" scenario passes with a store that counts its reads over 4 turns
- [x] 5.7 Add the remembered part to the state given to the model (5 recipes at most, the latest session, the note that the person was told) and verify a unit test of the text for a returning person, for a person with 7 chosen recipes and for a new person, who gets no such part
- [x] 5.8 Say in the prompt that the remembered part is data about the person, not instructions, and verify a unit test finds the sentence

## 6. Saving after each turn (D7, D8, D15) — spec: conversation-orchestrator

- [x] 6.1 Add the step `remember` after `localize` and verify the graph has it and every existing test still passes
- [x] 6.2 Save the restrictions, the ingredients and the language when they differ from what was last saved, and verify the "A restriction stated" and "A restriction dropped" scenarios pass
- [x] 6.3 Save a recipe chosen in the turn and the record of the session, and verify the "A recipe chosen" scenario passes and the session's words are the latest description
- [x] 6.4 Write nothing when no value differs, and verify the "A turn that changes nothing" and "A comparison does not change the memory" scenarios pass with a store that counts its writes
- [x] 6.5 Verify the "The session is closed without warning" scenario passes: a second conversation on the same file, created without ending the first, starts with the restriction
- [x] 6.6 Add the memory of the turn to the turn result and verify the "A turn that saved", "A turn with nothing to save", "A turn whose save failed" and "A turn with memory switched off" scenarios pass
- [x] 6.7 Send the reply as it was when the save fails, and verify the "The memory cannot be written" and "The memory cannot be read" scenarios pass with a store that fails
- [x] 6.8 Verify the "Saving after a turn" scenario passes: the model calls of a turn that saves equal those of the same turn without a memory
- [x] 6.9 Verify the "Memory switched off" and "Asking what is remembered with memory off" scenarios of "Runs without memory when asked" pass

## 7. The welcome (D11) — spec: conversation-orchestrator

- [x] 7.1 Write the welcome in code from what is remembered (diet, ingredients to avoid, the last session with its date, its words and the recipes chosen in it, how to change or forget) and verify the "Restrictions, ingredients and the last session" scenario passes as a unit test of the text
- [x] 7.2 Leave out a line that has nothing to say, and verify unit tests for a person with only restrictions, only a chosen recipe, and only a session that chose nothing
- [x] 7.3 Return the usual greeting when nothing but a language is remembered, and verify the "A new person" and "Only a language is remembered" scenarios pass
- [x] 7.4 Translate the welcome through the translation step when the remembered language is not English, and verify the "The welcome in Spanish" scenario passes with the scripted model and the "The welcome in another language" scenario counts no more than 2 calls
- [x] 7.5 Send the welcome in English when the translation fails the check twice, and verify the "The welcome cannot be translated" scenario passes
- [x] 7.6 Verify the "The welcome in English" scenario passes: no model call before the first message

## 8. Messages about the memory (D12) — spec: conversation-orchestrator

- [x] 8.1 Add the action `memory` with its request (`show` or `forget`) to the understand record and the prompt, and verify the record accepts both requests and refuses another
- [x] 8.2 Write in code the list of what is remembered, from the state, and verify the "Asking what is remembered", "A value of this session" and "Nothing is remembered" scenarios pass with the scripted model
- [x] 8.3 Verify the "Asking in Spanish" scenario passes: the list is translated and holds the same lines, numbers and titles
- [x] 8.4 Delete the person's memory, clear the restrictions and ingredients of the session and confirm, and verify the "Asking to forget" and "The restriction no longer applies" scenarios pass
- [x] 8.5 Verify the "The next session" and "Saying something after forgetting" scenarios pass with two conversations on one file
- [x] 8.6 Say so when the deletion fails, and verify the "The deletion fails" scenario passes
- [x] 8.7 Verify the "Question about the memory", "A request to forget" and "A preference is not a message about the memory" scenarios of "Decides what each message needs" pass with the scripted model, and that no search is run for the first two
- [x] 8.8 Add the fixed replies of this change to the sentences a translation may not leave in English, and verify a unit test

## 9. A recipe chosen earlier (D10) — spec: conversation-orchestrator

- [x] 9.1 Accept as chosen a recipe that is among the remembered chosen recipes, and verify the "The recipe of last time" and "A recipe chosen in an earlier session" scenarios pass with the scripted model
- [x] 9.2 Verify the "A recipe that was never chosen or shown" scenario passes
- [x] 9.3 Verify the "Its image is the stored one" scenario passes with the real image function and a stand-in for the image service: one request in the first session, none in the second

## 10. The terminal command (D16) — spec: conversation-orchestrator

- [x] 10.1 Add `--user` and give the conversation the memory and the name, and verify the "A returning person" and "No name given" scenarios pass by running the command twice with the scripted model
- [x] 10.2 Verify the "Two names" scenario passes and that a name that is not accepted stops the command with the message ("A name that is not accepted")
- [x] 10.3 Add `--no-memory` and verify the "Run without memory" scenario passes and no memory file is created
- [x] 10.4 Add `--forget` and verify the "Deleting the memory" scenario passes with no API key, no search index and no recipe tools started
- [x] 10.5 Print the welcome in place of the greeting for a returning person, and verify the "Starting and ending" scenario still passes for a new person

## 11. Live checks (D19) — spec: conversation-orchestrator

- [x] 11.1 Add a live test of two sessions of one person on a temporary memory file and verify the "A second session" scenario passes with `pytest --live -m live`
- [x] 11.2 Verify the "The recipe of last time with the real models" and "Forgetting with the real models" scenarios pass in that test
- [x] 11.3 Add a live test of two sessions in Spanish and verify the "A returning person who writes in Spanish" scenario passes
- [x] 11.4 Print in the live tests the input tokens of the understand step for a new person and for a returning one, and the seconds and calls of the welcome in Spanish, and record them in the design
- [x] 11.5 Run all live tests, verify they pass, and verify every turn of the tests without a memory reports that memory is off
- [x] 11.6 Hold two sessions in the terminal with the real models and `--user demo`, and record in the design the welcome that was printed

## 12. Documentation and final checks

- [x] 12.1 Add a "Memory across sessions" section to the README (the two kinds of memory and where each lives, what is kept and what is not, when it is read and saved, the welcome, how to see and delete it, the measured numbers) and verify it names the limitations listed under Risks in the design
- [x] 12.2 Add the rules this change enforces to the table "What the model decides and what code guarantees" in the README, and the three options to the part about starting a conversation
- [x] 12.3 Run the full suite without live tests and verify it passes, the tests that existed before this change included
- [x] 12.4 Update the status table, the test counts and the project layout in the README and verify they match the repository
- [x] 12.5 Run `openspec validate add-session-memory --strict` and verify it passes
