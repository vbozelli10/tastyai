## ADDED Requirements

### Requirement: Reports what each turn used
For every turn the orchestrator SHALL report what the turn used: the number
of model calls of every kind (its own, the search agent's and the
translation's), the input tokens, the output tokens, the cost in US dollars,
the number of tool calls, the number of image requests and the seconds from
the message to the reply. It SHALL report this with tracing on and with
tracing off.

#### Scenario: A direct answer and its usage
- **WHEN** the person writes "hello" and the orchestrator answers with one model call
- **THEN** the turn reports one model call with its input and output tokens, no tool call and no image request

#### Scenario: A search turn and its usage
- **WHEN** a search turn makes two model calls of the orchestrator and three of the search agent, and the search agent calls the tools twice
- **THEN** the turn reports five model calls
- **AND** it reports the tool calls of the search agent

#### Scenario: A turn in Spanish and its usage
- **WHEN** a reply that code wrote is translated with one model call
- **THEN** the model calls the turn reports include that call

#### Scenario: A turn with an image and its usage
- **WHEN** a recipe is chosen and its image is generated with one request that costs 0.008 dollars
- **THEN** the turn reports one image request
- **AND** its cost includes the 0.008 dollars

#### Scenario: A cost that is not known
- **WHEN** the answer of one model call of a turn reports no cost
- **THEN** the turn reports the cost of the other calls and that the cost is incomplete

#### Scenario: Usage with tracing off
- **WHEN** a conversation runs with tracing off
- **THEN** every turn still reports what it used

### Requirement: Reports the trace of each turn
For every turn the orchestrator SHALL report whether the turn was traced.
For a traced turn it SHALL report the id of the trace. For a turn that was
not traced it SHALL report that tracing is off, or that it failed, with the
reason.

#### Scenario: A traced turn
- **WHEN** a turn is traced
- **THEN** the turn reports the id of its trace

#### Scenario: Two traced turns
- **WHEN** two turns of one session are traced
- **THEN** they report two different trace ids

#### Scenario: A turn with tracing off
- **WHEN** a conversation runs with tracing off because no keys are set
- **THEN** every turn reports that tracing is off and that reason

#### Scenario: A turn whose recording failed
- **WHEN** recording raises an error during a turn
- **THEN** the turn reports that tracing failed
- **AND** the reply is the one sent without tracing

### Requirement: Runs without tracing when asked
A conversation SHALL be able to run with tracing switched off. It SHALL then
send nothing to the tracing service, and its replies SHALL be the ones a
traced conversation gives.

#### Scenario: Tracing switched off
- **WHEN** a conversation runs with tracing switched off and the person asks for a dinner and chooses a recipe
- **THEN** nothing is sent to the tracing service
- **AND** every turn reports that tracing is off

#### Scenario: A conversation that is given no tracing
- **WHEN** a conversation is created without anything to trace with
- **THEN** it runs as before this change and every turn reports that tracing is off

### Requirement: The terminal command traces the session
The terminal command SHALL trace the session when the keys of the tracing
service are set, and say so with the session id before the first message.
When the keys are set and cannot be used, it SHALL say once why tracing is
off and go on. With no key set it SHALL print nothing about tracing. It
SHALL be able to run with tracing switched off.

#### Scenario: Keys set
- **WHEN** the command is run with both keys set and the service accepts them
- **THEN** it prints a line that says the session is traced, with the session id
- **AND** each turn is sent to the tracing service

#### Scenario: No keys
- **WHEN** the command is run with no key of the tracing service set
- **THEN** it prints no line about tracing
- **AND** the conversation is held as before this change

#### Scenario: Keys that the service refuses
- **WHEN** the command is run with keys the service refuses
- **THEN** it prints one line that says tracing is off because the keys were refused
- **AND** the person can hold the conversation

#### Scenario: Only one key
- **WHEN** the command is run with the public key set and the secret key missing
- **THEN** it prints one line that names the variable to set

#### Scenario: Run without tracing
- **WHEN** the command is run with both keys set and the option to switch tracing off
- **THEN** nothing is sent to the tracing service
- **AND** it prints no line about tracing

#### Scenario: Ending a traced session
- **WHEN** the person types "exit" right after a reply in a traced session
- **THEN** the trace of that reply has been sent when the command ends

### Requirement: The terminal command can print what each turn used
When asked to, the terminal command SHALL print after each reply one line
with what the turn used: the seconds, the model calls, the input and output
tokens, the cost and the tool calls. When the conversation ends it SHALL
print the totals of the session. Without the option it SHALL print neither.

#### Scenario: Usage after a reply
- **WHEN** the command is run with the option to print usage and the person sends a message
- **THEN** the command prints the reply and then one line with the seconds, the model calls, the tokens and the cost of that turn

#### Scenario: Totals of the session
- **WHEN** the command is run with the option to print usage and the person sends three messages and exits
- **THEN** the command prints one line with the totals of the three turns before it ends

#### Scenario: An incomplete cost
- **WHEN** the cost of a turn is incomplete
- **THEN** its line gives the known cost and says that it is a minimum

#### Scenario: Without the option
- **WHEN** the command is run without the option to print usage
- **THEN** it prints no line about usage
