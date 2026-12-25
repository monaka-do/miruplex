// Isolated trial. Reader reservations are a fixed upper bound for the epoch.
// All requests that can overlap must share this pool, including the old screen.
const ImagePool = (() => {
    let serial = 0;
    const mib = 1048576;
    const valid = n => Number.isSafeInteger(n) && n >= 0;
    return class ImagePool {
        #remaining;
        #used = 0;
        #leases = new Map();
        constructor(total,limit,base) {
            if (![total,limit,base].every(valid) || total > 256*mib || base > total ||
                limit > 32*mib || limit > total) throw new RangeError("invalid budget");
            this.#remaining = Math.min(limit,total-base);
        }
        get used() { return this.#used; }
        acquire(n) {
            if (!valid(n) || n === 0 || n > this.#remaining || serial === Number.MAX_SAFE_INTEGER)
                return null;
            this.#leases.set(++serial,n);
            this.#remaining -= n;
            this.#used += n;
            return serial;
        }
        release(token) {
            const n = this.#leases.get(token);
            if (!this.#leases.delete(token)) return false;
            this.#remaining += n;
            this.#used -= n;
            return true;
        }
    };
})();
if (typeof exports !== "undefined") exports.ImagePool = ImagePool;

// One fixed Reader epoch. Include active input and execution, old display and
// template, and every queued input. No new arrivals can join this snapshot.
function imageEpoch(active,waiting,old,limit=32*1048576) {
    const mib = 1048576;
    const input = size => {
        if (!Number.isSafeInteger(size) || size<=0 || size>16*mib) throw RangeError("input");
        return Math.max(mib,size);
    };
    if (typeof old!=="boolean" || !Array.isArray(waiting)) throw TypeError("epoch");
    let base = 121*mib + input(active) + (old ? 34*mib : 0);
    for (const size of waiting) {
        base += input(size);
        if (base>256*mib) throw RangeError("waiting");
    }
    return new ImagePool(256*mib,limit,base);
}

// Isolated navigation model. Keep only digests. Cancellation invalidates
// publication, never a live lease. The renderer releases at completion.
class TrialView {
    #generation = 0;
    #hash = null;
    #history = 0;
    snapshot() { return [this.#hash,this.#history]; }
    clear() {
        this.#generation++;
        this.#history = 0;
        this.#hash = null;
    }
    async move(draw) {
        const generation = ++this.#generation;
        const result = await draw();
        if (generation!==this.#generation) return "stale";
        if (result.reason!=="ok") return result.reason;
        this.#hash = result.hash;
        this.#history++;
        return "ok";
    }
}
if (typeof exports !== "undefined") Object.assign(exports,{imageEpoch,TrialView});
