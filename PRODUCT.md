# Lecturer Agent

Lecturer Agent is a course-scoped teaching workspace for university lecturers. Module 1 helps a lecturer manage a course and decide what to teach next. The Teaching Decision Desk connects a suggested intervention to the evidence and concepts that informed it.

## Platform

web

## Stack

React, TypeScript and Vite for the shared frontend. FastAPI, SQLAlchemy and Alembic for the shared backend. SQLite is the local development database.

## Users and core work

A lecturer moves between course planning and teaching decisions. They can manage courses, weekly topics and learning objectives, and inspect evidence-based recommendations before deciding how to follow up.

## Durable constraints

- Keep evidence, interpretation and suggested actions distinguishable.
- Label fictional learning data, estimates and recommendations at the point of use.
- Require explicit lecturer approval for mission publication and academic policy changes.
- Respect course-scoped authorization and private student conversations. Keep AI assistance disabled in official assessments.
- Keep evidence-based review, optional AI interpretation, and academic record changes separate.
- Give the lecturer a private, read-only course assistant with traceable sources. Retain course isolation across conversations and disclose when a model or source is unavailable.
- Keep Ollama on loopback. Show only the validated final answer, and distinguish course evidence from general knowledge and teaching suggestions.
- Preserve the shared frontend, backend and migration history across modules.
