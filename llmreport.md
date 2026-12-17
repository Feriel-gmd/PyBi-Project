# LLM-Assisted Development Report — PyBI Studio

**Report purpose:** Document how AI-assisted development was organized, how responsibilities were divided between agents, how prompts were designed and refined, and how the resulting work was reviewed.

**Project:** PyBI Studio  
**Development approach:** Human-directed, multi-agent AI-assisted development  
**Interface and backend:** HTML, CSS and JavaScript frontend; FastAPI backend  
**Report status:** Retrospective based on the project conversation, the available project archive and the documented implementation. It distinguishes recorded decisions from work that still requires verification.

---

## 1. Overview

PyBI Studio was developed through an iterative, human-directed workflow. The project owner defined the product goals, selected priorities, reviewed proposed designs, corrected misunderstandings and decided when implementation could proceed. AI assistants were used as development collaborators for planning, implementation, testing, debugging, documentation and independent review.

The work was not treated as a single request to generate an entire application. It was divided into bounded stages and tasks. Each task was expected to have:

- a clear objective and scope;
- explicit constraints and exclusions;
- known files or modules to inspect or modify;
- acceptance criteria describing observable behavior;
- tests and evidence required before considering the task complete;
- a final report identifying changed files, test results, limitations and unresolved risks.

The central principle was that AI-generated code was not accepted solely because an agent reported that it was finished. Implementation, review and verification were separate activities.

## 2. Human direction and agent responsibilities

The project owner remained the decision-maker and integration coordinator. The agents performed assigned technical work; they did not independently redefine the product scope.

### 2.1 Project owner / coordinator

The project owner was responsible for:

1. Defining the application vision and the needs of its intended users.
2. Choosing the technology direction and approving major architectural decisions.
3. Breaking the roadmap into manageable stages.
4. Assigning bounded tasks to Agent A and Agent B.
5. Preventing overlapping edits when two agents worked on the same codebase.
6. Reviewing implementation summaries, audit findings and test evidence.
7. Resolving disagreements and deciding which recommendations to accept.
8. Requiring corrections when an implementation did not match the requested behavior.
9. Running practical workflows in the application and checking whether the features worked from the user's perspective.

The owner also supplied concrete feedback on usability and product behavior. For example, the preparation interface was refined after feedback that the first design felt crowded and needed visual previews. Requirements were corrected when an agent interpreted a feature differently from the intended workflow.

### 2.2 Agent A — implementation and integration

Agent A was primarily assigned implementation work. Depending on the stage, its responsibilities included:

- inspecting the existing architecture before editing;
- implementing the assigned backend services, API routes and frontend behavior;
- connecting the feature to existing project and dataset workflows;
- adding or updating automated tests;
- fixing defects discovered during implementation or review;
- integrating approved changes without breaking existing behavior;
- reporting changed files, commands executed, test results and known limitations.

Agent A's scope was deliberately bounded. For example, during the preparation workflow work, implementation was separated into preview/execution behavior and persistence/provenance behavior rather than asking one agent to redesign the whole application at once.

For the demonstration-data replacement task, the implementation brief was further constrained: use the selected original published datasets, preserve their provenance, update the existing sample-project setup and validate the complete workflows. The datasets were not to be fabricated or replaced with newly generated examples.

### 2.3 Agent B — independent audit, verification and documentation

Agent B was used as an independent reviewer and, in later tasks, as a documentation contributor. Its responsibilities included:

- reviewing Agent A's changes against the requirements;
- checking correctness, security, data integrity and ownership boundaries;
- looking for regressions and edge cases not covered by the implementation agent;
- inspecting whether tests actually exercised the intended behavior;
- reporting concrete findings with severity, affected files and reproduction details;
- verifying fixes after remediation;
- preparing project documentation that reflects the actual implementation.

The separation was important: the agent that implemented a feature was not the only agent deciding whether that feature was correct.

### 2.4 Examples of task separation across development stages

Responsibilities changed with the stage of the project. The following examples illustrate the division of work recorded during development.

| Development stage | Agent A | Agent B | Coordination and acceptance |
|---|---|---|---|
| Preparation workflow, Stage 4 | Preview and execution workflow | Persistence, version history and provenance | Separate work areas, review each result, integrate and run regression tests |
| Feature remediation and quality review | Implement targeted fixes | Independently audit security, reliability, correctness, tests and maintainability | Fix critical findings before expanding the feature set |
| Machine Learning and Advanced Analytics | Implement assigned feature slices and supporting tests | Review safety, artifact handling, correctness and test coverage | Preserve version/checksum provenance and prevent unsafe artifact loading |
| Demonstration projects and datasets | Replace old sample data with the selected real published datasets and update sample workflows | Review dataset integration, workflow coverage and data isolation | Keep originals intact; validate the features through realistic end-to-end scenarios |
| Project documentation | Supply implementation details and evidence where needed | Produce or review requirements, constraints, architecture, testing and user-facing technical documentation | Documentation must describe implemented behavior accurately and label incomplete or unverified capabilities |

This table describes the intended and recorded division of responsibilities; it is not a claim that every task in every row has passed a final independent audit.

---

## 3. Development workflow

The project followed an iterative workflow rather than a one-shot code-generation process.

### Step 1 — Define the product goal

The owner first clarified what PyBI Studio should become and who it should serve. Requirements were refined as the application evolved. The project moved toward a web interface built with HTML, CSS and JavaScript and a FastAPI backend, rather than continuing with the earlier Streamlit direction.

### Step 2 — Inspect before changing

Agents were instructed to inspect the current repository, identify existing services and dependencies, and understand the data flow before modifying files. This reduced the risk of duplicating existing functionality or breaking established workflows.

### Step 3 — Convert broad requests into bounded tasks

Large goals were divided into implementation units. For example, preview/execution and persistence/provenance were separated into distinct tasks. The same principle was applied to feature implementation, security remediation, sample-data integration and documentation.

### Step 4 — State constraints explicitly

Prompts specified what must remain unchanged, what was out of scope, which existing components should be reused, and what safety conditions applied. Important constraints included preserving original dataset versions, respecting project ownership, keeping secrets server-side, and avoiding unsafe deserialization of imported model artifacts.

### Step 5 — Implement with acceptance criteria

The implementation agent was expected to connect a feature to the actual application rather than provide isolated sample code. Acceptance criteria described user-visible behavior and backend guarantees.

### Step 6 — Test and independently review

Implementation tests were supplemented by independent review. Findings were turned into concrete remediation tasks. A fix was not considered verified merely because the implementation agent said it had been fixed; the relevant tests or inspection had to be repeated.

### Step 7 — Integrate and run regression checks

Separate work areas or branches were preferred when tasks could overlap. Integration followed review, and the broader test suite was run to detect regressions in previously working features.

### Step 8 — Validate real user workflows

Automated tests were treated as necessary but not sufficient. The owner also tested the application through its interface, using realistic datasets and workflows. This is especially important for features where a passing API test cannot prove that the complete browser workflow is usable.

### Step 9 — Document the actual state

Documentation was expected to distinguish:
- implemented and verified;
- implemented but not independently verified;
- partially implemented;
- planned or not implemented;
- dependent on external configuration or services.

This prevents a design intention from being presented as a completed product capability.

---

## 4. How prompts were designed and improved

Prompt quality improved through a repeated pattern: start with the desired outcome, inspect the agent's interpretation, identify ambiguity or missing constraints, then refine the prompt with concrete behavior and verification requirements.

### 4.1 From broad requests to testable instructions

A broad instruction such as “finish the feature” leaves too much room for interpretation. It does not define the boundaries, the expected user workflow or the evidence needed to accept the result.

The refined approach specifies:

1. **Context:** what the application currently is and which architecture is in use.
2. **Objective:** the exact outcome to deliver.
3. **Scope:** the files, services or feature areas the task may affect.
4. **Constraints:** behavior that must be preserved and changes that are forbidden.
5. **Acceptance criteria:** observable conditions that must be satisfied.
6. **Testing:** unit, integration, regression and browser-level checks as appropriate.
7. **Deliverables:** code, tests, documentation and a concise evidence report.
8. **Stop conditions:** when the agent must stop and ask rather than guess.

### 4.2 Examples of prompt refinement from the project

The following examples use user instructions recorded in the project prompt history. They are included to show how user direction shaped the implementation; they are not presented as complete copies of every agent task prompt.

#### Example A — Establishing a clean technology direction

**Initial direction:**

> “please forget about the streamlit app or other projects completly we are having a fresh start and work with fastapi instead of flask”

**What this clarified:**
- The project should be treated as a fresh start.
- The earlier Streamlit application should not dictate the new implementation.
- FastAPI was the selected backend direction.

**How the task was made actionable:** The implementation was tied to the new FastAPI application, its HTML templates, static assets and dependencies. This reduced the chance of carrying over assumptions from the earlier application.

#### Example B — Protecting original data and version history

**User instruction:**

> “for the web interfaces dont possed in data set merging do only loading , multiple load, and versioning (the first version isnt destroyed or overwriiten during processing), and they can be exported”

**What this clarified:**
- Importing and processing were separate operations.
- Multiple files could be loaded.
- The original dataset version must remain intact.
- Processing must create a later version rather than overwrite the source.
- Export must be supported.

**How the task was improved:** The instruction was translated into concrete data-integrity criteria: immutable original version, derived versions, version lineage, and export behavior. The scope was later revisited as the product evolved; the current code archive contains merge functionality, so the older statement that merge was excluded should not be treated as the final product scope.

#### Example C — Making preparation understandable and inspectable

**User feedback:**

> “i should be able to inspect code also”

and:

> “i prefer this design for data prep”

followed by:

> “it seems a little bit crowded and i need visualisations”

**What this clarified:**
- Users should be able to inspect the code associated with preparation steps.
- The preparation interface needed a clearer visual hierarchy.
- Before/after visual previews were important, not just operation controls.

**How the task was improved:** The feedback became implementation requirements for generated pandas-code inspection and visual previews. The generated code was informational and was not executed by the browser.

#### Example D — Moving from testing questions to explicit remediation

**User instruction:**

> “do whats missing”

**What this clarified:** The application needed to be compared against the intended grading and product requirements, rather than stopping at the currently visible feature set.

**How the task was improved:** The work was grounded in a requirements comparison. Missing synchronized filters, KPI calculations and multi-panel report behavior were identified and addressed, with tests added for the resulting workflows.

#### Example E — Using original datasets for realistic demonstrations

The later dataset task was refined to require three selected published datasets rather than generated substitutes:

- Olist Brazilian E-Commerce for retail and customer analytics;
- UCI Bank Marketing for classification;
- UCI AI4I 2020 Predictive Maintenance for manufacturing.

The important prompt improvement was to make data provenance and workflow coverage explicit: use the original sources, preserve untouched originals, record source and license information, update sample-project configuration, and test the application with the actual schemas. AI4I must be described accurately as a synthetic industrial benchmark published by UCI, not as real factory telemetry.

### 4.3 Reusable strong prompt structure

The following structure captures the prompting method used for implementation tasks:

```text
You are working on the existing PyBI Studio repository.

CONTEXT
First inspect the current code, architecture, related tests and documentation.
Do not assume a feature is missing until you have checked whether it already exists.

OBJECTIVE
Implement: [one clearly defined feature or task].

SCOPE
You may modify: [specific modules/files or bounded feature area].
Reuse existing services and conventions where appropriate.
Do not rewrite unrelated parts of the application.

REQUIREMENTS
1. [Observable requirement]
2. [Observable requirement]
3. [Data-integrity/security requirement]

CONSTRAINTS
- Preserve existing working behavior.
- Do not overwrite original dataset versions.
- Enforce project ownership on every relevant operation.
- Keep secrets and privileged credentials on the server.
- Do not deserialize untrusted model artifacts.
- Do not invent missing requirements or claim unsupported behavior.
- If a required change crosses the assigned boundary, stop and explain why.

ACCEPTANCE CRITERIA
List the exact user-visible and backend conditions that prove the task is complete.

TESTING
Add or update focused tests.
Run the relevant tests and the full regression suite.
Perform browser-level testing for user-facing workflows when access is available.
Do not report a test as passed unless it was actually executed.

DELIVERABLES
- Summary of implementation
- Files changed
- Tests and exact results
- Security and data-integrity considerations
- Known limitations and unverified behavior
- Documentation updates

STOP CONDITION
If the repository state, credentials, browser access or required external service is unavailable,
do not simulate success. Report the blocker and ask for the missing input.
```

### 4.4 Reusable independent-audit prompt structure

```text
Act as an independent reviewer. Do not assume the implementation is correct because
the implementation agent reports success.

Review the changed code against the stated requirements and the existing application.

Inspect:
- functional correctness and edge cases;
- security and trust boundaries;
- project ownership and cross-user isolation;
- data integrity, version lineage and provenance;
- failure handling and recovery behavior;
- performance and resource limits;
- frontend/API consistency;
- test quality and missing coverage;
- documentation accuracy.

For each finding, report:
1. Severity: critical, high, medium or low.
2. Exact file and relevant function or route.
3. The failure scenario and its impact.
4. Evidence or a reproducible test.
5. The smallest safe remediation.

Do not modify files unless explicitly assigned to remediate.
Do not report a concern as a confirmed vulnerability without evidence.
After remediation, independently verify the fix and rerun relevant regression tests.
```

### 4.5 Reusable documentation prompt structure

```text
Document the current PyBI Studio implementation based on repository evidence.

Inspect the source code, API routes, frontend behavior, configuration, tests and existing docs.
Do not document intended features as implemented unless the code supports them.

Cover:
- product purpose and user workflows;
- functional requirements and acceptance criteria;
- non-functional requirements;
- architecture and technology choices;
- data model, storage and versioning;
- authentication, authorization and ownership;
- privacy and security constraints;
- supported analytics and ML capabilities;
- reports, exports and artifact handling;
- external services and configuration;
- performance limits and operational constraints;
- testing strategy and verified results;
- known gaps, risks and planned work.

For every capability, label it as implemented, partially implemented, planned,
externally dependent or not verified. Cite the relevant modules, routes and tests.
Do not claim cloud storage, production readiness, browser testing or live external
service verification unless evidence exists.
```

---

## 5. Important prompt improvements and why they mattered

| Earlier weakness | Improvement introduced | Benefit |
|---|---|---|
| Broad requests could be interpreted differently by each agent. | Define one objective and a bounded scope per task. | Less scope drift and fewer unrelated edits. |
| Agents could begin coding before understanding existing behavior. | Require repository and test inspection first. | Better reuse and fewer duplicate implementations. |
| Visual requirements were subjective. | Convert feedback into observable interactions, previews and layout requirements. | Easier implementation and user acceptance. |
| Data processing could accidentally damage source data. | Explicitly require immutable originals, derived versions and lineage. | Stronger reproducibility and data integrity. |
| Two agents could edit overlapping modules. | Split work by responsibility and use separate work areas where needed. | Fewer merge conflicts and clearer ownership. |
| The implementation agent could be the only reviewer. | Assign an independent audit role. | More opportunities to find missed defects and security risks. |
| “Tests pass” could be vague. | Require exact commands, counts, failures and scope of tests. | More credible verification evidence. |
| Automated tests could be mistaken for complete product validation. | Require browser-level and realistic workflow checks where available. | Better confidence in end-to-end usability. |
| Documentation could repeat outdated plans. | Require source-code evidence and implementation-status labels. | More accurate technical and academic documentation. |
| Missing credentials or browser access could be hidden by assumptions. | Add explicit stop conditions. | Prevents fabricated test results and unsupported completion claims. |

---

## 6. Quality, security and verification principles

The project adopted several principles that should remain part of future AI-assisted work.

### 6.1 Security and trust boundaries

- Authentication and project ownership must be enforced on the backend, not only hidden in the interface.
- User-controlled files and archives must be validated before processing.
- Secrets and privileged service credentials must not be exposed in frontend code.
- Imported model artifacts must be treated as untrusted input. Unsafe automatic deserialization is not acceptable.
- Generated code shown for inspection must not be confused with code that is automatically executed.
- Exports must be checked for spreadsheet formula injection and other unsafe content handling.

### 6.2 Data integrity and reproducibility

- Original imported files should remain unchanged.
- Processing should create derived versions with provenance.
- Experiments and analytical runs should record the dataset version and checksum used.
- Results should retain relevant configuration, parameters and metrics.
- Shared educational examples must not weaken private project ownership or expose one user's work to another.

### 6.3 Testing discipline

Testing should be reported by level:

1. **Unit tests:** individual service functions and transformations.
2. **Integration tests:** API, persistence, ownership and artifact interactions.
3. **Regression tests:** previously working workflows after changes.
4. **Frontend checks:** JavaScript syntax and interface behavior.
5. **Browser/end-to-end tests:** complete workflows through the actual web interface.
6. **External-service checks:** live Supabase or Ollama behavior, only when valid credentials and network access are available.

A test suite passing does not prove that every feature, external service or browser workflow has been tested.

### 6.4 Evidence from the available project archive

The inspected project archive documents a FastAPI application with HTML/CSS/JavaScript assets, local SQLite metadata and local project-file storage. Its technical report records a full test-suite result of **26 passed** and a separate startup smoke check returning HTTP 200 for `/api/health` and `/openapi.json`, with 40 FastAPI routes registered.

Those results are evidence for the archived code state only. They do not establish live Supabase email delivery, a live Ollama Cloud request, production deployment readiness or complete browser-based verification. The current archive also describes local-first storage; cloud dataset storage should not be represented as implemented.

The archive contains an earlier `docs/LLM_PROMPT_REPORT.md`. This report is a broader account of the multi-agent process and prompt-refinement method. Where older documentation conflicts with later code or decisions, the current source code and verified behavior take precedence.

---

## 7. Lessons learned

1. **The human remains the product owner.** AI agents can accelerate implementation, but the owner must define what the product should do and approve trade-offs.
2. **Task boundaries matter.** Dividing work by responsibility makes parallel development more manageable.
3. **Implementation and review should be independent.** A second agent can identify issues the implementer overlooks.
4. **Prompts should describe behavior, not just code.** Acceptance criteria are more useful than vague instructions to “finish” a module.
5. **Constraints are as important as requirements.** Security, ownership, version preservation and exclusions prevent technically working but unsafe solutions.
6. **Evidence matters more than confidence.** Exact test results and reproducible checks are stronger than an agent's completion statement.
7. **User feedback improves the specification.** Screenshots, workflow tests and concrete corrections help convert subjective expectations into actionable requirements.
8. **Documentation is part of engineering.** It should explain what exists, what is limited and what remains unverified.

## 8. Conclusion

PyBI Studio used AI as a coordinated development aid rather than as an autonomous replacement for engineering judgment. The owner directed the project, Agent A focused primarily on implementation, and Agent B provided independent auditing and documentation support. Tasks were refined through repository inspection, explicit constraints, acceptance criteria, tests and review cycles.

The most important improvement in the prompting process was the shift from broad feature requests to structured, evidence-based task instructions. This made the work more traceable, reduced ambiguity between agents, encouraged safer implementation and made it easier to identify what was genuinely complete.

The final responsibility for the application's correctness, security, documentation and presentation remains with the project owner.
