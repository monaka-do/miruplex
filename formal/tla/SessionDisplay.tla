---------------------------- MODULE SessionDisplay ----------------------------
EXTENDS SessionIds
\* S1 T02/T06/T10. Keep the original dispatch, stop, accounting and fairness.
\* One face key abstracts the selected page, notice, image and outcome. History
\* counts commits. No claim about DOM pixels, real time or physical reclamation.
VARIABLES face, history, load, pending, last
view == <<face, history, load>>
displayVars == <<allVars, view, pending, last>>
emptyFace == [id |-> <<0,0>>, receipt |-> "none"]
emptyLast == [id |-> <<0,0>>, status |-> "none", result |-> "none"]
blank == <<emptyFace, 0, "none">>
accepted == {"strict", "compatible"}
\* A compatible receipt is provisional until notice validation succeeds.
provisional(x) == IF x="compatible" THEN "rejected" ELSE x
initial == init /\ face=emptyFace /\ history=0 /\ load="none" /\ pending="none" /\ last=emptyLast

Receive ==
    /\ pending' \in accepted \cup {"rejected"}
    /\ load'=IF Fault="EarlyLoad" /\ ~cancel THEN provisional(pending') ELSE load
    /\ UNCHANGED <<face,history,last>>

Complete(ok) ==
    LET commit == ok /\ ~cancel
        status == IF cancel THEN "cancelled" ELSE IF ok THEN "ok" ELSE "refused"
        result == IF cancel THEN "none" ELSE IF ok THEN pending
                  ELSE IF Fault="LostStrict" THEN "rejected" ELSE provisional(pending)
    IN /\ Finish(ok)
       /\ ok => pending \in accepted
       /\ face'=IF commit THEN [id |-> key, receipt |-> pending] ELSE face
       /\ history'=IF commit THEN history+1 ELSE history
       /\ load'=IF commit THEN pending ELSE load
       /\ last'=[id |-> key, status |-> status,
                 result |-> IF Fault="EarlyLoad" THEN load' ELSE result]
       /\ pending'="none"

\* Stop includes close/switch as well as a fatal error. Ignore the diagnostic
\* string; the old generation cannot leave a displayed or pending receipt.
Update ==
    CASE p'="Drain" -> /\ face'=emptyFace /\ history'=0 /\ load'="none" /\ pending'="none"
                         /\ last'=IF p \in active
                               THEN [id |-> key, status |-> "stopped", result |-> "none"]
                               ELSE last
      [] p'="Build" /\ p="Closed" -> last'=emptyLast /\ UNCHANGED <<view,pending>>
      [] p="Output" /\ p'="Prepare" -> Receive
      [] p="Prepare" /\ p'="Ready" -> Complete(TRUE) \/ Complete(FALSE)
      [] OTHER -> UNCHANGED <<view,pending,last>>
DisplaySpec == initial /\ [][step /\ Update]_displayVars /\ WF_v(Progress) /\ WF_v(Start)

Consistent ==
    /\ (pending#"none") = (p="Prepare")
    /\ IF shown=0 THEN view=blank
          ELSE /\ face.id \in done /\ face.id[1]=shown
               /\ load=face.receipt /\ load \in accepted /\ history \in 1..seq
    /\ p \in {"Drain","Quarantine","Closed"} => (view=blank /\ pending="none" /\ ~queued)
\* Narrow negative control for a previously compatible face. AtomicDisplay
\* separately checks every receipt, including the no-face case.
CancelledKeepsLoad ==
    (p="Ready" /\ last.status="cancelled" /\ face.receipt="compatible") => load#"rejected"

\* Check each observable transition, including a refusal after a previous commit.
Atomic ==
    CASE p'="Drain" ->
          /\ view'=blank /\ pending'="none"
          /\ IF p \in active
             THEN last'.status="stopped" /\ last'.id=key /\ last'.result="none"
             ELSE UNCHANGED last
      [] p="Prepare" /\ p'="Ready" ->
          /\ last'.id=key /\ pending'="none"
          /\ IF cancel THEN last'.status="cancelled" /\ last'.result="none" /\ UNCHANGED view
             ELSE IF last'.status="ok"
               THEN /\ face'.id=key /\ history'=history+1
                    /\ load'=pending /\ last'.result=load'
               ELSE /\ last'.status="refused" /\ last'.result=(IF pending="strict" THEN "strict" ELSE "rejected")
                    /\ UNCHANGED view
      [] p="Closed" /\ p'="Build" -> last'=emptyLast /\ UNCHANGED view
      [] p="Output" /\ p'="Prepare" -> UNCHANGED <<view,last>>
      [] OTHER -> UNCHANGED <<view,last,pending>>
AtomicDisplay == [][Atomic]_displayVars
=============================================================================
