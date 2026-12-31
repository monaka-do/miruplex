module Session
sig Reader, Epoch, Book, Key, Position {}
sig Session { owner: one Reader, gen: one Epoch, book: one Book }
sig Req { doc: one Session, id: one Key, pos: one Position }
sig Token { issued: one Req }
one sig Now { active: one Req, incoming: one Req, held: one Token }
fact Ownership {
  all disj s,t: Session | s.gen != t.gen and s.book != t.book
  Now.held.issued = Now.active
}
pred match[r,s:Req] { r.doc.gen = s.doc.gen and r.id = s.id and r.pos = s.pos }
pred fresh { all disj r,s:Req | r.doc=s.doc implies r.id!=s.id }
pred accept { match[Now.active,Now.incoming] }
assert SameBook { accept implies Now.active.doc.book = Now.incoming.doc.book }
assert SameRequest { accept implies Now.incoming = Now.held.issued }
assert FreshSafe { fresh and accept implies Now.incoming = Now.held.issued }
pred valid { fresh and accept and #Session=2 and #Req=3 }
pred stale { fresh and Now.active.doc.owner=Now.incoming.doc.owner and
 Now.active.doc!=Now.incoming.doc and Now.active.id=Now.incoming.id and
 Now.active.pos=Now.incoming.pos and not accept }
run valid for 4
run stale for 4
check SameBook for 4
check SameRequest for 4
check FreshSafe for 4
