import Traces
import Contracts
namespace Miruplex.Cases

def before32 := trace init [
  .submit (demand 1 10),.start,.done 0 2 true false,
  .submit (demand 2 20 1 .near),.start,.submit (demand 2 20 1)]
-- Isolate the former faulty final transition without modifying the actual engine.
def overwrite32 := prepare {before32 with running := none} {demand 2 20 1 with request := 5}
def after32 := terminal before32 0 4 true false
def resumed32 := trace after32 [.display 1 true,.hit 5,.display 5 true]
#guard before32.Safe
#guard !(decide overwrite32.Safe) && overwrite32.pool.refs.length == 2 && overwrite32.total == 20
#guard after32.Safe
#guard after32.pendingFrame == before32.pendingFrame && after32.pool == before32.pool
#guard after32.queue.map Demand.request == [5] && after32.total == 10
#guard resumed32.Safe
#guard resumed32.total == 30 && resumed32.shown.map (·.work.request) == [5,1]
#eval (decide overwrite32.Safe,decide after32.Safe,after32.total,resumed32.total)

def config : Config := ⟨100,80,30,4,16,2⟩
def mixed : List Action := [
  .wasm (.reserve 40),.wasm (.finish true),.wasm (.allocate 32),
  .event (.submit (demand 1 20)),.event .start,.event (.done 0 2 true false),
  .insert (ctx 1) (key 1) 25 true, .metric ⟨1,0,15⟩,.event (.display 1 true)]
def full := mixed.foldl (runOne config) (boot config)
#guard full.engine.total == 100 && full.metrics.length == 1 && full.index.length == 1
#guard (runOne config full (.wasm (.reserve 1))).engine.heap.growth == 0
#guard (runOne config full (.wasm (.free 32))).engine.total == 100
def reclaimed := runOne config full (.reclaim (key 1))
#guard reclaimed.engine.total == 75 && reclaimed.engine.shown == full.engine.shown
#guard reclaimed.engine.pool == full.engine.pool && reclaimed.engine.history == full.engine.history
#guard (runOne config reclaimed (.wasm (.reserve 25))).engine.total == 100
#guard (runOne config full .newFont).metrics.isEmpty
#eval (full.engine.total,reclaimed.engine.total)
end Miruplex.Cases
