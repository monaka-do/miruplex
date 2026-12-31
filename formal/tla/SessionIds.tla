----------------------------- MODULE SessionIds -----------------------------
EXTENDS Session
\* Ghost sets describe issued keys and completed requests, not runtime storage.
VARIABLES issued, done, duplicate, refused
audit == <<issued,done,duplicate,refused>>
allVars == <<v,audit>>
key == <<gen,seq>>
init == Init /\ issued={} /\ done={} /\ duplicate=FALSE /\ refused=FALSE
Issue == /\ Built \/ Start
         /\ issued'=issued \cup {<<gen',seq'>>}
         /\ duplicate'=(duplicate \/ <<gen',seq'>> \in issued)
         /\ UNCHANGED <<done,refused>>
Settle == /\ Finish(TRUE) \/ Finish(FALSE) \/ (Stop /\ p \in active)
          /\ done'=done \cup {key}
          /\ duplicate'=(duplicate \/ key \in done)
          /\ UNCHANGED <<issued,refused>>
Other == (Open \/ Advance \/ Cancel \/ Replace \/ Late \/ Recover \/ Idle \/
          (Stop /\ p \notin active)) /\ UNCHANGED audit
\* Extra dispatch or open attempted at saturation, before any allocation.
Refuse == /\ (p="Ready" /\ seq=3) \/ (p="Closed" /\ gen=2)
          /\ refused'=TRUE
          /\ UNCHANGED <<v,issued,done,duplicate>>
Replay == /\ Fault="Replay" /\ p="Ready" /\ key \in done
          /\ duplicate'=TRUE /\ UNCHANGED <<v,issued,done,refused>>
step == Issue \/ Settle \/ Other \/ Refuse \/ Replay
IdSpec == init /\ [][step]_allVars /\ WF_v(Progress) /\ WF_v(Start)
Once == ~duplicate /\ done \subseteq issued /\
        issued \ done = (IF p \in active THEN {key} ELSE {})
NoRefusal == ~refused
=============================================================================
