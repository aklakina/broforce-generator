"""The director: a local language model that plans campaigns and invents new rooms and traps.

The model never writes blocks or code. It writes small JSON descriptions in the language defined in
``language``; ``interp`` turns a description into blocks, doodads and triggers inside a room; ``sim``
plays a trap's actions forward in time and ``survive`` asks whether a player can live through them;
``gates`` decides whether a description is good enough to keep; ``library`` stores the ones that are.

  language   the vocabulary, validation, and the JSON schema the model's output is held to
  interp     description + room -> plan of blocks, doodads, trigger and actions
  sim        what a trigger's actions do to the room over time (falls, blasts, new blocks)
  survive    time-stepped search: can a player get through alive, with or without warning
  gates      builds a description in test rooms and reports what is wrong with it
  library    built-in examples and invented pieces on disk
  llm        client for a local OpenAI-compatible server (llama.cpp, LM Studio, Ollama)
  invent     the invention loop: ask, check, send the faults back, keep what passes
  plan       campaign plans: themes, shapes, difficulty and featured pieces chosen by the model
"""
