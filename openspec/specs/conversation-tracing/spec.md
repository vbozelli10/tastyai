# conversation-tracing Specification

## Purpose

Defines the record of what the assistant did for each message: what a trace
holds, where its tokens and cost come from, how traces are grouped by session
and person, when they are sent to the tracing service, what is never
recorded, and what happens when the service cannot be used.

## Requirements

### Requirement: Records each turn as one trace
For each message from the person the system SHALL record one trace. The
trace SHALL hold the message, the reply that was sent, and every step, model
call, tool call and image request made for that message. A turn that ends in
a failure reply SHALL be recorded like any other.

#### Scenario: One message
- **WHEN** the person sends one message and gets a reply
- **THEN** one trace is recorded
- **AND** it holds that message and that reply

#### Scenario: Four messages
- **WHEN** the person sends four messages in one session
- **THEN** four traces are recorded, one for each message

#### Scenario: A turn that fails
- **WHEN** the model cannot be reached and the reply says that something went wrong
- **THEN** a trace is recorded with that reply
- **AND** it holds the model calls that failed

### Requirement: Groups the traces of a session
Every trace of one session SHALL carry the same session id, and traces of
different sessions SHALL carry different ones. When the conversation has a
memory, each trace SHALL also carry the name of the person. When it has
none, a trace SHALL carry no name.

#### Scenario: Traces of one session
- **WHEN** the person sends three messages in one session
- **THEN** the three traces carry the same session id

#### Scenario: Two sessions
- **WHEN** two sessions are held
- **THEN** the traces of the first carry another session id than those of the second

#### Scenario: A named person
- **WHEN** the person "ana" has a conversation with a memory
- **THEN** each trace carries the name "ana"

#### Scenario: A conversation without a memory
- **WHEN** a conversation runs with memory switched off
- **THEN** no trace carries a name

### Requirement: Shows the steps of a turn
Each step of the turn that ran SHALL be recorded in the trace under the
turn, with the name of the step, when it started and how long it took. A
step that did not run SHALL NOT be recorded. What a step called SHALL be
recorded under that step.

#### Scenario: A direct answer
- **WHEN** the person writes "hello" and the orchestrator answers directly
- **THEN** the trace holds the steps understand, respond, localize and remember
- **AND** it holds no step search, present, compare, memory or illustrate

#### Scenario: A search
- **WHEN** the person asks for a low-carb Italian dinner
- **THEN** the trace holds the steps understand, search, localize and remember
- **AND** the run of the search agent is recorded under the step search

#### Scenario: A chosen recipe
- **WHEN** the person chooses a recipe and images are on
- **THEN** the trace holds the steps understand, present, localize, illustrate and remember

#### Scenario: A comparison
- **WHEN** the person asks how the first option compares to the second
- **THEN** the trace holds the step compare
- **AND** the call of the compare tool is recorded under it

### Requirement: Records every model call
Each model call SHALL be recorded with a name that says what it was for, the
model, the messages sent, the answer, the input tokens, the output tokens,
the cost and the time it took. Every attempt SHALL be recorded, also one
that failed or whose output was not valid.

#### Scenario: One call
- **WHEN** the understand step makes one model call that reports 3,900 input tokens and 120 output tokens
- **THEN** the trace holds one model call under the step understand with those two numbers and the name of the model

#### Scenario: A call that is tried again
- **WHEN** a model call fails and its second attempt succeeds
- **THEN** the trace holds two model calls
- **AND** the first is marked as failed with the error

#### Scenario: Output that was not valid
- **WHEN** the structured output of a model call does not match its record and the call is made again
- **THEN** the trace holds both calls, each with its tokens

#### Scenario: A translation
- **WHEN** a reply that code wrote is translated into Spanish with one model call
- **THEN** the trace holds that call under the step localize

### Requirement: Tokens and cost are the ones the model service reports
The tokens and the cost of a call SHALL be the ones the model service
reports in its answer, the cost in US dollars. The system SHALL NOT work out
a cost from a list of prices. When an answer reports no cost, the cost of
that call SHALL be recorded as unknown, and every total that includes it
SHALL be marked as incomplete.

#### Scenario: A reported cost
- **WHEN** the answer of a model call reports a cost of 0.00042 dollars
- **THEN** that call is recorded with a cost of 0.00042 dollars

#### Scenario: No cost reported
- **WHEN** the answer of one of three model calls of a turn reports no cost
- **THEN** that call is recorded with an unknown cost
- **AND** the cost of the turn is the sum of the other two and is marked as incomplete

#### Scenario: A call with no answer
- **WHEN** a model call fails before any answer arrives
- **THEN** it is recorded with no tokens and no cost
- **AND** it is counted as a model call

### Requirement: Records the run of the search agent
A run of the search agent SHALL be recorded as one unit that holds the brief
it was given and the result it returned. Its model calls and its tool calls
SHALL be recorded under it, in the order they were made.

#### Scenario: Two searches and a submit
- **WHEN** the search agent searches twice and then submits
- **THEN** its run holds three model calls and two tool calls of the search tool, in the order model, tool, model, tool, model
- **AND** the tool calls that checked the submitted recipes follow them

#### Scenario: A run that fails
- **WHEN** the recipe tools cannot be reached during a run
- **THEN** the run is recorded with the outcome failed

#### Scenario: The step limit
- **WHEN** the search agent reaches its step limit
- **THEN** the run holds one model call for each step it took

### Requirement: Records every tool call
Each call of a recipe tool SHALL be recorded with the name of the tool, its
arguments, its result, whether it succeeded, and the time it took. This
SHALL hold whoever made the call: the search agent or the orchestrator.

#### Scenario: A search that succeeds
- **WHEN** the search agent calls the search tool and gets five recipes
- **THEN** the tool call is recorded with its arguments and its result, as succeeded

#### Scenario: A tool error
- **WHEN** a tool call returns an error because an argument was not valid
- **THEN** the tool call is recorded as an error with the message the tool returned

#### Scenario: The connection is lost
- **WHEN** the recipes MCP server cannot be reached during a tool call
- **THEN** the tool call is recorded as failed

#### Scenario: A call made by the orchestrator
- **WHEN** the person chooses a recipe and the orchestrator reads its full record
- **THEN** that tool call is recorded under the step present

### Requirement: Records the image of a chosen recipe
When an image is asked for, the system SHALL record under the step
illustrate the image model, the description sent, the number of requests
made, the cost, the time and whether an image was generated, reused or not
made. An image that is reused SHALL be recorded with no request and no cost.

#### Scenario: An image is generated
- **WHEN** a recipe is chosen and its image is generated with one request that costs 0.008 dollars
- **THEN** the trace holds the image under the step illustrate with one request, that cost and the status generated

#### Scenario: A stored image is reused
- **WHEN** a recipe whose image is already stored is chosen
- **THEN** the image is recorded as reused, with no request and no cost

#### Scenario: No image could be generated
- **WHEN** the image service fails for both requests
- **THEN** the image is recorded as failed, with two requests and the reason

#### Scenario: Images switched off
- **WHEN** a recipe is chosen in a conversation with images switched off
- **THEN** the trace holds no image

### Requirement: Records what happened to the memory
The step remember SHALL be recorded with what happened to the memory in the
turn: saved, unchanged, switched off or failed, with the reason of a
failure. When a session reads the memory or calls a model before the first
message, that start SHALL be recorded as a trace of its own in the session.

#### Scenario: A turn that saved to memory
- **WHEN** the person states a restriction and it is saved
- **THEN** the step remember is recorded with the status saved

#### Scenario: The start of a session of a returning person
- **WHEN** a session starts for a person whose remembered language is Spanish
- **THEN** a trace of the start is recorded with the reading of the memory, the model call that translated the welcome, and the welcome as its output

#### Scenario: The start of a session without memory
- **WHEN** a session starts with memory switched off
- **THEN** no trace of the start is recorded

### Requirement: Gives each trace the totals of its turn
Each trace SHALL carry the totals of its turn: the action taken, the
conversation language, the number of model calls, the input tokens, the
output tokens, the cost, the number of tool calls, the number of image
requests and the seconds from the message to the reply. A total SHALL equal
the sum of what is recorded under the turn.

#### Scenario: Totals of a search turn
- **WHEN** a search turn made six model calls and three tool calls
- **THEN** its trace carries six model calls, three tool calls and the sum of the tokens of the six calls

#### Scenario: The cost of a turn with an image
- **WHEN** a turn's model calls cost 0.0012 dollars and its image 0.008 dollars
- **THEN** its trace carries a cost of 0.0092 dollars

#### Scenario: The action and the language
- **WHEN** a search turn is held in Spanish
- **THEN** its trace carries the action search and the language Spanish

### Requirement: Can record without the content
The system SHALL be able to record traces without their content. With
content switched off, a trace SHALL hold no message, prompt, reply, tool
argument, tool result or image description, and no name of the person. It
SHALL still hold the steps, the names, the models, the tokens, the cost, the
times and the statuses.

#### Scenario: Content switched off
- **WHEN** a turn is recorded with content switched off
- **THEN** no part of the trace holds the message, the reply or a prompt

#### Scenario: The numbers stay
- **WHEN** a search turn is recorded with content switched off
- **THEN** the trace holds the same steps, model calls, tokens, cost and times as with content on

#### Scenario: No name with content switched off
- **WHEN** the person "ana" has a conversation recorded with content switched off
- **THEN** no trace carries the name "ana"

### Requirement: Never records a secret
No trace SHALL hold the API key of the model service, the keys of the
tracing service, or a request header.

#### Scenario: The key of the model service
- **WHEN** a turn with a search, a translation and an image is recorded
- **THEN** no part of the trace holds the API key of the model service

#### Scenario: The keys of the tracing service
- **WHEN** a turn is recorded
- **THEN** no part of the trace holds the public or the secret key of the tracing service

### Requirement: Limits the size of what is recorded
A text recorded in a trace SHALL be at most 20,000 characters long. A longer
text SHALL be cut at that length and marked as cut.

#### Scenario: A long text
- **WHEN** a tool result of 50,000 characters is recorded
- **THEN** the trace holds its first 20,000 characters and a mark that it was cut

#### Scenario: A short text
- **WHEN** a reply of 800 characters is recorded
- **THEN** the trace holds all of it, with no mark

### Requirement: Sends traces only when the keys are set
Traces SHALL be sent to the tracing service only when its public key and its
secret key are both set in the environment and tracing is not switched off.
Otherwise nothing SHALL be sent, and the reason SHALL be reported. With one
of the two keys missing, the reason SHALL name the variable to set.

#### Scenario: Both keys set
- **WHEN** a conversation is started with both keys in the environment
- **THEN** its turns are sent to the tracing service

#### Scenario: No key set
- **WHEN** a conversation is started with neither key in the environment
- **THEN** nothing is sent to the tracing service
- **AND** the reason is that no keys are set

#### Scenario: One key missing
- **WHEN** a conversation is started with the public key set and the secret key missing
- **THEN** nothing is sent
- **AND** the reason names the variable of the secret key

#### Scenario: Switched off with the keys set
- **WHEN** a conversation is started with both keys set and tracing switched off
- **THEN** nothing is sent to the tracing service

### Requirement: Checks the keys when a session starts
Before the first message the system SHALL check once that the tracing
service accepts the keys, waiting at most 5 seconds. When the keys are
refused, or the service does not answer in that time, the session SHALL run
without tracing and the reason SHALL be reported. The conversation SHALL
start in either case.

#### Scenario: Keys that are refused
- **WHEN** the tracing service refuses the keys
- **THEN** the session runs without tracing, with the reason that the keys were refused
- **AND** the person can send messages as usual

#### Scenario: The service cannot be reached
- **WHEN** the tracing service does not answer within 5 seconds
- **THEN** the session runs without tracing, with the reason that the service could not be reached

#### Scenario: Keys that are accepted
- **WHEN** the tracing service accepts the keys
- **THEN** the session is traced
- **AND** the check is not made again in that session

### Requirement: Tracing never changes a conversation
A failure to record or to send a trace SHALL NOT change a reply, the
conversation state or anything else the turn reports, and SHALL NOT raise an
error into the turn. It SHALL be logged. A turn SHALL NOT wait for the
tracing service: traces are sent while the conversation goes on.

#### Scenario: Recording fails inside a step
- **WHEN** recording raises an error while a step runs
- **THEN** the step runs to its end and the reply is the one sent without tracing
- **AND** one line is logged

#### Scenario: The service goes away during a session
- **WHEN** the tracing service stops answering after the second message
- **THEN** the third message gets its reply as usual

#### Scenario: The same conversation with and without tracing
- **WHEN** the same messages are sent to two conversations with the same scripted model, one traced and one not
- **THEN** both give the same replies and make the same number of model calls

#### Scenario: A slow tracing service
- **WHEN** the tracing service takes 3 seconds to accept each trace
- **THEN** a turn takes no longer than it does without tracing, within 0.1 seconds

### Requirement: Sends what was recorded before the program ends
When a conversation ends, the system SHALL send the traces that are still
waiting, for at most 10 seconds, and then end. This SHALL hold when the
person ends the conversation and when the program is interrupted.

#### Scenario: The conversation ends
- **WHEN** the person ends the conversation right after a reply
- **THEN** the trace of that last turn has been sent when the program ends

#### Scenario: The program is interrupted
- **WHEN** the program is interrupted from the keyboard after a reply
- **THEN** the traces that were waiting are sent before it ends

#### Scenario: The service cannot be reached at the end
- **WHEN** the tracing service cannot be reached when the conversation ends
- **THEN** the program ends within 10 seconds

### Requirement: Can keep traces in memory instead of sending them
The system SHALL be able to record traces into the memory of the process
and send nothing. A trace kept this way SHALL hold the same steps, calls and
numbers as the one that would be sent.

#### Scenario: A scripted conversation
- **WHEN** a conversation with the scripted model is recorded into memory
- **THEN** each turn can be read as a trace with its steps, model calls and tool calls
- **AND** no request is made to the tracing service

#### Scenario: No keys are needed
- **WHEN** traces are recorded into memory with no key of the tracing service in the environment
- **THEN** they are recorded

### Requirement: Works with the real tracing service
With the real tracing service and the real models, a traced turn SHALL be
readable in the service with its steps, its model calls with tokens and
cost, and its session.

#### Scenario: One turn read back
- **WHEN** one turn is traced and its trace is read back from the service by its id
- **THEN** the trace carries the session id of the conversation
- **AND** it holds the step understand and a model call with input tokens, output tokens and a cost above zero

#### Scenario: The demo conversation as a session
- **WHEN** the person asks for a low-carb Italian dinner in Spanish, asks for something quicker, compares two options and chooses one
- **THEN** the service shows, under one session, one trace for each of the four messages
- **AND** the trace of the chosen recipe holds the image with its cost

#### Scenario: The graph of a search turn
- **WHEN** the trace of a search turn is opened in the service
- **THEN** the service shows it as a graph of its steps, with the search agent, its model calls and its tool calls

### Requirement: Records scores on a trace and on a session
The system SHALL be able to record a score on the trace of a turn or on a
session: a name, a value that is a number or a pass or fail, and an
optional comment. With tracing off, a score SHALL be kept with the record
of the turn and nothing SHALL be sent. A score that cannot be sent SHALL
be logged once and SHALL never stop what recorded it.

#### Scenario: A score on a turn
- **WHEN** a score "judge.relevance" of 4 with a comment is recorded on a turn that was traced
- **THEN** the trace of that turn holds that score and that comment in the tracing service

#### Scenario: A score on a session
- **WHEN** a score "case.passed" that says pass is recorded on a session
- **THEN** that session holds the score in the tracing service

#### Scenario: Tracing is off
- **WHEN** a score is recorded on a turn and tracing is off
- **THEN** the score is kept with the record of the turn
- **AND** no request is made

#### Scenario: The service fails
- **WHEN** the tracing service refuses a score
- **THEN** one line is logged and the evaluation goes on

### Requirement: Keeps the traces of an evaluation apart
Traces recorded by an evaluation SHALL be marked as such, with the id of
the run and of the case, so that the tracing service can show them apart
from the traces of people's conversations. Traces of a conversation held
in the terminal SHALL carry no such mark.

#### Scenario: A trace of an evaluation
- **WHEN** a case of an evaluation is traced
- **THEN** its traces are marked as an evaluation, with the id of the run and the id of the case

#### Scenario: A trace of a person
- **WHEN** a person holds a conversation in the terminal with tracing on
- **THEN** its traces carry no mark of an evaluation
