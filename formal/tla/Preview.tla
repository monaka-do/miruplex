-------------------------- MODULE Preview --------------------------
EXTENDS Naturals, FiniteSets

CONSTANTS EarlyRelease, IgnoreOverlap, IgnoreCancel
VARIABLES ticket, phase, shown, pending, failed, cancelled, lease, reserved
vars == <<ticket, phase, shown, pending, failed, cancelled, lease, reserved>>

\* One budget unit is 10 MiB in this example. Fixed WASM is already deducted.
\* Slide 0 is already visible. Two requests compete with the current display.
Cost(i) == CASE i = 0 -> 6 [] i = 1 -> 4 [] i = 2 -> 5
Budget == 10
Decoders == {1, 2}
Displayed == IF shown = 3 THEN 0 ELSE Cost(shown)
Init ==
  /\ ticket = 1 /\ phase = "idle" /\ shown = 0
  /\ pending = {} /\ failed = FALSE /\ cancelled = FALSE
  /\ lease = FALSE /\ reserved = 0

Start ==
  /\ phase = "idle"
  /\ LET fits == (IF IgnoreOverlap THEN 0 ELSE Displayed) + Cost(ticket) <= Budget
     IN /\ phase' = IF fits THEN "busy" ELSE "rejected"
        /\ pending' = IF fits THEN Decoders ELSE {}
        /\ reserved' = IF fits THEN Cost(ticket) ELSE 0
        /\ lease' = fits
  /\ UNCHANGED <<ticket, shown, failed, cancelled>>

Cancel ==
  /\ phase = "busy" /\ ~cancelled
  /\ cancelled' = TRUE
  /\ UNCHANGED <<ticket, phase, shown, pending, failed, lease, reserved>>

Decode(i, ok) ==
  /\ phase = "busy" /\ i \in pending
  /\ pending' = pending \ {i}
  /\ failed' = (failed \/ ~ok)
  /\ IF EarlyRelease /\ ~ok
     THEN /\ lease' = FALSE /\ reserved' = 0
     ELSE UNCHANGED <<lease, reserved>>
  /\ UNCHANGED <<ticket, phase, shown, cancelled>>

Finish ==
  /\ phase = "busy" /\ pending = {}
  /\ phase' = "finished"
  /\ shown' = IF failed \/ (cancelled /\ ~IgnoreCancel) THEN shown ELSE ticket
  /\ lease' = FALSE /\ reserved' = 0
  /\ UNCHANGED <<ticket, failed, cancelled, pending>>

Advance ==
  /\ phase \in {"finished","rejected"}
  /\ IF ticket = 1
     THEN /\ ticket' = 2 /\ phase' = "idle" /\ shown' = shown
     ELSE /\ ticket' = ticket /\ phase' = "disposed" /\ shown' = 3
  /\ cancelled' = FALSE /\ failed' = FALSE
  /\ UNCHANGED <<pending, lease, reserved>>

Step == Start \/ Cancel \/ Finish \/ Advance \/
        (\E i \in Decoders, ok \in BOOLEAN : Decode(i,ok))
Next == Step \/ (phase = "disposed" /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step)

LeaseSafe == pending # {} => lease /\ reserved = Cost(ticket)
WithinBudget == Displayed + reserved <= Budget
NoLeak == phase # "busy" => ~lease /\ reserved = 0 /\ pending = {}
NoStale == phase = "finished" => ((shown = ticket) <=> (~failed /\ ~cancelled))
OldProtected == [][shown' # shown =>
  (phase' = "disposed" \/ (phase = "busy" /\ pending = {} /\ ~cancelled /\ ~failed))]_vars
Drains == <>(phase = "disposed" /\ reserved = 0 /\ ~lease /\ Displayed = 0)
====================================================================
