# Week 3 block 1: definitions, written before any prompt or run

Routes are defined in `starter/routes.py` (ROUTE_DEFINITIONS) by what the
help desk must DO, not by tone.

Convention for the ambiguous cases (decided before measuring):

1. Problem + criticism of its handling -> complaint. The reply has to
   acknowledge the handling first, and a complaint escalates to a person,
   who can also log the fault; a request reply would ignore the criticism.
2. Chasing an earlier report with no dissatisfaction -> status, even if the
   original subject sounds like a request (Q-13 "creation de compte").
3. A fault plus a question about the same fault -> request: the action
   outranks the question.

This is the same convention as `AMBIGUITY_NOTE` in queries.py, so I score
against the shipped gold labels unchanged. Reading all 24 gold labels against
my definitions, 23 follow directly. The borderline one is Q-24 (lift broken +
"who is responsible" + "last time it took a month"): the criticism is about a
*previous* incident, not the handling of this report, so under rule 1 it
stays a request, as gold says. A reader who counts any past criticism as
"handling" would call it a complaint; that is where my wording is weakest.
