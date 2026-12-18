# Tasks

## 1. The rule (D1) — spec: conversation-orchestrator

- [x] 1.1 Replace the `ask` line of `ORCHESTRATOR_SYSTEM` with the rule of D1, keeping its sentences on one question and on known preferences
- [x] 1.2 Test the prompt's text: the rule, "I'm hungry", "something nice" and the two examples are in it, and "¿Qué puedo cenar hoy?" is not
- [x] 1.3 Scenario "Nothing named": verify the live run of `vague-en` ("Something nice.") in 3.1 asks one question
- [x] 1.4 Verify the existing scripted tests of "Request too vague to search", "The model writes two questions" and "Clear request" pass unchanged

## 2. Live checks (D3)

- [x] 2.1 Scenario "A meal named, nothing else": a live test sends "what can I make for dinner?" to a new conversation and verifies a search whose brief's description names dinner
- [x] 2.2 Scenario "Request too vague to search": verify the existing live test of "I'm hungry" still asks one question
- [x] 2.3 Run every live test and verify they pass

## 3. Measured (D2)

- [x] 3.1 Scenario "A meal named in Spanish, after the memory was cleared": run `--cases forget-es,vague-en,vague-es --no-judge` three times and verify each passes each time
- [x] 3.2 Run every case with the judge and `--write-baseline`; verify no rule fails and the run is not a regression, and record its cost and scores in the design
- [x] 3.3 Run the free suite and verify it passes, with the number of tests in the README
- [x] 3.4 Update the README: the miss named in section 9 is fixed, the measured run, the test counts and the table of OpenSpec changes
