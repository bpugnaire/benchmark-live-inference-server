# AI Use Note

AI tools were used throughout this project as design, implementation, and review collaborators.

The process was roughly:

1. Dissect the initial assessment with several model providers, including Claude, Gemini, and GPT, to extract the core requirements, evaluation criteria, hidden risks, and design questions.
2. Use those models to compare architecture options and converge on a concrete system design before implementation.
3. Start Codex from a detailed implementation plan to build the first working version of the inference service and benchmark orchestrator.
4. Iterate with Codex on performance behavior, especially scheduler convergence, concurrency probing, pacing recovery, retry behavior, and rate-limit handling.
5. Refine the CLI user experience, including progress display, ETA formatting, throughput trend visualization, balanced metric sections, and test-mode progress reporting.
6. Add convergence test mode to validate how quickly the orchestrator approaches theoretical service limits under default and extended synthetic profiles.
7. Improve project hygiene through tests, structured result reporting, technical documentation, README polish, and git history cleanup.

Human judgment was used to decide which designs to keep, how to interpret benchmark results, what tradeoffs were acceptable, and how to shape the final developer experience. AI assistance accelerated implementation and helped explore alternatives, but the project direction, requirement interpretation, acceptance decisions, and final polish were guided manually.

The main limitation was that generated suggestions still needed verification against real runs, tests, and the project requirements. In particular, benchmark behavior and CLI ergonomics were improved through repeated execution and manual inspection rather than accepted blindly from a single model output.
