----------------------------- MODULE ZipBudget ----------------------------
EXTENDS Naturals
CONSTANTS SkipCheck, SkipClose
VARIABLES phase, held, free
vars == <<phase, held, free>>
Clients == 1..2
Cap == 4
Init == /\ phase = [i \in Clients |-> "active"]
        /\ held = [i \in Clients |-> 0]
        /\ free = Cap
Charge(i, n) ==
    /\ phase[i] = "active"
    /\ n <= free \/ SkipCheck
    /\ free' = free - n
    /\ held' = [held EXCEPT ![i] = @ + n]
    /\ UNCHANGED phase
Cancel(i) ==
    /\ phase[i] = "active"
    /\ phase' = [phase EXCEPT ![i] = "cancelled"]
    /\ UNCHANGED <<held,free>>
Finish(i) ==
    /\ phase[i] # "done"
    /\ ~SkipClose \/ phase[i] = "active"
    /\ phase' = [phase EXCEPT ![i] = "done"]
    /\ free' = free + held[i]
    /\ held' = [held EXCEPT ![i] = 0]
Done == \A i \in Clients : phase[i] = "done"
Next == \/ \E i \in Clients : Cancel(i) \/ Finish(i) \/ (\E n \in 1..3 : Charge(i,n))
        \/ ((\A i \in Clients : phase[i] # "active") /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ (\A i \in Clients : WF_vars(Finish(i)))
Safe == /\ free \in 0..Cap /\ free + held[1] + held[2] = Cap
        /\ \A i \in Clients : phase[i] = "done" => held[i] = 0
Drains == <>(Done /\ free = Cap)
=============================================================================
