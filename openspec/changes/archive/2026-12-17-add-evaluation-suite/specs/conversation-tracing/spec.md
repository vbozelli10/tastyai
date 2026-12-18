# Spec Delta

## ADDED Requirements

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
