# Proposal

## Why

The recipe catalog can be searched through the recipes MCP server, but nothing
talks to a person yet. Someone who types "something Italian and low-carb for
tonight, I have 30 minutes" needs an assistant that understands the request,
finds recipes that fit, and answers in plain language.

One model call is not enough for this. A good answer often takes several
searches: the first one returns too little, a limit has to be loosened, or two
candidates need a closer look before one is recommended. That work belongs to
an agent that can call tools, look at what came back, and decide what to do
next.

The conversation itself is a different job. Something has to remember what the
person asked for, what was already shown and what they chose, decide whether a
message needs a search at all, and write the reply. Keeping this apart from the
search work gives each part one clear job, lets each use a model that fits its
task and budget, and makes each testable on its own.

## What Changes

- Add an orchestrator agent that owns the conversation:
  - It keeps the conversation state: the messages, the preferences the person
    has stated (time, diet, nutrition limits, ingredients to avoid), the
    recipes shown so far and the recipe chosen.
  - On each message it decides what to do: answer directly, ask one clarifying
    question, or hand the request to the search agent.
  - It writes every reply the person sees.
- Add a recipe search agent that reasons in a loop:
  - It receives a short brief from the orchestrator, not the whole
    conversation.
  - It calls the recipes MCP tools, reads the results and decides the next
    step: search again with different words, loosen a limit, get the details
    of a recipe, or stop.
  - It returns a structured result: the recipes it recommends, the reason for
    each, and any limit it had to loosen.
  - It stops after a fixed number of steps, with the best result it has.
- Recommend only recipes that came from the tools. A recipe id, time or
  nutrition value in a reply is always one the tools returned.
- Say so plainly when nothing fits, and offer the closest alternatives with
  the limit that was loosened.
- Stay on the subject of food and cooking, and decline other requests politely.
- Call the models through OpenRouter, with the model for each agent set in
  configuration and the API key read from the environment.
- Start the recipes MCP server automatically when a conversation starts.
- Add a command to hold a conversation in the terminal.

Out of scope for this change: detecting the language of the person, generating
an image of the recipe, comparing recipes in the conversation, memory across
sessions, tracing, the evaluation suite and the chat interface in the browser.
The conversation state lasts for one session only.

## Capabilities

### New Capabilities
- `recipe-agent`: the search agent that works in a loop with the recipe tools,
  what it receives, what it returns and when it stops.
- `conversation-orchestrator`: the agent that owns the conversation state,
  decides what each message needs and writes the replies.

### Modified Capabilities
None. `recipes-mcp` is used as it is; its requirements do not change.

## Impact

- New code: the two agents, the OpenRouter model setup, the connection to the
  recipes MCP server, the terminal command and their tests.
- New dependencies: an agent framework, an MCP client and an OpenRouter client.
- Existing code: none changed.
- Requires: the search index built by `tastyai-data run all`, and an OpenRouter
  API key in a `.env` file that is not committed.
- Cost: this is the first change that spends OpenRouter credit. Each agent has a
  step limit and an output limit so that one conversation turn has a known
  maximum cost.
- Tests: most tests replace the model with a scripted one and spend nothing. A
  small number of tests call the real models; they are marked and skipped when
  no API key is set.
- Later changes (language detection, images, comparison, memory, tracing and
  evaluation, the chat interface) will build on these two capabilities.