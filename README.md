# AI Student Support Assistant

**A product management case study** · AI customer support for an online learning platform

> **Concept project.** This is a practice scenario I worked through to build product management skills. It is not real client or employer work, and no real company, customer, or data is involved.

**Author:** Francesca Djoufack · [github.com/FrannyBrave](https://github.com/FrannyBrave)

---

## At a glance

| | |
|---|---|
| **Problem** | Students wait two to three days for support, often past their deadlines |
| **Main user** | Students (most urgent problems) |
| **Buyer** | Head of IT or director of online learning |
| **Version one** | Automatic password resets, answers to common how-to questions, handoff to a human |
| **Key call** | Swapped the quiz-submission check for how-to answers: easier to build, and they cover the most tickets |
| **Headline metrics** | Response time, resolution rate, handoff quality and student satisfaction (product); renewal (business) |

**Contents:** [Context](#context) · [Users](#users) · [Problem statement](#problem-statement) · [Validating the problem](#validating-the-problem) · [Edge cases and acceptance criteria](#edge-cases-and-acceptance-criteria) · [Version one scope](#version-one-scope) · [Trade-offs](#trade-offs) · [Security and privacy](#security-and-privacy) · [Success metrics](#success-metrics) · [Launch plan](#launch-plan) · [Go-to-market](#go-to-market) · [Workflow: before and after](#workflow-before-and-after) · [What this case demonstrates](#what-this-case-demonstrates)

---

## Context

An online learning platform is used by schools and universities. Teachers build courses on it, and students log in to watch lessons, submit assignments and take quizzes.

The support team is overwhelmed. Tickets spike at the start of each semester and during exam weeks, and replies now take two to three days. Most tickets are the same few questions: password resets, "I can't find my assignment," "my quiz won't submit," and "how do I add students to my course?" Leadership wants to know whether an AI assistant could help.

## Users

Three groups are involved, and each one struggles differently:

- **Students:** can't find an assignment, or a quiz won't submit. These problems are often tied to a deadline.
- **Teachers:** need help with course setup, such as adding students to a course or adding a new course.
- **Support team:** faces a growing queue and can't get to every ticket quickly.

**Focus: students first.** Their problems are the most urgent. A quiz that won't submit before a deadline can't wait two days, while a teacher setting up a course can usually wait a day.

## Problem statement

Students need a way to get help quickly when something blocks their work, because today support takes two to three days to reply, which leads to missed deadlines and a lot of frustration.

## Validating the problem

Before building anything, I would prove the problem is real and that an AI assistant could actually help.

**From the support team:** how many tickets typically sit in the queue, and what's in them. If most tickets are the same few questions (password resets, "where's my assignment?"), that's strong evidence an AI assistant can take real load off the team.

**From students:** questions about real, recent events rather than opinions:

- *"Tell me about the last time you got stuck on the platform. What happened?"*
- *"Was it about a quiz, an assignment or your course?"*
- *"How long did you have to wait to get help?"*
- *"What did you do while you waited?"* (Did they email the teacher, ask a friend, or give up?)

## Edge cases and acceptance criteria

The AI should not answer every question on its own. Some questions need a human because the AI can't verify the details or shouldn't be making the call:

- Questions about a student's own grades or specific quiz results
- Requests for a deadline extension
- Grade disputes
- A student who sounds very upset or stressed

**Key decision:** when the AI hits one of these, it doesn't guess. It flags the question and hands off to a human, passing the full conversation along so the student doesn't have to explain everything again.

**Human handoff**
> **Given** a student asks about their grades, a deadline extension or anything the AI can't verify, **when** the AI detects it, **then** it hands off to a human support agent and passes the full conversation along, so the student doesn't have to repeat themselves.

## Version one scope

**In version one:**

1. **Reset passwords automatically.** A common, simple request that students can resolve in minutes.
2. **Answer common how-to questions,** such as "where's my assignment?" These make up most of the ticket volume, so they take the biggest load off support.
3. **Hand off to a human.** The safety net for anything the AI can't verify.

**Later on the roadmap:** checking whether a quiz submission actually went through, handling teacher questions, and supporting multiple languages.

**How the scope changed:** I first chose the quiz-submission check. Checking submissions means connecting to the quiz system, which is harder to build. I swapped it for common how-to questions, which are easier to build and cover the most tickets: high impact, low effort.

## Trade-offs

**Cautious vs. confident AI.** I chose cautious. The AI hands off to a human whenever it's unsure. Giving a student wrong information, like telling them a quiz submitted when it didn't, is a greater risk than a short wait for a human.

**The cost:** if the AI hands off too often, support stays overloaded. After launch, I'd track how many handed-off tickets the AI could have answered itself, and loosen the rules carefully based on that data, so it doesn't route everything to humans.

## Security and privacy

The AI talks with students, some of whom are minors, and student records are protected by FERPA in the US. The product needs:

- **Data confidentiality and protection** for all student information
- **Encryption** of data at rest and in transit
- **Role-based access,** so students, teachers and support agents each see only what they need
- **Audit trail** of who viewed or changed student records
- **Identity through the platform login:** the assistant lives inside the platform, so the student is already signed in. The AI uses that login and only shows the student their own information. A name and email alone are too easy for someone else to know.
- **Password resets by email on file:** since the student is locked out, the reset link goes to the email address already on their account
- **No training on student conversations:** student chats are never used to train the AI model

## Success metrics

- **Response time:** how fast a student gets help, from two to three days down to minutes
- **Resolution rate:** the share of questions the AI solves on its own, which means fewer tickets in the queue
- **Handoff quality:** students reach a human smoothly when they need one, with the full conversation passed along
- **Student satisfaction:** protects against a trap where the AI looks like it's "resolving" questions while students actually give up in frustration

## Launch plan

1. **Internal testing:** product, engineering and QA test the assistant before any user sees it. The support team joins too, since they know the real questions best. The AI is tested against hundreds of past tickets to see how it would have answered.
2. **Pilot:** a small group of students and teachers tries it during a quiet period, well before exams. If the AI makes mistakes during exam week, students could miss deadlines, which is the very pain we're trying to fix. The goal is to be fully ready before the next big spike.
3. **Full rollout:** goes ahead only when all of these are true:
   - response time is significantly reduced
   - the AI resolves a good share of questions on its own, so fewer tickets sit in the queue
   - handoffs to human agents are smooth
   - students in the pilot are satisfied and aren't giving up in frustration

## Go-to-market

This section treats the assistant as a product sold to schools and universities.

- **Buyer:** the head of IT or the director of online learning, who owns the platform and its budget. The support lead is a key influencer, because she feels the pain every day.
- **Pitch:** students, teachers and support teams are dealing with a huge ticket queue, and students wait days for help, sometimes past their deadlines. This assistant fixes that. The pitch gets stronger with:
  - **proof from the pilot,** for example response time dropping from days to minutes
  - **security reassurance up front,** since IT will ask right away: FERPA-compliant, and student data never trains the AI

**Business metrics**

- **Renewal (headline metric):** whether the school renews its contract
- **Trial-to-paid conversion:** how many schools that trialed it became paying customers
- **Expansion:** whether schools roll it out to other campuses or across their district

## Workflow: before and after

Example: a student's quiz won't submit.

**Before (manual)**

```mermaid
flowchart LR
    A[Student emails support or fills out a form] --> B[Ticket sits in the queue for two to three days]
    B --> C[Agent reads it and asks for more details]
    C --> D[Deadline passes]
```

**After (with the assistant)**

```mermaid
flowchart LR
    A[Student opens the assistant inside the platform, already logged in] --> B{Can the AI verify and answer it?}
    B -- Yes --> C[Password reset or how-to answer in minutes]
    B -- No --> D[Handed to a human with the full conversation attached]
    D --> E[Agent acts right away, before the deadline]
```

| Step | Before (manual) | After (with the assistant) |
|---|---|---|
| 1 | Student emails support or fills out a form | Student opens the assistant inside the platform, already logged in |
| 2 | Ticket sits in the queue for two to three days | Common questions and password resets are solved in minutes |
| 3 | An agent reads it and often has to ask for more details | Quiz or grade issues go straight to a human, with the full conversation attached |
| 4 | Meanwhile, the deadline passes | The agent can act right away, before the deadline |

---

## What this case demonstrates

| PM skill | Where it shows up |
|---|---|
| User and problem definition | [Users](#users), [Problem statement](#problem-statement) |
| Customer discovery | [Validating the problem](#validating-the-problem) |
| Requirements | [Edge cases and acceptance criteria](#edge-cases-and-acceptance-criteria) |
| Prioritization and scoping | [Version one scope](#version-one-scope), [Trade-offs](#trade-offs) |
| Responsible AI and privacy | [Trade-offs](#trade-offs), [Security and privacy](#security-and-privacy) |
| Measurement | [Success metrics](#success-metrics), business metrics in [Go-to-market](#go-to-market) |
| Launch and commercial strategy | [Launch plan](#launch-plan), [Go-to-market](#go-to-market) |

---

*Concept project created for professional development. All scenarios, users, and figures are hypothetical.*
