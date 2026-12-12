# Build the AIR Agent Skill

## Architectural and Implementation Review

## 1. Mission

Create a comprehensive, reusable AI agent skill called **AIR — Architectural and Implementation Review**.

AIR is a methodology and operational capability for independently examining, understanding, evaluating, specifying and ultimately improving existing software projects.

It is intended primarily for software projects that have been developed with substantial AI assistance.

The central problem AIR addresses is that AI-assisted software development can produce technically sophisticated projects whose human project owner does not fully understand the resulting architecture, design decisions, implementation details, dependencies and operational behaviour.

A project may have:

- Well-defined requirements.
- Requirements traceability.
- Good repository scaffolding.
- Comprehensive documentation.
- Automated testing.
- CI/CD pipelines.
- Established coding standards.
- Apparently sound architecture.

Yet the human overseeing development may still lack a sufficiently complete mental model of the system.

Reading documentation is not necessarily an effective way to address this problem. Documentation can be extensive, disconnected, overly abstract or even inconsistent with the implementation.

AIR addresses this by reversing the conventional development process.

Instead of asking an AI agent to build something from requirements, AIR asks an agent to reconstruct and examine an existing project, explain its architecture and implementation through an interactive educational review application, obtain explicit human decisions, and turn those decisions into an authoritative specification that can subsequently guide refactoring.

**AIR must be implemented as an agent skill, not merely as a reusable prompt or standalone application.**

The skill must provide the methodology, workflows, schemas, templates, agent instructions, validation procedures and reusable resources necessary to perform AIR reviews across different software projects.

The HTML application is a generated, project-specific and disposable review interface. The methodology, skill, schemas and approved decision specifications are the enduring artefacts.

---

# 2. Fundamental AIR philosophy

AIR must be built around the following principles.

### 2.1 Understand before changing

The initial examination must be read-only.

No source code, configuration, build infrastructure or existing documentation may be modified during reconnaissance or interactive review generation.

### 2.2 Independent assessment

The existing implementation must not automatically be treated as the correct architecture.

AIR must distinguish between:

- What currently exists.
- What existing documentation says should exist.
- What the agent believes was intended.
- What the agent independently recommends.
- What the human ultimately wants.

The existing implementation is the starting point for investigation, not the architectural authority.

### 2.3 Evidence-based examination

Significant findings and decisions must be supported by evidence from the repository.

The agent must distinguish verified facts from documented statements, inferences and unknowns.

It must never invent design rationale or present an inference as established fact.

### 2.4 Human ownership

The human reviewer owns the final architectural and implementation decisions.

The agent investigates, explains, recommends, challenges and identifies consequences. It does not silently make decisions on the human's behalf.

### 2.5 Educational presentation

AIR is not simply a compliance checklist.

Its primary purpose is to help the human understand the system.

Every substantial question must explain the relevant concepts, current implementation, alternatives, trade-offs and consequences.

### 2.6 Iterative discovery

The initial review must not be assumed to be complete.

The human must be able to identify missing subjects, request further investigation, expand questions and request corrections through a formal review evolution mechanism.

### 2.7 Traceability

Decisions, requirements, evidence, implementation components, tests and subsequent refactoring activities must remain traceable.

### 2.8 Verification

The final implementation must be verified against the approved specification rather than simply being considered complete when the coding agent has finished making changes.

---

# 3. Deliverable: AIR agent skill

Create a complete agent skill using the conventions of the target agent platform.

First investigate the repository and the agent platform's installed skill conventions. Do not assume a particular skill format without examining the environment.

The skill should be self-contained and portable wherever practical.

At minimum, create:

- Main skill entry point and instructions.
- AIR methodology documentation.
- AIR workflow definitions.
- AIR review domain taxonomy.
- AIR YAML schema.
- AIR questionnaire templates.
- AIR HTML application templates and reusable assets.
- AIR expansion and regeneration procedures.
- AIR validation and acceptance procedures.
- Refactoring handover instructions.
- Examples and reference documentation.

Separate the main skill instructions from detailed reference documents so the main skill remains readable and agents can load relevant material when needed.

Do not put the entire methodology into one enormous instruction file.

Use modular reference material with clear instructions about when each resource should be consulted.

The skill must explain how to use the resources and how to execute each phase.

The skill should support different AI coding agents and development environments. Avoid unnecessary dependence on one specific vendor or orchestration framework.

---

# 4. AIR operating lifecycle

Implement the following lifecycle as the primary AIR workflow.

## Phase 1: Project reconnaissance

The agent independently examines the entire supplied project.

Investigation must include, where applicable:

- Repository structure.
- Requirements and specifications.
- Architecture documentation.
- Source code.
- Interfaces and APIs.
- Build systems.
- Dependency management.
- Configuration.
- Data models.
- Runtime behaviour.
- Tests and test infrastructure.
- CI/CD.
- Deployment.
- Logging and diagnostics.
- Security.
- External integrations.
- Existing technical debt.
- Coding standards.
- Development tooling.

The agent must not rely exclusively on documentation or on a superficial source-tree inspection.

It must cross-reference documentation with actual implementation.

The agent should identify:

- Architectural decisions.
- Implementation decisions.
- Implicit decisions.
- Undocumented behaviour.
- Contradictory documentation.
- Duplicated functionality.
- Inappropriate abstractions.
- Unnecessary complexity.
- Missing abstractions.
- Unnecessary dependencies.
- Potential technical debt.
- Missing requirements or verification.
- Unknown or poorly understood behaviour.

Produce a project inventory, architecture model, evidence catalogue and preliminary decision register.

The agent should use additional specialised agents where available and beneficial, for example:

- Architecture examiner.
- Source-code investigator.
- Requirements and traceability examiner.
- Security and reliability examiner.
- Testing examiner.

Specialised agents must report evidence and findings to a coordinating AIR agent. The coordinator remains responsible for consistency and final output.

Do not require multiple agents if the environment does not support them or they provide no meaningful benefit.

## Phase 2: Independent architectural assessment

Examine what the project should ideally look like, not just what it currently looks like.

For every significant design area:

- Understand the current approach.
- Establish documented intent.
- Identify inferred rationale.
- Identify constraints.
- Evaluate the current approach.
- Identify alternatives.
- Compare trade-offs.
- Make an independent recommendation.
- Identify consequences of changing the approach.

The agent must not assume the existing technology, framework, architecture or implementation should be retained.

Preserving an existing choice may be the best recommendation, but this must be justified.

## Phase 3: Review application generation

Generate a project-specific interactive HTML review application.

The application must be comprehensive, educational, navigable and visually clear.

It must contain the questions, explanations, evidence, recommendations, diagrams and controls necessary for a human to review the project.

Generate an initial YAML review specification alongside the HTML application.

## Phase 4: Human review

The human examines the project through the generated application.

They may:

- Accept existing implementation.
- Select an alternative.
- Specify a different solution.
- Add requirements.
- Challenge the agent's reasoning.
- Request further investigation.
- Identify missing domains.
- Request additional questions.
- Request more detailed explanations.
- Request diagrams.
- Submit formal expansion or correction requests.

Answers must be preserved in YAML.

## Phase 5: Review evolution

Implement the AIR Review Evolution Cycle described in Section 10.

This is a first-class part of AIR, not an optional informal process.

## Phase 6: Review completion and approval

Once the human has completed the review:

- Validate the YAML.
- Check unresolved decisions.
- Check conflicting decisions.
- Check outstanding expansion requests.
- Check review coverage.
- Check evidence completeness.
- Check dependency relationships.
- Generate a final review report.

Produce an approved architectural and implementation decision specification.

Unresolved decisions must remain explicitly unresolved. Never manufacture approval merely to complete the review.

## Phase 7: Refactoring handover

The approved specification becomes the authoritative input to a separate implementation workflow.

The implementation agent must first:

1. Read the complete approved specification.
2. Verify its schema and integrity.
3. Identify inconsistencies.
4. Identify dependencies between decisions.
5. Identify affected requirements and components.
6. Identify changes to interfaces and contracts.
7. Identify affected tests and verification activities.
8. Produce a phased refactoring plan.
9. Identify migration and compatibility risks.
10. Obtain human approval of the implementation plan.

Only then should implementation begin.

The implementation agent must preserve requirements and functionality unless an approved decision explicitly changes them.

## Phase 8: Implementation verification

Verify the resulting implementation against the approved AIR specification.

Verification must include:

- Requirements traceability.
- Architecture conformance.
- Interface and contract conformance.
- Build and dependency validation.
- Automated tests.
- Relevant integration tests.
- Security and reliability checks.
- Documentation updates.
- Outstanding deviations.

Produce an implementation conformance report identifying approved decisions that were implemented, partially implemented or not implemented.

Do not silently change the approved specification to make implementation appear compliant.

---

# 5. Review domain taxonomy

Create a comprehensive and extensible review taxonomy.

The following domains form the baseline. The agent must determine applicability based on the actual project and expand the taxonomy when necessary.

### 5.1 Project identity and objectives

- Purpose and scope.
- Functional requirements.
- Non-functional requirements.
- Intended users.
- Operating environments.
- Constraints.
- Explicit exclusions.

### 5.2 System architecture

- Architectural style.
- System boundaries.
- Components and subsystems.
- Responsibilities.
- Interfaces.
- Dependency direction.
- Communication mechanisms.
- Architectural patterns.
- Deployment architecture.

### 5.3 Technology stack

- Programming languages.
- Frameworks.
- Libraries.
- Build systems.
- Package management.
- Runtime environments.
- External dependencies.
- Versioning and compatibility.

### 5.4 Detailed software design

- Interfaces and contracts.
- Data structures.
- Object models.
- Algorithms.
- State management.
- Error handling.
- Concurrency.
- Synchronisation.
- Resource ownership.
- Lifecycle management.

### 5.5 Data architecture

- Data models.
- Persistence.
- File formats.
- Configuration.
- Serialization.
- Validation.
- Migration.
- Data integrity.

### 5.6 Execution and operational behaviour

- Startup and shutdown.
- Execution flow.
- Scheduling.
- Threading.
- Asynchronous processing.
- Logging.
- Diagnostics.
- Recovery.
- Fault handling.

### 5.7 Security and reliability

- Trust boundaries.
- Authentication.
- Authorization.
- Input validation.
- Secrets management.
- Failure modes.
- Resilience.
- Safety considerations.
- Threat modelling.

### 5.8 Testing and verification

- Unit testing.
- Integration testing.
- System testing.
- Acceptance testing.
- Test coverage.
- Mocking.
- Platform testing.
- Requirements verification.
- Performance testing.

### 5.9 Development infrastructure

- Repository structure.
- Coding standards.
- CI/CD.
- Static analysis.
- Formatting.
- Linting.
- Developer tooling.
- Release management.
- Versioning.

### 5.10 Documentation and maintainability

- Documentation architecture.
- API documentation.
- Architecture decision records.
- Requirements traceability.
- Readability.
- Maintainability.
- Technical debt.
- Knowledge transfer.

### 5.11 Future evolution

- Extensibility.
- Scalability.
- Portability.
- Compatibility.
- Anticipated changes.
- Architectural flexibility.
- Long-term maintenance.

Add project-specific domains as required.

For example, embedded and control systems may require dedicated domains for:

- Hardware architecture.
- Signal flow.
- Timing and determinism.
- Real-time behaviour.
- Interrupt handling.
- Hardware abstraction.
- Safety and fault states.
- Resource constraints.

Web applications may require domains for:

- Frontend architecture.
- Backend architecture.
- API design.
- Authentication flows.
- Session management.
- Browser compatibility.
- Deployment and scaling.

The taxonomy must be extensible without modifying the core AIR methodology.

The objective is comprehensive coverage, not an indiscriminately large questionnaire.

---

# 6. Questionnaire design requirements

Each substantial decision must be presented as an independently reviewable question.

Do not combine multiple independent decisions into one question.

Each question must have the following conceptual structure:

1. Unique identifier.
2. Domain and section.
3. Question title.
4. Question itself.
5. Context and explanation.
6. Why the decision matters.
7. Current implementation.
8. Evidence and source references.
9. Documented intention.
10. Inferred rationale, if any.
11. Confidence classification.
12. Available alternatives.
13. Advantages and disadvantages of each alternative.
14. Agent recommendation.
15. Recommendation rationale.
16. Consequences of accepting or changing the decision.
17. Human decision controls.
18. Free-text response.
19. Additional requirements.
20. Related decisions.
21. Related requirements.
22. Related components.
23. Review status.

The questionnaire must distinguish between:

- Current implementation.
- Documented intention.
- Inferred intention.
- Desired future implementation.

These are separate concepts and must never be conflated.

### 6.1 Preselection

The current implementation must be preselected as the initial choice where a meaningful option exists.

However:

- The current implementation must not automatically be labelled recommended.
- The agent's recommendation must be independently determined.
- If the current implementation is unknown, the agent must not fabricate a selection.
- If the implementation spans multiple approaches, explain this rather than forcing an inaccurate single selection.

### 6.2 Alternative options

Provide meaningful alternatives, not artificial alternatives added merely to fill a list.

Options should include relevant industry-standard approaches and project-specific possibilities.

Each option should explain its trade-offs.

Include an Other option where appropriate.

### 6.3 Free-text responses

Every decision must support additional comments and requirements.

The human must be able to explain:

- Why they selected an option.
- Additional constraints.
- Requirements not covered by the predefined options.
- Concerns about the agent's recommendation.
- Any required implementation details.

### 6.4 Recommendation quality

Recommendations must be based on the project's actual requirements, constraints and context.

Avoid generic advice.

Where trade-offs are genuinely subjective, explain this and avoid pretending there is one universally correct answer.

---

# 7. Evidence and educational requirements

Every significant question must be supported by project evidence.

Evidence should reference:

- Source files.
- Configuration files.
- Build definitions.
- Tests.
- Documentation.
- Relevant symbols, functions, classes or interfaces.
- Requirements identifiers.

Include source locations and line references where practical.

Distinguish evidence confidence using:

- `verified`
- `documented`
- `inferred`
- `unknown`

Never fabricate source references.

### 7.1 Educational explanations

The application must teach the reviewer about the system.

For significant questions, explain:

- The relevant concepts.
- How they apply to this project.
- Why the current approach matters.
- What alternatives mean in practical terms.
- The consequences of each choice.

Do not assume the reviewer knows every technical term.

Provide contextual explanations rather than generic textbook descriptions.

### 7.2 Visualisations

Use illustrations whenever they materially improve understanding.

Support:

- System architecture diagrams.
- Component diagrams.
- Dependency diagrams.
- Sequence diagrams.
- Data-flow diagrams.
- State machines.
- Lifecycle diagrams.
- Deployment diagrams.
- Decision comparison diagrams.
- Error and recovery flows.

Use Mermaid wherever appropriate.

Generate diagrams from actual project findings, not generic templates.

Where useful, provide comparative diagrams showing the existing architecture against recommended alternatives.

Include explanatory text and meaningful labels.

The application should support Mermaid rendering and should ideally vendor its rendering dependencies for offline operation.

### 7.3 Code exploration

Provide direct source references for questions.

Where supported by the browser and environment, allow the reviewer to open relevant files or code excerpts.

At minimum, display file paths, symbols and line references so the reviewer can find the implementation easily.

---

# 8. Interactive HTML application

Generate a clean, professional, responsive HTML application.

The application should be a lightweight review interface, not a permanent project management platform.

Preferred implementation:

- HTML5.
- CSS.
- Vanilla JavaScript.
- Mermaid.js.
- js-yaml or an equivalent YAML library.
- Browser local storage for recovery and autosave.

Avoid unnecessary frameworks, servers and databases.

The application should be usable without requiring a complicated build process.

Where practical, bundle dependencies locally.

### 8.1 Navigation

Provide:

- Domain navigation.
- Section navigation.
- Question navigation.
- Search.
- Progress indicators.
- Unresolved decision indicators.
- Expansion request indicators.
- Review status.

### 8.2 Review dashboard

Show:

- Overall review progress.
- Questions reviewed.
- Decisions approved.
- Decisions pending.
- Questions requiring further investigation.
- Unresolved conflicts.
- Expansion requests.
- Domain-level completion.

Clearly distinguish:

- Reviewed.
- Approved.
- Implemented.

These are different states.

### 8.3 Question interface

Present each question with:

- Context.
- Current implementation.
- Evidence.
- Alternatives.
- Recommendation.
- Trade-offs.
- Diagrams.
- Decision controls.
- Comments.

Keep the interface readable and avoid excessive information density.

Provide collapsible detailed explanations where appropriate.

### 8.4 Persistence

Autosave responses.

Provide reliable import and export of YAML.

Protect against accidental data loss.

Display the current review version and last successful save state.

Do not assume browser local storage is sufficient as the sole permanent storage mechanism.

The user must be able to export the complete review specification at any time.

### 8.5 Technical limitations

A standalone browser application cannot arbitrarily overwrite local filesystem files.

Implement a reliable file-based workflow using downloadable YAML and import functionality.

Where supported, optionally provide File System Access API integration.

Do not make the core AIR workflow dependent on this API.

---

# 9. AIR YAML specification

Create a formal, versioned YAML data model.

The YAML file is a central AIR artefact, not merely an export of UI selections.

It must support:

- Project metadata.
- Review metadata.
- Schema version.
- Review version.
- Domains.
- Sections.
- Questions.
- Current implementation.
- Evidence.
- Documented intention.
- Inferred rationale.
- Confidence.
- Available options.
- Agent recommendations.
- Human decisions.
- Additional requirements.
- Consequences.
- Dependencies.
- Related requirements.
- Related components.
- Review status.
- Approval status.
- Review evolution requests.
- Version history.
- Change reports.
- Refactoring implications.
- Implementation verification.

### 9.1 Decision structure

A decision should conceptually contain:

- Stable ID.
- Domain.
- Title.
- Current state.
- Evidence.
- Documented intention.
- Inferred rationale.
- Confidence.
- Options.
- Recommendation.
- User decision.
- Additional requirements.
- Decision rationale.
- Consequences.
- Affected components.
- Affected requirements.
- Related decisions.
- Review status.
- Approval status.

### 9.2 Decision dispositions

Support at least:

- `accept_existing`
- `change_to_option`
- `custom_solution`
- `defer`
- `not_applicable`
- `requires_investigation`

Never interpret an unanswered question as approval.

### 9.3 Schema validation

Create a machine-readable schema, preferably JSON Schema, alongside the YAML specification.

Provide validation procedures that check:

- Required fields.
- Valid identifiers.
- Valid status values.
- Referential integrity.
- Unique decision identifiers.
- Valid relationships.
- Review state consistency.
- Decision completeness.
- Expansion request integrity.

Include schema versioning and migration procedures.

### 9.4 Example YAML

Include realistic example YAML in the skill documentation.

The example should demonstrate:

- Current implementation.
- Evidence.
- Recommendation.
- Human decision.
- Deferred decisions.
- Related requirements.
- Dependencies.
- Expansion requests.

Do not make the schema unnecessarily rigid. It must accommodate different project types and additional domains.

---

# 10. AIR Review Evolution Cycle

This is a fundamental capability and must receive particular implementation attention.

The initial questionnaire will not always be complete.

During review, the human may discover:

- Missing architectural domains.
- Insufficient question depth.
- Missing implementation details.
- Missing diagrams.
- Incorrect descriptions.
- Inadequate evidence.
- Contradictory findings.
- New questions that require investigation.

The human must be able to request these changes directly from the HTML application.

Introduce a formal concept called an **AIR Expansion Request**.

### 10.1 Expansion request interface

Provide a dedicated section in the HTML application.

The reviewer should be able to describe naturally what is missing.

Support these request categories:

- `add_domain`
- `add_section`
- `add_questions`
- `expand_question`
- `investigate`
- `add_visualisation`
- `revise_question`
- `correct_finding`
- `resolve_conflict`
- `other`

The human should not be required to understand these technical classifications.

The agent may classify the natural-language request.

Each request should include:

- Unique ID.
- Request type.
- Priority.
- Title.
- Description.
- Target domain.
- Target question, if applicable.
- Required coverage, if specified.
- Requested investigation.
- Expected outputs.
- Creation time.
- Processing status.
- Agent response.
- Review impact.
- Resolution status.

### 10.2 Agent-driven expansion discovery

Do not require the human to know precisely which technical questions are missing.

For example, the human might simply write:

"The resource management examination is insufficient."

The expansion agent should independently investigate the project and determine whether additional questions are needed concerning:

- Resource allocation.
- Resource ownership.
- Lifecycle management.
- Cleanup.
- Failure recovery.
- Memory management.
- File handles.
- Hardware resources.

It should identify the appropriate expansion and explain what it proposes to add.

### 10.3 Review freeze

Submitting an expansion request must support a formal review freeze.

The lifecycle should be:

1. Review in progress.
2. Expansion request submitted.
3. Freeze requested.
4. Review frozen.
5. Handover package exported.
6. Agent processes expansion.
7. New questionnaire generated.
8. Regeneration validated.
9. Review resumed.

Once frozen:

- Decision editing is disabled.
- Existing answers are preserved.
- Expansion requests remain available.
- The review state is exported.
- No decisions may be silently changed.

Allow multiple expansion requests to accumulate before a single regeneration cycle.

Provide a clear dashboard indicator showing outstanding requests.

### 10.4 Expansion YAML

Include a dedicated `review_evolution` section in the canonical review YAML.

Example:

```
review_evolution:
  evolution_version: "1.0"
  status: expansion_requested

  expansion_requests:
    - id: AIR-EXP-001
      type: expand_question
      priority: high

      target:
        domain: concurrency
        question_id: CONC-001

      request:
        title: Expand concurrency examination
        description: >
          The current review does not adequately
          examine thread ownership and race conditions.

        required_coverage:
          - Thread ownership
          - Shared-state management
          - Synchronisation
          - Race conditions
          - Deadlock prevention
          - Thread safety testing

      requested_actions:
        - investigate_existing_implementation
        - identify_missing_questions
        - generate_additional_questions
        - generate_relevant_diagrams

      processing:
        status: pending
        agent_response: null

      review_impact:
        questionnaire_update_required: true
        existing_answers_must_be_preserved: true
        new_questions_require_approval: true
```

The schema must support all request categories, not just the example.

### 10.5 Handover package

Generate a handover package containing:

- Complete AIR review YAML.
- Expansion requests.
- Review version.
- Schema version.
- Integrity information.
- Instructions for the regeneration agent.

A separate manifest may be generated if beneficial.

The package must be sufficient to resume processing without requiring the agent to reconstruct the review from chat history.

### 10.6 Regeneration agent workflow

The regeneration agent must:

1. Read the complete current review specification.
2. Validate its schema and integrity.
3. Read all outstanding expansion requests.
4. Re-examine relevant source code and documentation.
5. Investigate each request independently.
6. Identify related architectural areas.
7. Discover additional questions where necessary.
8. Generate additional explanations and diagrams.
9. Update the questionnaire.
10. Preserve existing questions and answers.
11. Update YAML.
12. Increment the review version.
13. Generate a change report.
14. Validate the new application and YAML.
15. Return the regenerated application for human review.

The regenerated application must be a continuation of the previous review, not a replacement review.

### 10.7 Versioning

Use semantic-style review versions, such as:

- AIR v1.0: Initial review.
- AIR v1.1: Additional concurrency questions.
- AIR v1.2: New resource lifecycle domain.
- AIR v1.3: Revised error-handling examination.

Maintain stable question identifiers.

If a question is modified without materially changing the underlying decision, preserve its identifier.

If its meaning changes materially, create a new question and mark the previous question as superseded.

Never silently discard answers.

### 10.8 Change reports

Every regeneration must produce a report containing:

- Questions added.
- Questions modified.
- Questions superseded.
- Questions removed, if explicitly justified.
- Diagrams added or modified.
- Evidence added.
- Existing answers preserved.
- Decisions requiring renewed approval.
- Outstanding expansion requests.
- New issues discovered.

### 10.9 Expansion versus correction

Distinguish between:

- Expansion: Missing or insufficient review coverage.
- Correction: Incorrect findings or descriptions.
- Investigation: Unknown implementation details.
- Decision revision: Human changes an existing decision.

Not every issue requires regenerating the entire questionnaire.

Support targeted updates where appropriate, but retain the same preservation and validation requirements.

---

# 11. Uncertainty register

AIR must maintain a dedicated uncertainty register.

The agent should identify subjects it cannot confidently explain or verify.

Examples:

- Unclear component responsibilities.
- Unknown reasons for particular design choices.
- Unexplained dependencies.
- Contradictory configuration mechanisms.
- Inconsistent interface contracts.
- Unverified runtime assumptions.
- Missing requirements.
- Insufficient test coverage.

Each uncertainty should have:

- Unique ID.
- Description.
- Related domain.
- Evidence examined.
- Confidence.
- Potential impact.
- Recommended investigation.
- Resolution status.

Unknowns must be visible to the human reviewer.

They must not be hidden simply because the agent wants to produce a complete questionnaire.

---

# 12. Decision impact analysis

Decisions must be linked to related decisions and architectural dependencies.

When the reviewer changes a significant decision, identify potentially affected areas.

For example, changing the concurrency model may affect:

- Shared data ownership.
- Synchronisation.
- Message passing.
- Resource lifecycle.
- Error handling.
- Performance.
- Testing.

The application should display these relationships and warn the reviewer about possible inconsistencies.

The agent should also identify decisions that may need reconsideration.

Do not automatically change dependent decisions without human approval.

---

# 13. Architecture comparison mode

For major architectural decisions, provide a comparison mode.

Where appropriate, compare:

1. Existing architecture.
2. Agent-recommended architecture.
3. Alternative architecture.

Show:

- Architecture diagrams.
- Component responsibilities.
- Dependency relationships.
- Data flow.
- Advantages.
- Disadvantages.
- Operational implications.
- Implementation complexity.
- Migration implications.
- Long-term maintainability.

Keep comparisons specific to the project.

Do not generate meaningless alternatives just to provide three choices.

---

# 14. Knowledge testing

Include an optional knowledge assessment capability.

At the end of significant domains, generate questions that test whether the reviewer understands the actual system.

Examples:

- What happens when component A fails while component B is processing a request?
- Which components must change if the underlying storage implementation is replaced?
- Where is the lifecycle of a particular resource managed?
- What happens if a particular external dependency becomes unavailable?
- Which components are responsible for validating incoming data?

Provide:

- The question.
- Expected answer.
- Explanation.
- Relevant source references.
- Optional user response.
- Assessment feedback.

This capability is intended to develop the human's mental model, not to impose a formal examination or gatekeep review completion.

---

# 15. Review completion and reporting

Provide a final AIR review report containing:

- Project overview.
- Discovered architecture.
- Key design decisions.
- Approved decisions.
- Deferred decisions.
- Rejected existing decisions.
- Major recommended changes.
- Uncertainty register.
- Technical debt.
- Architectural risks.
- Requirements and verification gaps.
- Review coverage.
- Outstanding issues.
- Refactoring priorities.

Distinguish clearly between findings, recommendations and human-approved decisions.

The report must never imply that unresolved decisions have been approved.

---

# 16. Refactoring handover contract

The approved AIR YAML must be suitable for use as the input to a separate refactoring agent.

Define a clear handover contract.

The implementation agent must treat the approved specification as the authoritative target.

However, it must not blindly execute contradictory instructions.

Before implementation, it must:

- Validate the specification.
- Identify contradictions.
- Identify unresolved dependencies.
- Identify migration risks.
- Identify requirements that may be affected.
- Identify missing implementation details.
- Identify any decision that cannot be implemented as specified.

It must produce an implementation plan and obtain approval.

During implementation:

- Maintain requirements traceability.
- Update tests.
- Update documentation.
- Preserve existing functionality unless explicitly changed.
- Record deviations.
- Verify architectural decisions.

After implementation, generate a conformance report mapping approved decisions to actual implementation evidence.

AIR should define this contract without unnecessarily embedding the entire implementation/refactoring methodology into the initial review workflow.

---

# 17. Non-functional requirements for AIR itself

The skill must be:

### Portable

Usable across different AI coding agents and software projects.

### Modular

Separate methodology, schemas, workflows, templates and reference documentation.

### Extensible

Support new domains, question types and project-specific requirements.

### Evidence-based

Never invent implementation details, rationale or source references.

### Versioned

Version the skill, YAML schema and individual reviews independently.

### Recoverable

Prevent accidental loss of review answers and expansion requests.

### Deterministic where practical

Repeated processing of the same input should preserve stable identifiers and existing approved data.

### Human-controlled

No silent approval or modification of architectural decisions.

### Offline-capable

The generated HTML application should work offline wherever practical.

### Maintainable

Avoid unnecessary dependencies and excessive complexity.

### Auditable

Preserve decision history, expansion history and implementation changes.

---

# 18. Skill documentation and usage instructions

The skill must include clear instructions for invoking AIR.

It should explain:

- How to initiate a new review.
- How to specify the project repository.
- How to initiate a continuation review.
- How to resume after an expansion cycle.
- How to validate a review YAML.
- How to produce a final decision specification.
- How to hand over the specification for refactoring.

Provide examples of natural-language invocations.

The user should not need to memorise a long command syntax.

The skill should be discoverable and self-explanatory.

---

# 19. Implementation approach

Do not attempt to build the entire capability in one uncontrolled operation.

Use a structured implementation process.

### Step 1: Inspect the environment

Examine:

- Repository structure.
- Installed agent skill conventions.
- Available tools.
- Available development dependencies.
- Existing project conventions.

Determine the appropriate location and format for the skill.

### Step 2: Design AIR architecture

Define:

- Skill structure.
- Methodology structure.
- YAML schema.
- Question data model.
- Review lifecycle.
- Expansion lifecycle.
- HTML application architecture.
- Validation approach.

Document significant design decisions.

### Step 3: Implement the foundational skill

Create the skill entry point and modular reference documentation.

Implement the core workflows and schemas.

### Step 4: Implement the HTML review application

Create reusable templates and assets.

Implement:

- Navigation.
- Question presentation.
- Decision controls.
- Diagrams.
- Autosave.
- YAML import/export.
- Review dashboard.
- Expansion requests.
- Freeze and handover.
- Regeneration support.

### Step 5: Implement validation

Create automated validation for:

- YAML schema.
- Unique identifiers.
- Referential integrity.
- Decision states.
- Expansion requests.
- Version transitions.
- Answer preservation.
- Review lifecycle.
- Application integrity.

### Step 6: Create realistic examples

Build an example AIR review using a representative software project or a deliberately constructed sample project.

Demonstrate:

- Initial reconnaissance.
- Question generation.
- Preselected existing choices.
- Human decisions.
- Expansion requests.
- Review freezing.
- Regeneration.
- Answer preservation.
- Final approval.
- Refactoring handover.

### Step 7: Test the complete lifecycle

Do not stop at testing whether the HTML page renders.

Test an entire AIR cycle, including at least one expansion and regeneration cycle.

Specifically verify that:

- Existing decisions survive regeneration.
- Existing identifiers remain stable.
- New questions are correctly added.
- Expansion requests are resolved or explicitly left open.
- YAML remains valid.
- The review can resume correctly.
- The final specification can be consumed by a separate agent.

### Step 8: Document and deliver

Produce:

- Completed AIR skill.
- Architecture documentation for AIR itself.
- YAML schema.
- HTML application templates.
- Examples.
- Automated tests.
- Usage instructions.
- Known limitations.

---

# 20. Acceptance criteria

AIR is not complete merely because a skill directory and HTML template have been created.

The following must be demonstrated.

1. The skill can be invoked against an existing software repository.
2. It performs meaningful repository reconnaissance.
3. It distinguishes implementation from documented and inferred intent.
4. It produces evidence-backed findings.
5. It independently evaluates architectural alternatives.
6. It generates project-specific review questions.
7. It preselects the existing implementation where appropriate.
8. It presents meaningful alternatives and recommendations.
9. It generates useful project-specific Mermaid diagrams.
10. It generates a functional interactive HTML application.
11. It supports free-text answers and additional requirements.
12. It persists decisions to valid YAML.
13. It provides review coverage and progress reporting.
14. It maintains an uncertainty register.
15. It supports decision dependencies and impact analysis.
16. It supports knowledge testing.
17. It allows expansion requests from within the HTML application.
18. It supports formal review freezing.
19. It generates a usable expansion handover package.
20. It supports agent-driven expansion discovery.
21. It regenerates the questionnaire without losing existing answers.
22. It preserves stable identifiers and maintains version history.
23. It generates regeneration change reports.
24. It validates regenerated applications and YAML.
25. It produces a final approved decision specification.
26. It defines a clear refactoring handover contract.
27. It supports subsequent implementation conformance verification.
28. It has automated tests demonstrating the complete lifecycle.

Provide a traceability matrix mapping these acceptance criteria to implementation artefacts and tests.

---

# 21. Final instructions

Approach this as the creation of a reusable engineering capability, not a quick prompt-writing exercise.

Prioritise methodological quality, completeness, consistency and long-term maintainability.

The most important outcome is that AIR must reliably help a human develop a deep understanding of a software system and deliberately establish the architecture and implementation they want.

The interactive questionnaire is the means of achieving that outcome, not the ultimate product.

The YAML specification is the formal record of the resulting decisions.

The expansion mechanism ensures the examination can evolve when gaps are discovered.

The refactoring handover ensures the decisions can be translated into a real implementation.

**AIR must ultimately establish a continuous, traceable relationship between what a software project currently is, what its human owner understands, what its human owner wants it to become, and what is actually implemented.**

Begin by inspecting the environment and designing the skill architecture. Present the proposed structure and significant design decisions before proceeding with implementation.

Do not silently omit requirements because of implementation complexity. If something cannot be implemented in the current environment, document the limitation and provide a practical alternative.

Deliver a working, tested and documented AIR skill rather than just a design proposal.

## **A few additional recommendations before you give it to your agent**

There are three architectural decisions embedded in this brief that I think are particularly important.

### **1. Keep the skill, review schema and generated application independently versioned**

These are different products with different lifecycles.

**AIR Skill**

Permanent

Methodology, procedures, agent instructions and templates.

**AIR Schema**

Permanent

The formal data contract for reviews and decisions.

**AIR Review**

Per project

Project findings, questions, decisions and expansion history.

**AIR HTML Application**

Disposable

Generated presentation and interaction layer.

This prevents a change to the HTML application from unnecessarily changing the methodology or breaking old review specifications.

### **2. Make the YAML the source of truth, not the HTML**

This is crucial.

The HTML application should be generated from the YAML specification, and user interactions should update the YAML data model.

Never make the HTML the only place where a decision or expansion request exists.

This makes regeneration, recovery, portability and future integrations much easier.

I'd also recommend atomic exports and integrity checks so that an incomplete save cannot silently corrupt a review.

### **3. Don't let AIR become too dependent on multi-agent orchestration**

The brief supports specialist agents, but AIR should work perfectly well with one capable coding agent.

A skill should define responsibilities and workflows, not assume that every AI platform supports the same agent orchestration mechanisms.

That will make AIR considerably more portable.

## **My suggested next step after implementation**

Once your coding agent has built AIR, I'd test it against one of your existing projects rather than immediately polishing the skill further.

The first real review will almost certainly expose shortcomings in the methodology, question taxonomy and YAML schema.

And that's entirely appropriate: AIR should itself be developed using the same philosophy it imposes on other projects.

**AIR should be capable of examining and evolving AIR.**
