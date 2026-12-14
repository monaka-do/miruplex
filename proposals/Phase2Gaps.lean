import Integrated
import Traces
namespace Miruplex.Cases
def cfg : Config := ⟨100,80,30,4,16,2⟩
def runGap (as : List Action) := as.foldl (runOne cfg) (boot cfg)

-- CT-33. An untagged duplicate failure of A is indistinguishable from B's failure.
def pendingB := runGap [.wasm (.reserve 10), .wasm (.finish false),
  .event .lost, .wasm (.reserve 20)]
def afterLate := runOne cfg pendingB (.wasm (.finish false))
#eval (pendingB.engine.epoch,pendingB.engine.heap.growth,afterLate.engine.heap.growth)
#guard pendingB.engine.heap.growth == 20 && afterLate.engine.heap.growth == 0

-- CT-34. Assume the new font affects this pending frame. No revision event is injected.
def oldFrame := runGap [.event (.submit (demand 1 10)), .event .start,
  .event (.done 0 2 true false), .newFont, .event (.display 1 true)]
#eval (oldFrame.font,oldFrame.engine.history)
#guard oldFrame.font == 1 && oldFrame.engine.history == [key 1]
end Miruplex.Cases
