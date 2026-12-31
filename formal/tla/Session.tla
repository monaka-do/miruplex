----------------------------- MODULE Session -----------------------------
EXTENDS Naturals
CONSTANT Fault
VARIABLES p, gen, prior, seq, shown, cancel, queued, balance, bad
v == <<p, gen, prior, seq, shown, cancel, queued, balance, bad>>
active == {"Render","Output","Prepare"}
Init == /\ p="Closed" /\ gen=0 /\ prior=0 /\ seq=0 /\ shown=0 /\ balance=0
        /\ cancel=FALSE /\ queued=FALSE /\ bad=FALSE
surface == IF shown=0 THEN 0 ELSE 34
Open == /\ p="Closed" /\ gen<2 /\ gen'=gen+1 /\ prior'=seq /\ seq'=0
        /\ p'="Build" /\ balance'=169
        /\ UNCHANGED <<shown,cancel,queued,bad>>
Built == /\ p="Build" /\ p'="Render" /\ seq'=1 /\ balance'=balance-48
         /\ UNCHANGED <<gen,prior,shown,cancel,queued,bad>>
Start == /\ p="Ready" /\ seq<3 /\ seq'=seq+1 /\ p'="Render"
         /\ balance'=balance+49 /\ queued'=FALSE
         /\ UNCHANGED <<gen,prior,shown,cancel,bad>>
Advance == /\ p \in {"Render","Output"}
           /\ p'=IF p="Render" THEN "Output" ELSE "Prepare"
           /\ UNCHANGED <<gen,prior,seq,shown,cancel,queued,balance,bad>>
Cancel == /\ p \in active /\ ~cancel /\ cancel'=TRUE
          /\ UNCHANGED <<p,gen,prior,seq,shown,queued,balance,bad>>
Replace == /\ p \in active /\ seq<3 /\ ~queued /\ queued'=TRUE /\ cancel'=TRUE
           /\ UNCHANGED <<p,gen,prior,seq,shown,balance,bad>>
Finish(ok) ==
    LET commit == ok /\ (~cancel \/ Fault="IgnoreCancel")
    IN /\ p="Prepare" /\ p'="Ready"
       /\ shown'=IF commit THEN gen ELSE shown
       /\ balance'=balance-(IF commit THEN 15+surface ELSE 49)
       /\ bad'=(bad \/ (commit /\ cancel))
       /\ cancel'=FALSE /\ UNCHANGED <<gen,prior,seq,queued>>
\* Same position, fragment and mode. Prior requests are potential late callbacks.
Late == /\ p="Prepare" /\ ~cancel
        /\ \E g \in 1..gen, r \in 1..3 :
             /\ (g < gen /\ r <= prior) \/ (g=gen /\ r < seq)
             /\ (g=gen \/ Fault="NoEpoch")
             /\ (r=seq \/ Fault="Reuse")
        /\ bad'=TRUE /\ UNCHANGED <<p,gen,prior,seq,shown,cancel,queued,balance>>
\* Close/switch, open rejection, trap, invalid reply or timeout. Keep all charges.
Stop == /\ p \in active \cup {"Ready","Build"}
        /\ p'="Drain" /\ shown'=0 /\ queued'=FALSE /\ cancel'=FALSE
        /\ balance'=IF Fault="Early" THEN 0 ELSE balance
        /\ UNCHANGED <<gen,prior,seq,bad>>
Recover == /\ p="Drain" /\ p' \in {"Closed","Quarantine"}
           /\ balance'=IF p'="Closed" THEN 0 ELSE balance
           /\ UNCHANGED <<gen,prior,seq,shown,cancel,queued,bad>>
Idle == /\ p \in {"Closed","Quarantine","Ready"} /\ UNCHANGED v
Progress == Built \/ Advance \/ Finish(TRUE) \/ Finish(FALSE) \/ Recover
Next == Open \/ Start \/ Cancel \/ Replace \/ Progress \/ Stop \/ Late \/ Idle
Spec == Init /\ [][Next]_v /\ WF_v(Progress) /\ WF_v(Start)
Isolation == ~bad /\ (shown=0 \/ (shown=gen /\ p \in active \cup {"Ready"}))
Accounting == /\ balance \in 0..256
              /\ CASE p="Closed" -> balance=0
                   [] p="Build" -> balance=169
                   [] p="Ready" -> balance=72+surface
                   [] p \in active -> balance=121+surface
                   [] OTHER -> balance>0 /\ ~queued
Termination == /\ (p="Drain" ~> p \in {"Closed","Quarantine"})
               /\ (p \in active ~> p \notin active)
               /\ (queued ~> ~queued)
=============================================================================
