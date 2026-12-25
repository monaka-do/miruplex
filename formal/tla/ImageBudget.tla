--------------------------- MODULE ImageBudget ---------------------------
EXTENDS Naturals, TLC
VARIABLES sent, live, pixels, closed
vars == <<sent, live, pixels, closed>>
Init == sent = 0 /\ live = 0 /\ pixels = 0 /\ closed = 0

Step(op, t, l, p) ==
  LET excess == sent + t > 1 \/ live + l > 1 \/ pixels + p > 1
  IN /\ closed' = IF closed = 1 \/ op = 3 \/ (op = 0 /\ excess) THEN 1 ELSE 0
     /\ sent' = IF closed' = 1 \/ op = 2 THEN 0
                ELSE IF op = 1 THEN sent ELSE sent + t
     /\ live' = IF closed' = 1 \/ op # 0 THEN 0 ELSE live + l
     /\ pixels' = IF closed' = 0 /\ op = 0 THEN pixels + p ELSE pixels
     /\ PrintT(<<"budget",sent,live,pixels,closed,op,t,l,p,sent',live',pixels',closed'>>)

Next == \E op \in 0..3, t,l,p \in 0..2 : Step(op,t,l,p)
Spec == Init /\ [][Next]_vars /\ WF_vars(Step(3,0,0,0))
Safe == /\ sent \in 0..1 /\ live \in 0..1 /\ pixels \in 0..1 /\ closed \in 0..1
        /\ (closed = 1 => sent = 0 /\ live = 0)
Monotone == [][pixels' >= pixels /\ closed' >= closed]_vars
Drains == <>[](closed = 1 /\ sent = 0 /\ live = 0)
=========================================================================
