------------------------- MODULE BackgroundCache -------------------------
EXTENDS Naturals, FiniteSets, TLC
CONSTANT StaleCommit
VARIABLES epoch, owner, keys, pendingKey, phase, opened, shown
vars == <<epoch,owner,keys,pendingKey,phase,opened,shown>>
\* Two equal-sized RGBA slots. A provisional lease counts until reclaimed.
Candidate == phase \in {"drawing","sent"} /\ pendingKey \notin keys
Units == Cardinality(keys) + (IF Candidate THEN 1 ELSE 0)
Hold == <<IF Units > 0 THEN 1 ELSE 0, IF Units > 1 THEN 1 ELSE 0>>
Pool == INSTANCE ImagePool WITH base <- 1, limit <- 2, held <- Hold
Init == /\ epoch = 1 /\ owner = 1 /\ keys = {}
        /\ pendingKey = 1 /\ phase = "idle" /\ opened = TRUE /\ shown = 0
Begin == /\ opened /\ phase = "idle"
         /\ pendingKey' \in {1,2} /\ phase' = "drawing"
         /\ owner' = epoch /\ shown' = 0 /\ UNCHANGED <<epoch,keys,opened>>
Send == /\ phase = "drawing" /\ phase' = "sent"
        /\ UNCHANGED <<epoch,owner,keys,pendingKey,opened,shown>>
Reset == /\ opened /\ epoch < 3
         /\ epoch' = epoch + 1 /\ opened' \in BOOLEAN /\ keys' = {} /\ shown' = 0
         /\ UNCHANGED <<owner,pendingKey,phase>>
Drop == /\ phase # "idle" /\ phase' = "idle"
        /\ UNCHANGED <<epoch,owner,keys,pendingKey,opened,shown>>
Publish == /\ phase = "sent" /\ (StaleCommit \/ (opened /\ owner = epoch))
           /\ phase' = "idle" /\ shown' = owner
           /\ keys' \in {keys, keys \cup {pendingKey}}
           /\ UNCHANGED <<epoch,owner,pendingKey,opened>>
Next == Begin \/ Send \/ Reset \/ Drop \/ Publish \/ ( ~opened /\ UNCHANGED vars)
Spec == Init /\ [][Next]_vars /\ WF_vars(Drop)
Budget == Units <= 2 /\ Pool!Safe
Current == (shown = 0 \/ (opened /\ shown = epoch)) /\ (opened \/ keys = {})
Drained == ~opened ~> (Units = 0 /\ phase = "idle")
==========================================================================
