--------------------------- MODULE ImagePool ---------------------------
EXTENDS Naturals, TLC
VARIABLES base, limit, held
vars == <<base, limit, held>>
Used == held[1] + held[2]
Total == 3
Init == /\ base \in 0..2 /\ limit \in 1..Total /\ held = <<0,0>>
Apply(i,n) ==
    LET ok == IF n = 0 THEN held[i] > 0
              ELSE Used + n <= limit /\ base + Used + n <= Total
    IN /\ UNCHANGED <<base,limit>>
       /\ (n = 0 \/ held[i] = 0)
       /\ held' = IF ok THEN [held EXCEPT ![i] = n] ELSE held
       /\ PrintT(<<"pool",Total,limit,base,held[1],held[2],i,n,held'[1],held'[2]>>)
Next == \E i \in 1..2, n \in 0..4 : Apply(i,n)
Spec == Init /\ [][Next]_vars /\ (\A i \in 1..2 : WF_vars(Apply(i,0)))
Safe == held \in [1..2 -> 0..Total] /\ Used <= limit /\ base + Used <= Total
Drains == \A i \in 1..2 : (held[i] > 0) ~> (held[i] = 0)
========================================================================
