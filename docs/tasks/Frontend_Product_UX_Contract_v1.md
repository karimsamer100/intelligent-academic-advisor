# Intelligent Academic Advisor — Frontend Product & UX Contract

**Version:** 1.0  
**Status:** Working Product Contract  
**Frontend Owner:** Youssef  
**Project:** Local Intelligent Academic Advisor  
**Scope:** Frontend Foundation, Student Experience, Advisor Experience, and future-ready lightweight administration  
**Implementation Mode:** Frontend-first using mock data and stable frontend contracts until final backend/orchestration integration is ready

---

# 1. Purpose of This Contract

This document defines the **product and UX rules** that the frontend should respect.

It is **not** a pixel-perfect design specification.

It does not decide:

- exact colors;
- exact spacing;
- exact animation implementation;
- exact component library;
- exact sidebar design;
- exact card layout;
- exact responsive breakpoint strategy;
- exact onboarding field order;
- exact visual representation of every data point.

Those decisions belong to the frontend implementation and may be refined by the frontend owner.

The goal of this contract is to make sure the frontend represents the **same product idea** regardless of the chosen visual execution.

---

# 2. Decision Labels

Every requirement in this document should be interpreted using these labels.

## LOCKED

A product rule that the frontend should follow.

The visual implementation may vary, but the behavior or product principle should remain.

## GUIDELINE

A preferred product direction.

The frontend owner may improve or adapt the implementation if a better UX is found.

## OPTIONAL / EXPLORE

A useful idea that may be tested during implementation but is not required.

## OUT OF SCOPE FOR NOW

Do not spend significant frontend time on this until the team explicitly expands the scope.

---

# 3. Core Product Identity — LOCKED

The product is a:

> **Personal Academic Advisor platform**

It is not intended to feel like:

- a generic chatbot;
- a university SIS clone;
- an old administrative portal;
- an AI demo;
- a futuristic AI startup template.

The student should feel that the system understands their academic situation and provides a personalized academic experience.

The AI conversation is an important interaction method, but **the product is larger than the chat**.

The interface should communicate:

- academic guidance;
- personalization;
- clarity;
- professionalism;
- trust;
- simplicity.

---

# 4. Visual Product Direction — LOCKED

The frontend should look like a:

> **Modern, clean, professional academic product**

Avoid making the product visually scream "AI".

Do not default to common AI-product clichés such as:

- blue-purple AI gradients everywhere;
- glowing AI orbs;
- excessive neon;
- excessive glassmorphism;
- robot graphics;
- sparkle icons on every AI action;
- dark futuristic "AI assistant" styling;
- generic AI SaaS landing-page aesthetics.

The AI capability should feel **integrated naturally into the academic product**, not be the visual identity of the product.

The frontend owner has freedom to create the visual system as long as this principle is respected.

---

# 5. Product Simplicity — LOCKED

The product should feel simple even though the academic system behind it is complex.

Do not expose backend complexity directly to the user.

Avoid:

- crowded dashboards;
- too many widgets;
- unnecessary charts;
- excessive technical information;
- showing every possible academic metric at once.

The student should understand the main interface quickly.

---

# 6. Student Home Experience — LOCKED

The main Student entry experience should be **Home**.

Home is not intended to be a traditional heavy dashboard.

It should feel more like a personalized academic starting surface.

Typical information may include:

- personalized greeting;
- student name;
- current GPA;
- earned / completed credits;
- regulation;
- academic level or similar context;
- a small amount of useful academic status information.

The amount of information should remain intentionally limited.

The primary interaction on Home should be the Academic Advisor input/composer.

The overall feeling should be similar to:

```text
Personal academic context
        +
Simple academic snapshot
        +
Ask your Academic Advisor
```

---

# 7. Home → Advisor Conversation Transition — LOCKED

Home and the Academic Advisor conversation should feel like **one continuous experience**.

When the student starts a message from Home:

- the interface should transition naturally into the conversation;
- the transition should feel smooth;
- the user should not feel like they were sent into a completely unrelated product or page.

The exact implementation is **not locked**.

Possible implementations may use:

- scrolling;
- layout transformation;
- route transitions;
- animated state changes;
- other frontend techniques.

The frontend owner should choose the approach that produces the best UX.

The contract defines the **experience**, not the animation mechanics.

---

# 8. Home Behavior During an Active Conversation — LOCKED

If the student already has an active conversation and navigates elsewhere in the product, returning to **Home** should normally return them to the active Advisor conversation.

Home should not unnecessarily reset the student back to the initial greeting screen every time.

The initial Home state is mainly for:

- a fresh session;
- a new conversation;
- a user who has not yet started the current conversation.

---

# 9. AI Advisor Interaction — LOCKED

The Advisor interaction should support natural free-form conversation.

The student should be able to type academic questions naturally without being forced through forms for normal advising interaction.

The chat interface may resemble familiar modern messaging patterns, including:

- text input;
- send action;
- optional microphone / dictation control;
- modern message flow.

However, the product should not simply copy ChatGPT visually.

The surrounding product identity must remain academic.

---

# 10. Suggested Advisor Actions — OPTIONAL / EXPLORE

The frontend may later experiment with suggested actions such as:

- Plan my next semester
- Can I take this course?
- Check my degree progress
- Compare courses
- What happens if I delay a course?
- Explain an academic rule
- Check UEL progress

These are not currently required.

The frontend owner may test whether they improve first-use discoverability without cluttering the Home experience.

---

# 11. Student Navigation — LOCKED DIRECTION

The Student navigation should remain simple.

Core areas should include approximately:

- **Home**
- **Degree Progress**
- **Academic History**
- **Profile / Account**

Conversation history should be accessible as part of the Advisor/Home experience.

Additional sections may be added only when they clearly improve the product.

Do not create a large navigation structure without a real user need.

---

# 12. Home and Advisor Naming — LOCKED

For the current product direction, **Home** is the primary surface for the Academic Advisor.

A separate main navigation item called "Advisor" is not required.

If the frontend implementation later benefits from a separate Advisor shortcut or control, it may be added, but the product should still preserve the unified Home/Advisor experience.

---

# 13. Conversation Persistence — LOCKED

The student should have persistent academic conversations.

The product should support multiple previous conversations.

A student should be able to:

- access previous conversations;
- continue a previous advising topic;
- rename a conversation;
- delete a conversation.

Conversation titles may be generated automatically.

The student may later edit the generated title.

Archiving is not required for the initial version.

---

# 14. Previous Conversation Experience — LOCKED

The product should not depend on replaying a huge historical transcript as the primary way of continuing academic advising.

When reopening a previous advising conversation, the experience should support a useful **conversation summary/context** so that the student understands what the discussion was about and can continue.

The exact transcript/history strategy is not a frontend decision in this phase.

The frontend only needs to support the UX states required for:

- conversation title;
- summary/context;
- continuation.

---

# 15. Conversation History Placement — GUIDELINE

Conversation history may be presented using:

- sidebar;
- drawer;
- panel;
- dedicated history view;
- another clean navigation pattern.

A ChatGPT-like history sidebar is acceptable if it fits the final design.

The exact UI pattern is intentionally left to the frontend owner.

---

# 16. Automatic Student Context — LOCKED

The Advisor experience should feel personalized.

The user should not have to repeatedly provide basic academic information that already exists in their profile.

The frontend should assume that the system can use available student context such as:

- name;
- regulation;
- program;
- GPA;
- academic history;
- current academic state;
- advisor information when available.

How the backend supplies this context is outside this frontend task.

---

# 17. Missing Student Information — LOCKED UX PRINCIPLE

Missing optional academic information should not unnecessarily block the whole product.

The frontend should support a future flow where:

- the student can continue using the product;
- additional information may be requested when a specific academic question requires it.

Some basic information may still be required during account setup.

The exact mandatory onboarding fields are **not locked in this contract**.

The frontend owner may propose them and confirm with the team.

---

# 18. Student Academic Data Entry — GUIDELINE

The product may support several ways of creating the student's academic profile, including:

- manual entry;
- copy/paste from university SIS data;
- future SIS export/import;
- future direct university integration.

The final data-source strategy is not locked yet.

The frontend should therefore avoid designing the product around only one permanent data-entry method.

---

# 19. Imported / Pasted Academic Data Review — GUIDELINE

If academic data is pasted or imported and automatically extracted, the UX should allow the student to **review the extracted data before confirming it**.

A future flow may look like:

```text
Paste / Import
      ↓
Extracted academic records
      ↓
Student review / correction
      ↓
Confirm
```

The exact extraction implementation is outside the frontend scope.

---

# 20. Student Data Editing — CURRENT PRODUCT DIRECTION

For the current standalone product direction, student academic information may generally be editable by the student.

This is because the current product is not yet assumed to be directly integrated with an authoritative university SIS.

If the system is later integrated with official university data, some academic fields may become read-only.

The frontend should therefore avoid deeply hard-coding permanent edit permissions around one data-source assumption.

---

# 21. Degree Progress — LOCKED

**Degree Progress must be a first-class student page.**

It should not exist only as an answer inside the AI conversation.

The exact visualization is flexible.

The page should help the student understand progress toward program completion.

Possible information may include:

- earned credits;
- remaining credits;
- completed requirements;
- remaining requirements;
- electives;
- graduation project progress;
- zero-credit requirements;
- field training;
- UEL-related progress where relevant.

The frontend should prioritize clarity over displaying every possible detail.

---

# 22. Academic History — LOCKED

The student should have access to their Academic History outside the AI conversation.

The preferred UX direction is:

```text
Simple summary first
      ↓
Expandable detailed history
```

The full history may later contain:

- course attempts;
- grades;
- failed courses;
- repeated courses;
- withdrawals;
- incomplete states;
- current courses.

The frontend should avoid overwhelming the user with the full history by default.

---

# 23. Course Details — OPTIONAL / LATER

A dedicated Course Details page, drawer, or modal may later include:

- course name/code;
- credit hours;
- prerequisites;
- dependents;
- eligibility;
- requirement category;
- source/citation;
- recommended semester.

This is not required to block the first frontend foundation.

---

# 24. Structured Academic Results in Chat — GUIDELINE

Important academic outputs should eventually be presented in a clear structured way rather than only as long text paragraphs.

Examples include:

- semester plans;
- degree progress results;
- course comparisons;
- eligibility results;
- warnings;
- alternatives.

Possible UI representations include:

- cards;
- tables;
- expandable sections;
- structured result blocks.

The exact component design is left to the frontend owner.

---

# 25. Academic Plan Editing — OPTIONAL / LATER

The product may later support interactive plan editing, for example:

- remove a proposed course;
- add another course;
- change desired credit load;
- request a lighter plan;
- compare alternative plans.

This should not be overbuilt in the frontend foundation before the final product flow is validated.

---

# 26. Saved Plans — OPTIONAL / LATER

A future version may support saved academic plans such as:

```text
Spring Plan
Summer Plan
Next Two Semesters
```

A dedicated "My Plans" navigation item is not currently required.

---

# 27. Student Privacy — LOCKED

Normal Student ↔ AI conversations should be treated as private.

The human academic advisor should **not automatically receive full conversation transcripts**.

The product must not make the student feel that every question they ask the system is automatically being monitored by a human advisor.

This is an important trust rule.

---

# 28. Human Advisor Escalation — LOCKED DIRECTION

The product should support escalation to a human academic advisor when needed.

The Advisor should receive a concise academic case summary rather than the complete private AI chat transcript.

A future escalation may include:

- student identity;
- academic context;
- issue summary;
- relevant planning context;
- unresolved academic issue;
- reason for advisor review.

The exact backend escalation logic is outside this task.

---

# 29. Advisor Visibility — LOCKED

The Advisor should only see information that is appropriate for the advising role.

The Advisor experience may include:

- assigned students;
- basic student academic snapshots;
- student progress information;
- cases requiring advisor attention;
- escalated academic issues;
- concise case summaries.

Do not expose complete AI chat history by default.

---

# 30. Advisor Product Direction — LOCKED

The Advisor side should provide real value and should not simply copy the Student interface.

The Advisor's main job is different from the student's.

The Advisor experience should focus on:

```text
Students
+
Cases requiring attention
+
Useful academic snapshots
```

Potential core views include:

### Advisor Home

- assigned students;
- students/cases requiring attention;
- simple advising workload overview.

### Student Academic View

- student identity;
- regulation/program;
- GPA/credits where available;
- degree/progress snapshot;
- current advisor cases.

### Case View

- concise issue summary;
- relevant academic context;
- reason for escalation;
- advisor review/action area.

The exact layout and interaction model are left to the frontend owner.

---

# 31. Student → Advisor Messaging — OUT OF SCOPE FOR NOW

A full internal messaging system between Student and Advisor is not currently required.

Do not build:

- complex inboxes;
- threaded messaging;
- read receipts;
- real-time chat;
- messaging retention features;

unless the team explicitly adds this scope later.

Advisor cases and escalation should be prioritized first.

---

# 32. Notifications — OPTIONAL / LATER

Notifications may later support use cases such as:

- advisor reviewed a case;
- academic profile requires attention;
- an important planning issue exists;
- registration-related reminder.

A full notification center is not currently required.

---

# 33. Admin Role — LIGHTWEIGHT / FUTURE-READY

A lightweight Admin role may exist.

The frontend architecture should not prevent it.

Possible Admin responsibilities may include:

- account/user management;
- role management;
- assigning students to advisors.

Do not build a large administration CMS in the frontend foundation.

Academic data management, RAG document administration, and complex system configuration are not part of the current core frontend requirement.

---

# 34. Roles — LOCKED

The frontend should be designed with role awareness.

Current product roles:

```text
STUDENT
ADVISOR
ADMIN (lightweight)
```

Student and Advisor are the important product experiences.

Admin should remain lightweight unless the scope is expanded later.

---

# 35. Shared Product Design System — LOCKED

Student and Advisor should feel like they belong to the same product.

Use:

- one design language;
- one visual identity;
- consistent components;
- consistent typography;
- consistent interaction patterns.

However, navigation and information hierarchy should change appropriately by role.

Do not simply reuse the Student navigation for the Advisor.

---

# 36. Arabic and English — LOCKED

The product should support:

- Arabic;
- English.

The frontend architecture should support localization from the beginning.

Arabic UI should support RTL properly.

The Advisor conversation should support natural Arabic and English interaction.

The exact language preference UX is flexible.

---

# 37. Responsive Web Application — LOCKED

The frontend must be responsive.

Primary target:

> professional web application that works well across desktop and mobile-sized screens.

The frontend owner should decide the responsive layout behavior.

Conversation history, navigation, academic summaries, and tables should adapt appropriately instead of simply shrinking desktop layouts.

---

# 38. Mobile Considerations — GUIDELINE

On smaller screens, use patterns such as:

- drawers;
- collapsible navigation;
- stacked academic cards;
- mobile-friendly chat composer;
- touch-friendly controls.

Do not force large desktop sidebars or wide academic tables into mobile layouts.

---

# 39. Loading / Error / Empty States — LOCKED

Every major frontend experience must define appropriate states for:

- loading;
- empty;
- error;
- unavailable information.

Do not leave these states as generic blank screens.

Examples:

### Conversation Empty State

No conversation has started.

### Conversation Loading

The Advisor response is being prepared.

### No Academic History

The student has not added academic records yet.

### No Advisor Cases

No items currently require human advisor review.

### Degree Progress Unavailable

Required academic data has not yet been provided.

The frontend should keep these messages useful and calm.

---

# 40. Academic Warnings — LOCKED UX PRINCIPLE

Academic warnings should be visible when relevant without turning the interface into a permanent warning dashboard.

Warnings should be:

- clear;
- contextual;
- understandable;
- visually distinguishable;
- not unnecessarily alarming.

The frontend should not invent academic warnings from frontend logic.

Mock warnings may be used for UI development.

---

# 41. Human Review State — LOCKED UX PRINCIPLE

The frontend must support a clear state for academic situations that require human advisor review.

Do not present unresolved academic situations as confident system decisions.

Possible presentation may include:

```text
Advisor review required
```

with an explanation and appropriate next action.

The exact wording and UI treatment may be refined.

---

# 42. Citations and Academic Evidence — LOCKED DIRECTION

The student-facing product should support showing academic evidence/citations when an answer depends on official academic documents.

Citation UI should remain clean.

A future citation may include:

- source/document title;
- page;
- section.

Do not make raw RAG metadata the primary student experience.

---

# 43. Frontend Must Not Invent Backend Business Logic — LOCKED

The frontend must never independently decide:

- whether a student is eligible for a course;
- whether prerequisites are satisfied;
- whether a semester is academically valid;
- whether the student can graduate;
- whether a student has completed a requirement;
- which academic rule is authoritative;
- whether a human review is academically required.

For frontend development, use mock responses representing these outcomes.

Business rules belong to the backend / Planning Engine.

---

# 44. Frontend Must Not Invent LLM / Prompting Logic — LOCKED

The frontend task does not include:

- prompt engineering;
- LLM routing;
- agent design;
- academic reasoning prompts;
- tool selection logic;
- conversation memory architecture.

The frontend may mock the observable states required to design the UX.

---

# 45. Stable Frontend Contracts / Mock Data — LOCKED

Frontend development should proceed independently using:

- realistic mock student profiles;
- mock academic history;
- mock degree progress;
- mock conversations;
- mock advisor cases;
- mock structured academic results;
- mock loading/error states.

Mocks should represent the product contracts without pretending to implement the academic engine.

Integration can happen later.

---

# 46. Recommended Frontend Development Mindset

The frontend owner should optimize for:

1. clarity;
2. simplicity;
3. academic usefulness;
4. trust;
5. responsive behavior;
6. polished interaction;
7. maintainable reusable components.

Do not optimize for showing the largest possible number of features.

---

# 47. What Is Intentionally Left to the Frontend Owner

The following decisions are intentionally **not locked**:

- framework details unless agreed elsewhere;
- exact component library;
- typography selection;
- color palette;
- sidebar vs alternative navigation pattern;
- exact animation implementation;
- exact Home layout;
- exact dashboard card arrangement;
- exact number of summary cards;
- onboarding page structure;
- mandatory onboarding fields;
- exact conversation history layout;
- exact degree progress visualization;
- exact Academic History table/card design;
- exact Advisor dashboard layout;
- exact mobile navigation;
- exact notification presentation;
- exact empty-state illustrations;
- exact course-detail UI.

The frontend owner should make these decisions professionally and ask the team only when a choice materially changes product behavior or scope.

---

# 48. Initial Student Sitemap — Working Direction

```text
Student
│
├── Home
│   ├── Personal academic snapshot
│   ├── Advisor composer
│   ├── Active conversation
│   └── Conversation history
│
├── Degree Progress
│
├── Academic History
│
└── Profile / Account
```

Potential future additions:

```text
My Plans
Notifications
Course Details
```

Do not add them only for visual completeness.

---

# 49. Initial Advisor Sitemap — Working Direction

```text
Advisor
│
├── Home
│   ├── Cases requiring attention
│   └── Assigned students
│
├── Students
│   └── Student Academic View
│
└── Cases
    └── Advisor Case View
```

Additional features should be added only if they improve the actual advising workflow.

---

# 50. Initial Admin Sitemap — Optional / Lightweight

```text
Admin
│
├── Users
├── Roles
└── Student ↔ Advisor Assignment
```

This should remain lightweight.

---

# 51. Out of Scope for the Frontend Foundation

Do not delay the frontend foundation to build:

- full real backend integration;
- final authentication architecture;
- final SIS integration;
- full direct university integration;
- complete Student ↔ Advisor messaging;
- complex Admin CMS;
- frontend academic rule evaluation;
- prompt engineering;
- LLM orchestration;
- RAG implementation;
- Planning Engine logic;
- advanced notification system;
- exhaustive course management;
- advanced analytics dashboards.

---

# 52. Definition of Done — Frontend Foundation

The frontend foundation is successful when it demonstrates a coherent product where:

1. The product has a clear modern academic identity.
2. Student Home feels personal and simple.
3. The student can naturally start an Advisor conversation from Home.
4. Home transitions cleanly into the conversation experience.
5. Conversation history and continuation are represented.
6. Degree Progress exists as a first-class student view.
7. Academic History exists as a student view.
8. Student profile/context is represented.
9. The Advisor experience has distinct role-aware navigation and views.
10. Advisor cases and assigned students are represented.
11. Normal AI conversations remain private from the human Advisor.
12. Human review/escalation has an appropriate frontend representation.
13. Arabic and English can be supported.
14. Responsive states exist.
15. Loading/error/empty states are designed.
16. Mock data allows the product to be demonstrated without final backend integration.
17. The frontend contains no duplicated academic decision logic.

---

# 53. Final Product Principle

The frontend should make the product feel like:

> **A personal academic advisor and academic planning product that happens to use intelligent AI capabilities — not an AI chatbot with university branding.**

The UI should hide system complexity while making academic guidance, progress, and human-advisor support easy to understand.

The frontend owner is encouraged to improve the visual and interaction design freely as long as the product rules in this contract remain intact.
